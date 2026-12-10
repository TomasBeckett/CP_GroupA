"""Dataset Management and Staging Upload Routes.

Handles dataset listing, upload of transaction batches, validation,
scoring and integration into the alerts stream, as well as test dummy generation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import uuid
from flask import Blueprint, jsonify, request, send_file
import numpy as np
import pandas as pd

from backend.config.paths import STAGING_DIR
from backend.services.auth_service import get_current_user
from backend.services.dataset_service import (
    ALLOWED_LABELS,
    MAX_UPLOAD_BYTES,
    generate_dummy_batch,
    process_staged_dataset,
    read_registry,
    persist_scored_upload,
    score_and_integrate_dataset,
    update_dataset_registry,
    write_registry,
)
from backend.services.entity_resolution import resolve_entities
from backend.services.party_risk import aggregate_party_risk, build_transaction_graph
from backend.services.demo_compliance import (
    DEMO_WATCHLIST,
    screen_demo_name,
    summarize_score_distribution,
)
from backend.services.auth_service import require_roles

dataset_bp = Blueprint("dataset_bp", __name__)
DEMO_READ_ROLES = ("admin", "analyst", "supervisor", "investigator", "auditor")
OPS_WRITE_ROLES = ("admin", "analyst", "supervisor", "data_engineer")
OPS_READ_ROLES = (*OPS_WRITE_ROLES, "investigator", "auditor")


def _partition_transaction_quality(
    frame: pd.DataFrame,
    time_col: str,
    amount_col: str,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Separate rows with invalid values or duplicate transaction IDs."""
    parsed_time = pd.to_datetime(frame[time_col], errors="coerce", utc=True)
    invalid_time = parsed_time.isna()
    amounts = pd.to_numeric(frame[amount_col], errors="coerce")
    amount_values = amounts.to_numpy(dtype=float, na_value=np.nan)
    invalid_amount = ~np.isfinite(amount_values)
    negative_amount = pd.Series(amount_values < 0, index=frame.index)

    reasons = pd.Series("", index=frame.index, dtype="object")

    def append_reason(mask: pd.Series, label: str) -> None:
        reasons.loc[mask] = reasons.loc[mask].map(
            lambda current: f"{current}; {label}" if current else label
        )

    for mask, label in [
        (invalid_time, "invalid_datetime"),
        (pd.Series(invalid_amount, index=frame.index), "invalid_amount"),
        (negative_amount, "negative_amount"),
    ]:
        append_reason(mask, label)

    duplicate_ids = pd.Series(False, index=frame.index)
    missing_ids = pd.Series(False, index=frame.index)
    if "transaction_id" in frame.columns:
        transaction_ids = frame["transaction_id"].astype("string").str.strip()
        missing_ids = transaction_ids.isna() | transaction_ids.eq("")
        has_id = ~missing_ids
        duplicate_ids = has_id & transaction_ids.duplicated(keep="first")
        append_reason(missing_ids, "missing_transaction_id")
        append_reason(duplicate_ids, "duplicate_transaction_id")

    quarantine_mask = reasons.ne("")
    quarantined = frame.loc[quarantine_mask].copy()
    quarantined.insert(0, "quarantine_reason", reasons.loc[quarantine_mask])
    accepted = frame.loc[~quarantine_mask].copy()
    summary = {
        "invalid_datetime": int(invalid_time.sum()),
        "invalid_amount": int(pd.Series(invalid_amount, index=frame.index).sum()),
        "negative_amount": int(negative_amount.sum()),
        "missing_transaction_id": int(missing_ids.sum()),
        "duplicate_transaction_id": int(duplicate_ids.sum()),
        "quarantined_rows": int(quarantine_mask.sum()),
    }
    return accepted, quarantined, summary


def _read_upload_frames(uploads, type_overrides=None):
    """Read and classify each uploaded dataset without writing or scoring it."""
    from backend.fraud.processor import identify_dataset_type, validate_single_frame

    type_overrides = type_overrides or {}
    frames = {}
    files = []
    if not uploads:
        return None, None, "Pilih minimal satu file dataset.", 400
    if len(uploads) > 5:
        return None, None, "Maksimal lima file dataset dapat diunggah sekaligus.", 400

    for upload in uploads:
        if not upload.filename:
            return None, None, "Nama file tidak ditemukan.", 400
        suffix = Path(upload.filename).suffix.lower()
        if suffix not in {".csv", ".xlsx", ".xls"}:
            return None, None, f"Format file '{upload.filename}' harus CSV atau Excel.", 400

        raw = upload.read(MAX_UPLOAD_BYTES + 1)
        if not raw:
            return None, None, f"File '{upload.filename}' kosong.", 400
        if len(raw) > MAX_UPLOAD_BYTES:
            return None, None, f"Ukuran file '{upload.filename}' melebihi batas 50 MB.", 413
        try:
            frame = (
                pd.read_csv(BytesIO(raw), low_memory=False)
                if suffix == ".csv"
                else pd.read_excel(BytesIO(raw), engine="openpyxl")
            )
        except Exception as exc:
            return None, None, f"File '{upload.filename}' tidak dapat dibaca: {exc}", 400

        frame.columns = [str(column).strip().lower() for column in frame.columns]
        if len(set(frame.columns)) != len(frame.columns):
            return None, None, f"File '{upload.filename}' memiliki nama kolom duplikat.", 400
        dataset_type = str(type_overrides.get(upload.filename) or identify_dataset_type(list(frame.columns)).lower()).lower()
        if dataset_type not in {"account", "customer", "device", "merchant", "transaction"}:
            return None, None, f"Jenis dataset '{upload.filename}' tidak dapat dikenali dari kolomnya.", 400
        if dataset_type in frames:
            return None, None, f"Lebih dari satu file jenis '{dataset_type}' dipilih.", 400

        validation = validate_single_frame(frame, dataset_type)
        if dataset_type == "transaction":
            row_quality_errors = [
                message for message in validation["errors"]
                if message.startswith("Terdapat ")
            ]
            if row_quality_errors:
                validation["errors"] = [
                    message for message in validation["errors"]
                    if message not in row_quality_errors
                ]
                validation["warnings"].extend(row_quality_errors)
                validation["ok"] = not validation["errors"]
        frames[dataset_type] = frame
        files.append({
            "filename": upload.filename,
            "raw": raw,
            "dataset_type": dataset_type,
            "row_count": int(len(frame)),
            "validation": validation,
        })

    return frames, files, None, 200


@dataset_bp.get("/api/datasets")
@require_roles(*OPS_READ_ROLES)
def list_datasets():
    """Lists staged uploads in the registry."""
    return jsonify({"ok": True, "datasets": read_registry()})


@dataset_bp.get("/api/datasets/recent")
@dataset_bp.get("/api/data-operations/recent-datasets")
@dataset_bp.get("/api/datasets/active")
@require_roles(*OPS_READ_ROLES)
def recent_datasets():
    """Returns recent fraud and AML datasets from staging registry and MariaDB upload_batches."""
    category = (request.args.get("category") or "").strip().lower()
    reg = read_registry()
    all_datasets = []
    seen_ids = set()

    def _add_item(d_id, name, d_type, total_rows, upload_date, status, file_count=1):
        if not d_id or d_id in seen_ids:
            return
        seen_ids.add(d_id)
        if status in ("PROCESSED", "SUCCESS", "VALIDATED"):
            status = "COMPLETED"
        rows_int = int(total_rows or 0)
        item = {
            "upload_id": d_id,
            "dataset_name": name,
            "dataset_type": d_type,
            "total_rows": rows_int,
            "total_transactions": rows_int,
            "file_count": int(file_count or 1),
            "upload_date": str(upload_date or "")[:19].replace("T", " "),
            "processing_status": status,
            "selectable": status in {"COMPLETED", "PARTIAL", "PARTIAL_QUARANTINE"},
            "is_latest": False,
            "is_new": False,
        }
        all_datasets.append(item)

    for r in reg:
        d_id = str(r.get("dataset_id") or r.get("upload_id") or "")
        name = str(r.get("dataset_name") or r.get("filename") or d_id)
        d_type = (r.get("dataset_type") or r.get("type") or "AML").upper()
        if d_type != "DUAL" and ("FRAUD" in name.upper() or "FRAUD" in str(r.get("category", "")).upper()):
            d_type = "FRAUD"
        status = str(r.get("processing_status") or "COMPLETED").upper()
        _add_item(
            d_id,
            name,
            d_type,
            r.get("rows") or r.get("total_rows") or 0,
            r.get("uploaded_at") or r.get("created_at") or "",
            status,
            r.get("total_files") or (5 if d_type in {"FRAUD", "DUAL"} else 1),
        )

    try:
        from backend.config.settings import MYSQL_AVAILABLE
        from backend.utils.db import get_db_cursor

        if MYSQL_AVAILABLE:
            with get_db_cursor(commit=False) as cur:
                cur.execute(
                    """
                    SELECT batch_id, dataset_name, filename, upload_type, total_rows,
                           status, overall_status, created_at
                    FROM upload_batches
                    WHERE status != 'CLOSED'
                    ORDER BY created_at DESC
                    LIMIT 30
                    """
                )
                for row in cur.fetchall() or []:
                    b_id = str(row.get("batch_id") or "")
                    b_name = str(row.get("dataset_name") or row.get("filename") or b_id)
                    b_type = str(row.get("upload_type") or "AML").upper()
                    b_status = str(row.get("overall_status") or row.get("status") or "COMPLETED").upper()
                    _add_item(
                        b_id,
                        b_name,
                        b_type,
                        row.get("total_rows") or 0,
                        row.get("created_at") or "",
                        b_status,
                        5 if b_type in {"FRAUD", "DUAL"} else 1,
                    )
    except Exception:
        pass

    all_datasets.sort(key=lambda item: item.get("upload_date") or "", reverse=True)
    fraud_datasets = [item for item in all_datasets if item["dataset_type"] in {"FRAUD", "DUAL", "FRAUD & AML"}]
    aml_datasets = [item for item in all_datasets if item["dataset_type"] in {"AML", "DUAL", "FRAUD & AML"}]

    if fraud_datasets:
        fraud_datasets[0]["is_latest"] = True
    if aml_datasets:
        aml_datasets[0]["is_latest"] = True

    if category == "aml":
        filtered_datasets = aml_datasets
    elif category == "fraud":
        filtered_datasets = fraud_datasets
    else:
        filtered_datasets = all_datasets

    return jsonify({
        "ok": True,
        "count": len(filtered_datasets),
        "fraud_datasets": fraud_datasets,
        "aml_datasets": aml_datasets,
        "datasets": filtered_datasets,
        "default_fraud_upload_id": fraud_datasets[0]["upload_id"] if fraud_datasets else None,
        "default_aml_upload_id": aml_datasets[0]["upload_id"] if aml_datasets else None,
        "default_active_upload_id": filtered_datasets[0]["upload_id"] if filtered_datasets else None,
    })


@dataset_bp.get("/api/datasets/history")
@require_roles(*OPS_READ_ROLES)
def dataset_history():
    """Returns uploaded dataset registry entries in the shape used by the history table."""
    batches = []
    for entry in read_registry():
        batch_id = str(entry.get("dataset_id") or entry.get("upload_id") or "")
        if not batch_id:
            continue

        dataset_name = str(entry.get("dataset_name") or entry.get("filename") or batch_id)
        upload_type = str(
            entry.get("dataset_type")
            or entry.get("type")
            or entry.get("category")
            or ("FRAUD" if "FRAUD" in dataset_name.upper() else "AML")
        ).upper()
        processing_status = str(entry.get("processing_status") or "COMPLETED").upper()
        if processing_status in {"PROCESSED", "SUCCESS"}:
            processing_status = "COMPLETED"

        fraud_status = str(entry.get("fraud_status") or processing_status).upper()
        aml_status = str(entry.get("aml_status") or processing_status).upper()
        if fraud_status in {"PROCESSED", "SUCCESS"}:
            fraud_status = "COMPLETED"
        if aml_status in {"PROCESSED", "SUCCESS"}:
            aml_status = "COMPLETED"

        batches.append({
            "batch_id": batch_id,
            "dataset_name": dataset_name,
            "raw_upload_type": upload_type,
            "upload_date": entry.get("uploaded_at") or entry.get("created_at"),
            "total_files": int(entry.get("total_files") or 1),
            "total_transactions": int(entry.get("rows") or entry.get("total_rows") or 0),
            "fraud_status": fraud_status if upload_type in {"FRAUD", "DUAL"} else "N/A",
            "aml_status": aml_status if upload_type in {"AML", "DUAL"} else "N/A",
            "overall_status": processing_status,
            "user_id": entry.get("user_id") or entry.get("source") or "Admin",
        })

    return jsonify({"ok": True, "batches": batches})


@dataset_bp.get("/api/datasets/<dataset_id>/quarantine")
@require_roles("admin", "analyst", "supervisor")
def download_quarantine(dataset_id):
    """Download a staged CSV containing quarantined rows and reason codes."""
    entry = next(
        (item for item in read_registry() if item.get("dataset_id") == dataset_id),
        None,
    )
    filename = (
        entry.get("quarantine_filename")
        if entry is not None
        else f"{dataset_id}_quarantine.csv"
    )
    if not isinstance(filename, str) or not filename or Path(filename).name != filename:
        return jsonify({"ok": False, "error": "Dataset ini tidak memiliki file karantina."}), 404

    quarantine_path = STAGING_DIR / filename
    if not os.getenv("VERCEL") and quarantine_path.is_file():
        return send_file(
            quarantine_path,
            mimetype="text/csv",
            as_attachment=True,
            download_name=filename,
        )

    try:
        from backend.utils.db import get_db_cursor

        with get_db_cursor(commit=False) as cursor:
            cursor.execute(
                """
                SELECT row_number, quarantine_reason, row_data
                FROM public.quarantined_upload_rows
                WHERE batch_id = %s
                ORDER BY row_number
                """,
                (dataset_id,),
            )
            rows = cursor.fetchall()
    except Exception:
        return jsonify({
            "ok": False,
            "error": "File karantina tidak tersedia di staging atau Supabase.",
            "migration": "Pastikan database/migrations/002_monitoring_rules.sql sudah dijalankan.",
        }), 503
    if not rows:
        return jsonify({"ok": False, "error": "Dataset ini tidak memiliki file karantina."}), 404

    records = []
    for row in rows:
        row_data = row.get("row_data") or {}
        record = json.loads(row_data) if isinstance(row_data, str) else dict(row_data)
        record["quarantine_reason"] = row.get("quarantine_reason")
        record["source_row_number"] = row.get("row_number")
        records.append(record)
    csv_buffer = StringIO()
    pd.DataFrame(records).to_csv(csv_buffer, index=False)
    return send_file(
        BytesIO(csv_buffer.getvalue().encode("utf-8")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"{dataset_id}_quarantine.csv",
    )


@dataset_bp.post("/api/entities/resolve")
@require_roles(*DEMO_READ_ROLES)
def resolve_entity_records():
    """Resolve synthetic/demo customer records using exact identity attributes."""
    payload = request.get_json(silent=True) or {}
    records = payload.get("customers")
    if not isinstance(records, list) or not records:
        return jsonify({"ok": False, "error": "customers harus berupa array berisi record."}), 400
    if len(records) > 10000:
        return jsonify({"ok": False, "error": "Maksimal 10.000 record per permintaan."}), 413
    if any(not isinstance(record, dict) for record in records):
        return jsonify({"ok": False, "error": "Setiap record customers harus berupa objek."}), 400

    entities = resolve_entities(records)
    persistable = [
        (row["resolved_entity_id"], str(row["customer_id"]).strip())
        for row in entities
        if row.get("customer_id") not in (None, "")
    ]
    persisted_customer_records = 0
    if persistable:
        try:
            from backend.utils.db import get_db_cursor

            with get_db_cursor(commit=True) as cursor:
                for start in range(0, len(persistable), 500):
                    chunk = persistable[start:start + 500]
                    values_sql = ",".join(["(%s, %s)"] * len(chunk))
                    parameters = [value for row in chunk for value in row]
                    cursor.execute(
                        f"""
                        UPDATE public.customers AS customer
                        SET resolved_entity_id = mapping.entity_id
                        FROM (VALUES {values_sql}) AS mapping(entity_id, customer_id)
                        WHERE customer.customer_id = mapping.customer_id
                        """,
                        parameters,
                    )
                    persisted_customer_records += max(int(cursor.rowcount), 0)
        except Exception as exc:
            return jsonify({
                "ok": False,
                "error": f"Gagal menyimpan resolved_entity_id ke Supabase: {type(exc).__name__}.",
            }), 503

    return jsonify({
        "ok": True,
        "demo_only": True,
        "algorithm": "exact national ID, email, or phone+name+date-of-birth",
        "record_count": len(entities),
        "matched_records": sum(row["resolution_status"] == "MATCHED" for row in entities),
        "unique_records": sum(row["resolution_status"] == "UNIQUE" for row in entities),
        "unresolved_records": sum(row["resolution_status"] == "UNRESOLVED" for row in entities),
        "updated_customer_records": persisted_customer_records,
        "entities": entities,
    })


@dataset_bp.get("/api/party-risk/<party_type>")
@require_roles(*DEMO_READ_ROLES)
def get_party_risk(party_type):
    """Return indicative customer or merchant risk aggregates from scored data."""
    normalized_type = party_type.strip().lower()
    if normalized_type not in {"customer", "merchant"}:
        return jsonify({"ok": False, "error": "party_type harus customer atau merchant."}), 400
    try:
        from backend.services.party_risk import load_latest_scored_transactions

        scored, batch_id, truncated = load_latest_scored_transactions(
            request.args.get("upload_id", "").strip() or None
        )
        if request.args.get("upload_id") and batch_id is None:
            return jsonify({"ok": False, "error": "Batch tidak ditemukan di Supabase."}), 404
        result = aggregate_party_risk(
            scored,
            normalized_type,
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal menghitung party risk: {exc}"}), 503

    return jsonify({
        "ok": True,
        "demo_only": True,
        "evaluation_note": "Skor berbasis output model yang dilatih dengan data sintetis; bukan validasi risiko pihak pada data produksi.",
        "source": "Supabase PostgreSQL",
        "upload_id": batch_id,
        "analysis_truncated": truncated,
        **result,
    })


@dataset_bp.get("/api/transaction-graph")
@require_roles(*DEMO_READ_ROLES)
def get_transaction_graph():
    """Return a bounded relationship graph derived from scored transactions."""
    try:
        max_edges = int(request.args.get("max_edges", "500"))
        if not 1 <= max_edges <= 2000:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "max_edges harus antara 1 dan 2000."}), 400

    try:
        from backend.services.party_risk import load_latest_scored_transactions

        scored, batch_id, truncated = load_latest_scored_transactions(
            request.args.get("upload_id", "").strip() or None
        )
        if request.args.get("upload_id") and batch_id is None:
            return jsonify({"ok": False, "error": "Batch tidak ditemukan di Supabase."}), 404
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat transaksi berskor: {exc}"}), 503

    return jsonify({
        "ok": True,
        "demo_only": True,
        "source": "Supabase PostgreSQL",
        "upload_id": batch_id,
        "analysis_truncated": truncated,
        "graph": build_transaction_graph(scored, max_edges=max_edges),
    })


@dataset_bp.get("/api/model-monitoring")
@require_roles(*DEMO_READ_ROLES)
def get_model_monitoring():
    """Report current score coverage/distribution, not production drift or accuracy."""
    try:
        from backend.services.party_risk import load_latest_scored_transactions

        scored, batch_id, truncated = load_latest_scored_transactions(
            request.args.get("upload_id", "").strip() or None
        )
        result = summarize_score_distribution(scored)
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal menghitung monitoring model: {exc}"}), 503
    return jsonify({
        "ok": True,
        "demo_only": True,
        "source": "Supabase PostgreSQL",
        "upload_id": batch_id,
        "analysis_truncated": truncated,
        **result,
    })


@dataset_bp.get("/api/screening/watchlist")
@require_roles(*DEMO_READ_ROLES)
def get_demo_watchlist():
    """Expose the synthetic-only demo watchlist and its provenance."""
    return jsonify({
        "ok": True,
        "demo_only": True,
        "source": "SYNTHETIC DEMO DATA",
        "records": DEMO_WATCHLIST,
    })


@dataset_bp.post("/api/screening")
@require_roles(*DEMO_READ_ROLES)
def screen_demo_party():
    """Screen a name against synthetic demo entries; all potential hits need review."""
    payload = request.get_json(silent=True) or {}
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"ok": False, "error": "name harus berupa teks yang tidak kosong."}), 400
    try:
        threshold = float(payload.get("threshold", 0.78))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "threshold harus berupa angka antara 0 dan 1."}), 400
    if not 0 <= threshold <= 1:
        return jsonify({"ok": False, "error": "threshold harus berupa angka antara 0 dan 1."}), 400
    return jsonify({"ok": True, **screen_demo_name(name.strip(), threshold)})


@dataset_bp.post("/api/datasets/detect")
@require_roles(*OPS_WRITE_ROLES)
def detect_datasets():
    """Detects transaction and reference datasets before dual AML/Fraud scoring."""
    frames, files, error, status = _read_upload_frames(request.files.getlist("files"))
    if error:
        return jsonify({"ok": False, "error": error}), status

    has_tx = "transaction" in frames
    has_fraud_4 = all(k in frames for k in ("account", "customer", "device", "merchant"))
    invalid_files = [
        f"{item['filename']}: {'; '.join(item['validation']['errors'])}"
        for item in files
        if not item["validation"]["ok"]
    ]
    can_execute = (has_tx or has_fraud_4) and not invalid_files
    if has_tx and not invalid_files:
        pipeline_mode = "DUAL"
        reason = None
    elif has_fraud_4 and not invalid_files:
        pipeline_mode = "FRAUD_ONLY"
        reason = None
    elif invalid_files:
        pipeline_mode = "INCOMPLETE"
        reason = "Perbaiki data: " + " | ".join(invalid_files)
    else:
        pipeline_mode = "INCOMPLETE"
        reason = "Sertakan dataset transaksi untuk menjalankan deteksi AML dan Fraud (atau 4 dataset relasional Fraud: customer, account, device, merchant)."

    return jsonify({
        "ok": True,
        "detected_files": [{
            "file_name": item["filename"],
            "detected_type": item["dataset_type"],
            "is_valid": item["validation"]["ok"],
            "missing_columns": item["validation"]["errors"],
            "quality_warnings": item["validation"]["warnings"],
            "row_count": item["row_count"],
        } for item in files],
        "pipeline_mode": pipeline_mode,
        "can_execute": can_execute,
        "validation_reason": reason,
        "relational_summary": {"overall_valid": can_execute},
    })


@dataset_bp.post("/api/datasets/process")
@require_roles(*OPS_WRITE_ROLES)
def process_dataset_endpoint():
    """Triggers backend processor for a staged dataset."""
    payload = request.get_json(silent=True) or {}
    dataset_id = str(payload.get("dataset_id", "")).strip()
    if not dataset_id:
        return jsonify({"ok": False, "error": "dataset_id wajib diisi."}), 400

    entry = next((x for x in read_registry() if x.get("dataset_id") == dataset_id), None)
    if not entry:
        return jsonify({"ok": False, "error": "Dataset tidak ditemukan."}), 404
    processing_status = str(entry.get("processing_status") or "").upper()
    if processing_status in {"PROCESSING", "PROCESSED", "SUCCESS", "COMPLETED"}:
        return jsonify({"ok": False, "error": "Dataset ini sedang atau sudah diproses; pemrosesan ulang ditolak untuk mencegah duplikasi."}), 409

    update_dataset_registry(dataset_id, processing_status="PROCESSING")
    result = process_staged_dataset(dataset_id)
    update_dataset_registry(
        dataset_id,
        processing_status="PROCESSED" if result.get("ok") else "FAILED",
        processing_result=result,
        processed_at=datetime.now(timezone.utc).isoformat() if result.get("ok") else None,
    )
    return jsonify({"ok": result.get("ok", False), "dataset_id": dataset_id, "processing": result}), (200 if result.get("ok") else 422)


@dataset_bp.post("/api/datasets/upload")
@require_roles(*OPS_WRITE_ROLES)
def upload_dataset():
    """Uploads CSV or Excel transaction files, validates them, and scores with ML."""
    current_usr = get_current_user()
    if current_usr:
        r = str(current_usr.get("role", "")).lower()
        if r not in ["admin", "analyst", "supervisor", "data_engineer"]:
            return jsonify({"ok": False, "error": f"Akses ditolak: role '{r}' tidak diizinkan mengunggah dataset."}), 403
        if r == "investigator":
            return jsonify({"ok": False, "error": "Peran Investigator dilarang mengunggah dataset."}), 403

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"ok": False, "error": "Pilih file CSV atau Excel (.xlsx) terlebih dahulu."}), 400

    suffix = Path(upload.filename).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls"}:
        return jsonify({"ok": False, "error": "Format file harus CSV (.csv) atau Excel (.xlsx, .xls)."}), 400

    raw = upload.read(MAX_UPLOAD_BYTES + 1)
    if not raw:
        return jsonify({"ok": False, "error": "File kosong."}), 400
    if len(raw) > MAX_UPLOAD_BYTES:
        return jsonify({"ok": False, "error": "Ukuran file melebihi batas 50 MB."}), 413

    try:
        if suffix == ".csv":
            frame = pd.read_csv(BytesIO(raw), low_memory=False)
        else:
            frame = pd.read_excel(BytesIO(raw), engine="openpyxl")
    except Exception as exc:
        return jsonify({"ok": False, "error": f"File tidak dapat dibaca: {exc}"}), 400

    if frame.empty:
        return jsonify({"ok": False, "error": "Dataset tidak memiliki baris data."}), 400

    frame.columns = [str(c).strip().lower() for c in frame.columns]

    has_amount = any(c in frame.columns for c in ["amount_idr", "amount", "amount_original"])
    has_time = any(c in frame.columns for c in ["value_datetime_utc", "transaction_time", "transaction_timestamp", "created_at"])
    if not has_amount or not has_time:
        return jsonify({
            "ok": False,
            "error": "Dataset harus memiliki kolom tanggal transaksi (value_datetime_utc / transaction_time) dan nominal (amount_idr / amount)."
        }), 400

    label_col = "scenario_label" if "scenario_label" in frame.columns else "source_label" if "source_label" in frame.columns else None
    if label_col:
        labels = frame[label_col].astype(str).str.strip().str.upper()
        label_counts = labels.value_counts(dropna=False).to_dict()
        unknown = sorted(set(labels.unique()) - ALLOWED_LABELS - {"NAN", "NONE", ""})
        label_summary = ", ".join(f"{k}: {int(v)}" for k, v in label_counts.items())
        label_warning = f"Label tidak dikenal: {', '.join(unknown)}" if unknown else None
    else:
        label_summary = "Tidak ada kolom label"
        label_warning = None

    time_col = next(
        (
            column
            for column in (
                "value_datetime_utc",
                "transaction_time",
                "transaction_timestamp",
                "created_at",
            )
            if column in frame.columns
        ),
        None,
    )
    amount_col = (
        "amount_idr" if "amount_idr" in frame.columns
        else "amount" if "amount" in frame.columns
        else "amount_original"
    )
    if time_col is None:
        return jsonify({"ok": False, "error": "Kolom waktu transaksi tidak ditemukan."}), 400
    valid_frame, quarantined_frame, quality_summary = _partition_transaction_quality(
        frame, time_col, amount_col
    )
    invalid_dt = quality_summary["invalid_datetime"]
    invalid_amount = (
        quality_summary["invalid_amount"] + quality_summary["negative_amount"]
    )

    dataset_name = (request.form.get("dataset_name") or Path(upload.filename).stem).strip()[:80]
    source = (request.form.get("source") or "Upload User").strip()[:120]
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(upload.filename).name)[:100] or f"dataset{suffix}"
    dataset_id = uuid.uuid4().hex[:12]
    stored_name = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{dataset_id}_{safe_name}"
    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    target = STAGING_DIR / stored_name
    target.write_bytes(raw)
    quarantine_name = None
    if not quarantined_frame.empty:
        quarantine_name = f"{Path(stored_name).stem}_quarantine.csv"
        quarantined_frame.to_csv(STAGING_DIR / quarantine_name, index=False)

    scoring_error = None
    scoring_stats = {}
    if not valid_frame.empty:
        try:
            new_scored, scoring_stats = score_and_integrate_dataset(
                valid_frame, dataset_id=dataset_id, dataset_name=dataset_name
            )
        except Exception as exc:
            scoring_error = str(exc)
            print(f"Error scoring upload: {exc}")

    entry = {
        "dataset_id": dataset_id,
        "dataset_name": dataset_name,
        "source": source,
        "filename": stored_name,
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "column_names": list(frame.columns),
        "label_summary": label_summary,
        "invalid_datetime_rows": invalid_dt,
        "invalid_amount_rows": invalid_amount,
        "accepted_rows": int(len(valid_frame)),
        "quarantined_rows": int(len(quarantined_frame)),
        "quarantine_filename": quarantine_name,
        "quality_summary": quality_summary,
        "label_warning": label_warning,
        "status": (
            "QUARANTINED" if valid_frame.empty
            else "PARTIAL_QUARANTINE" if not quarantined_frame.empty
            else "VALIDATED"
        ),
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "note": "Valid rows scored with ML Random Forest; invalid rows quarantined.",
        "processing_status": (
            "QUARANTINED" if valid_frame.empty
            else "FAILED" if scoring_error
            else "PARTIAL" if not quarantined_frame.empty
            else "PROCESSED"
        ),
        "scoring_stats": scoring_stats,
    }

    registry = read_registry()
    registry.insert(0, entry)
    write_registry(registry)

    if scoring_error:
        return jsonify({
            "ok": False,
            "error": "Scoring AML gagal; dataset belum berhasil diproses.",
            "details": scoring_error,
            "dataset": entry,
        }), 503

    if valid_frame.empty:
        return jsonify({
            "ok": False,
            "error": "Semua baris dikarantina; tidak ada transaksi yang di-score.",
            "dataset": entry,
        }), 422

    susp_count = scoring_stats.get("predicted_suspicious", 0)
    high_count = scoring_stats.get("high_risk", 0)
    msg = (f"{len(valid_frame):,} transaksi valid di-score dari {len(frame):,} baris "
           f"pada {upload.filename}; {len(quarantined_frame):,} baris dikarantina. "
           f"Model ML mendeteksi {susp_count:,} transaksi mencurigakan ({high_count:,} risiko tinggi). "
           f"Dashboard dan Alert Queue langsung diperbarui!")

    return jsonify({
        "ok": True,
        "message": msg,
        "dataset": entry,
        "scoring_stats": scoring_stats,
    }), 201


def _persist_aml_predictions(scored, batch_id, dataset_name, user_id):
    """Persist AML predictions and flagged alerts after transaction rows exist."""
    from backend.utils.db import bulk_upsert, get_db_cursor

    records = scored.to_dict(orient="records")
    prediction_rows = []
    alert_rows = []
    for row in records:
        transaction_id = str(row["transaction_id"])
        account_id = str(row["account_id"])
        score = float(row["risk_score"])
        risk_level = str(row["risk_level"])
        prediction = str(row["prediction"])
        prediction_id = f"AML-{batch_id[-12:]}-{uuid.uuid5(uuid.NAMESPACE_URL, transaction_id).hex[:20]}"
        prediction_rows.append((
            prediction_id, transaction_id, batch_id, prediction, score, risk_level, "AML-RF"
        ))

        if prediction == "SUSPICIOUS":
            priority = "Critical" if score >= 0.8 else "High" if score >= 0.6 else "Medium"
            alert_rows.append((
                f"AML-{batch_id[-12:]}-{transaction_id}",
                transaction_id,
                account_id,
                "AML",
                priority,
                score * 100.0,
                risk_level,
                prediction,
                str(row.get("synthetic_pattern") or "BATCH_UPLOAD"),
                float(row.get("amount_idr") or 0.0),
                "OPEN",
                "Unassigned",
                "2h 15m",
                f"AML Random Forest risk score: {score * 100.0:.1f}%.",
                str(row.get("source_label") or "NEW_UPLOAD"),
                True,
                True,
                batch_id,
                dataset_name,
                user_id,
                "AML",
            ))

    with get_db_cursor(commit=True) as cursor:
        bulk_upsert(
            cursor,
            """
            INSERT INTO aml_predictions (
                prediction_id, transaction_id, upload_batch_id, prediction,
                risk_score, risk_level, model_version
            )
            """,
            7,
            prediction_rows,
            """
            ON CONFLICT (prediction_id) DO UPDATE SET
                prediction = EXCLUDED.prediction,
                risk_score = EXCLUDED.risk_score,
                risk_level = EXCLUDED.risk_level
            """,
        )
        cursor.execute("UPDATE alerts SET is_latest = FALSE WHERE alert_type = 'AML' AND is_latest = TRUE")
        bulk_upsert(
            cursor,
            """
            INSERT INTO alerts (
                alert_id, transaction_id, account_id, alert_type, priority,
                risk_score, risk_level, prediction, synthetic_pattern, amount_idr,
                status, assignee, sla, reason, source_label, is_uploaded, is_latest,
                upload_batch_id, dataset_name, user_id, detection_type
            )
            """,
            21,
            alert_rows,
            """
            ON CONFLICT (alert_id) DO UPDATE SET
                risk_score = EXCLUDED.risk_score,
                risk_level = EXCLUDED.risk_level,
                priority = EXCLUDED.priority,
                upload_batch_id = EXCLUDED.upload_batch_id,
                dataset_name = EXCLUDED.dataset_name,
                is_latest = TRUE
            """,
        )
        cursor.execute(
            """
            UPDATE upload_batches
            SET upload_type = 'DUAL',
                dataset_name = %s,
                fraud_status = 'COMPLETED',
                aml_status = 'COMPLETED',
                overall_status = 'COMPLETED'
            WHERE batch_id = %s
            """,
            (dataset_name, batch_id),
        )

    return len(alert_rows)


def _persist_quarantine_rows(
    batch_id,
    filename,
    dataset_name,
    user_id,
    quarantined_frame,
    received_rows,
    accepted_rows,
    quality_summary,
    files_summary,
    batch_exists,
):
    """Persist quarantine reasons and row data in Supabase for serverless durability."""
    if quarantined_frame.empty:
        return

    from backend.utils.db import get_db_cursor

    row_data = json.loads(
        quarantined_frame.drop(columns=["quarantine_reason"]).to_json(
            orient="records",
            date_format="iso",
        )
    )
    records = []
    for (row_index, row), values in zip(
        quarantined_frame.iterrows(),
        row_data,
    ):
        records.append((
            batch_id,
            int(row_index) + 2,
            str(row["quarantine_reason"]),
            json.dumps(values, ensure_ascii=False),
        ))

    with get_db_cursor(commit=True) as cursor:
        if batch_exists:
            cursor.execute(
                """
                UPDATE public.upload_batches
                SET received_rows = %s,
                    quarantined_rows = %s,
                    quarantine_summary = %s::jsonb,
                    overall_status = 'PARTIAL',
                    status = 'PARTIAL'
                WHERE batch_id = %s
                """,
                (
                    int(received_rows),
                    int(len(quarantined_frame)),
                    json.dumps(quality_summary),
                    batch_id,
                ),
            )
        else:
            cursor.execute(
                """
                INSERT INTO public.upload_batches (
                    batch_id, filename, dataset_name, total_rows, status,
                    upload_type, user_id, files_summary, processed_at,
                    fraud_status, aml_status, overall_status, received_rows,
                    quarantined_rows, quarantine_summary
                )
                VALUES (%s, %s, %s, %s, 'QUARANTINED', 'DUAL', %s, %s, NOW(),
                        'NOT_RUN', 'NOT_RUN', 'QUARANTINED', %s, %s, %s::jsonb)
                ON CONFLICT (batch_id) DO NOTHING
                """,
                (
                    batch_id,
                    filename[:255],
                    dataset_name,
                    int(accepted_rows),
                    user_id,
                    json.dumps(files_summary, ensure_ascii=False),
                    int(received_rows),
                    int(len(quarantined_frame)),
                    json.dumps(quality_summary),
                ),
            )

        insert_quarantined_sql = """
            INSERT INTO public.quarantined_upload_rows
                (batch_id, row_number, quarantine_reason, row_data)
            VALUES (%s, %s, %s, %s::jsonb)
            ON CONFLICT (batch_id, row_number) DO UPDATE SET
                quarantine_reason = EXCLUDED.quarantine_reason,
                row_data = EXCLUDED.row_data
        """
        insert_upload_errors_sql = """
            INSERT INTO public.upload_errors (batch_id, row_number, error_message)
            VALUES (%s, %s, %s)
        """
        for start in range(0, len(records), 500):
            chunk = records[start:start + 500]
            cursor.executemany(insert_quarantined_sql, chunk)
            cursor.executemany(
                insert_upload_errors_sql,
                [(batch, row_number, reason) for batch, row_number, reason, _ in chunk],
            )


@dataset_bp.post("/api/datasets/unified-upload")
@require_roles(*OPS_WRITE_ROLES)
def unified_upload():
    """Scores uploaded transactions through both AML and Fraud pipelines."""
    current_usr = get_current_user()
    if current_usr:
        role = str(current_usr.get("role", "")).lower()
        if role not in {"admin", "analyst", "supervisor", "data_engineer"}:
            return jsonify({"ok": False, "error": f"Akses ditolak: role '{role}' tidak diizinkan mengunggah dataset."}), 403

    auto_process = request.form.get("auto_process", "true").strip().lower()
    if auto_process not in {"true", "1", "yes", "on"}:
        return jsonify({
            "ok": False,
            "error": "Pemrosesan AML dan Fraud harus dijalankan saat upload; nonaktifkan opsi upload tanpa scoring tidak didukung.",
        }), 400

    frames, files, error, status = _read_upload_frames(request.files.getlist("files"))
    if error:
        return jsonify({"ok": False, "error": error}), status
    transaction = frames.get("transaction")
    has_fraud_4 = all(k in frames for k in ("account", "customer", "device", "merchant"))
    aml_batch_id = (request.form.get("aml_batch_id") or "").strip() or None
    if transaction is None and not has_fraud_4:
        return jsonify({"ok": False, "error": "Dataset transaksi wajib disertakan untuk scoring AML dan Fraud."}), 400

    validation_errors = [
        f"{item['filename']}: {'; '.join(item['validation']['errors'])}"
        for item in files
        if not item["validation"]["ok"]
    ]
    if validation_errors:
        return jsonify({"ok": False, "error": "Data tidak valid: " + " | ".join(validation_errors)}), 400

    original_transaction_rows = int(len(transaction)) if transaction is not None else 0
    quarantined_frame = pd.DataFrame()
    quality_summary = {}
    if transaction is not None:
        time_col = next(
            (
                column
                for column in (
                    "value_datetime_utc",
                    "transaction_time",
                    "transaction_timestamp",
                    "created_at",
                    "time",
                )
                if column in transaction.columns
            ),
            None,
        )
        amount_col = next(
            (
                column
                for column in ("amount_idr", "amount", "amount_original")
                if column in transaction.columns
            ),
            None,
        )
        if time_col is None or amount_col is None:
            return jsonify({
                "ok": False,
                "error": "Kolom waktu dan nominal transaksi diperlukan untuk validasi baris.",
            }), 400
        transaction, quarantined_frame, quality_summary = _partition_transaction_quality(
            transaction, time_col, amount_col
        )
        transaction = transaction.reset_index(drop=True)
        frames["transaction"] = transaction

    batch_id = f"FCIP-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
    dataset_name = (request.form.get("dataset_name") or "FCIP Unified Batch").strip()[:80]
    user_id = current_usr.get("user_id") if current_usr else "usr_admin"
    uploaded_at = datetime.now(timezone.utc).isoformat()
    safe_names = []
    for item in files:
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(item["filename"]).name)[:100]
        stored_name = f"{batch_id}_{safe_name}"
        if not os.getenv("VERCEL"):
            STAGING_DIR.mkdir(parents=True, exist_ok=True)
            (STAGING_DIR / stored_name).write_bytes(item["raw"])
        safe_names.append(stored_name)

    quarantine_name = None
    if not quarantined_frame.empty:
        quarantine_name = f"{batch_id}_quarantine.csv"
        if not os.getenv("VERCEL"):
            STAGING_DIR.mkdir(parents=True, exist_ok=True)
            quarantined_frame.to_csv(STAGING_DIR / quarantine_name, index=False)

    def save_registry(processing_status, aml_status, fraud_status, aml_stats=None, fraud_stats=None, dtype="DUAL", row_count=0):
        entry = {
            "dataset_id": batch_id,
            "upload_id": batch_id,
            "dataset_name": dataset_name,
            "dataset_type": dtype,
            "category": dtype,
            "filename": ", ".join(safe_names),
            "filenames": safe_names,
            "total_files": len(files),
            "rows": int(row_count),
            "accepted_rows": int(row_count),
            "received_rows": original_transaction_rows,
            "quarantined_rows": int(len(quarantined_frame)),
            "quality_summary": quality_summary,
            "quarantine_filename": quarantine_name,
            "quarantine_url": f"/api/datasets/{batch_id}/quarantine" if quarantine_name else None,
            "uploaded_at": uploaded_at,
            "user_id": user_id,
            "processing_status": processing_status,
            "aml_status": aml_status,
            "fraud_status": fraud_status,
            "scoring_stats": aml_stats or {},
            "fraud_stats": fraud_stats or {},
        }
        registry = read_registry()
        registry.insert(0, entry)
        write_registry(registry)

    if transaction is not None and transaction.empty:
        save_registry(
            "QUARANTINED",
            "NOT_RUN",
            "NOT_RUN",
            dtype="DUAL",
            row_count=0,
        )
        try:
            _persist_quarantine_rows(
                batch_id,
                ", ".join(safe_names),
                dataset_name,
                user_id,
                quarantined_frame,
                original_transaction_rows,
                0,
                quality_summary,
                safe_names,
                batch_exists=False,
            )
        except Exception as exc:
            update_dataset_registry(
                batch_id,
                processing_status="FAILED",
                persistence_error=f"{type(exc).__name__}: {exc}",
            )
            return jsonify({
                "ok": False,
                "error": "Baris karantina dibuat, tetapi gagal disimpan ke Supabase.",
                "details": str(exc),
                "batch_id": batch_id,
            }), 503
        return jsonify({
            "ok": False,
            "error": "Semua baris transaksi dikarantina; tidak ada transaksi yang di-score.",
            "batch_id": batch_id,
            "overall_status": "QUARANTINED",
            "accepted_rows": 0,
            "quarantined_rows": int(len(quarantined_frame)),
            "quality_summary": quality_summary,
            "quarantine_url": f"/api/datasets/{batch_id}/quarantine",
        }), 422

    if transaction is None and has_fraud_4:
        try:
            from backend.fraud.processor import execute_fraud_pipeline

            fraud_result = execute_fraud_pipeline(
                frames=frames,
                user_id=user_id,
                batch_id=batch_id,
                dataset_name=dataset_name,
                aml_batch_id=aml_batch_id,
            )
        except Exception as exc:
            save_registry("FAILED", "NOT_RUN", "FAILED", dtype="FRAUD")
            return jsonify({"ok": False, "error": f"Fraud scoring gagal: {exc}", "batch_id": batch_id}), 500

        if not fraud_result.get("ok"):
            save_registry("FAILED", "NOT_RUN", "FAILED", None, fraud_result, dtype="FRAUD")
            return jsonify({
                "ok": False,
                "error": fraud_result.get("error", "Fraud scoring gagal."),
                "details": fraud_result.get("details"),
                "batch_id": batch_id,
            }), 422

        total_tx = int(fraud_result.get("total_transactions", 0))
        save_registry("COMPLETED", "NOT_RUN", "COMPLETED", None, fraud_result, dtype="FRAUD", row_count=total_tx)
        sample_transactions = [
            {
                "transaction_id": str(row.get("transaction_id", "")),
                "account_id": str(row.get("account_id", "")),
                "amount_idr": float(row.get("amount_idr") or 0.0),
                "channel": str(row.get("channel") or "MOBILE_APP"),
                "aml_score": 0.0,
                "fraud_score": float(row.get("fraud_score") or 0.0),
                "risk_level": str(row.get("risk_level") or "LOW"),
                "rules_triggered": row.get("rules_triggered", "NONE"),
            }
            for row in fraud_result.get("sample_transactions", [])[:15]
        ]
        return jsonify({
            "ok": True,
            "message": f"Berhasil memproses {total_tx:,} transaksi melalui pipeline Fraud (sumber AML: {fraud_result.get('source_aml_dataset_name', aml_batch_id or 'terkini')}).",
            "batch_id": batch_id,
            "upload_type": "FRAUD",
            "total_transactions": total_tx,
            "overall_status": "COMPLETED",
            "aml_status": "NOT_RUN",
            "aml_suspicious": 0,
            "aml_alerts_created": 0,
            "fraud_status": "COMPLETED",
            "fraud_detected": fraud_result.get("predicted_suspicious", 0),
            "fraud_alerts_created": fraud_result.get("fraud_alerts_created", 0),
            "sample_transactions": sample_transactions,
        }), 201

    tx_rows = int(len(transaction))
    ref_frames = {
        key: frames[key]
        for key in ("account", "customer", "device", "merchant")
        if key in frames
    }
    try:
        scored, aml_stats = score_and_integrate_dataset(
            transaction,
            dataset_id=batch_id,
            dataset_name=dataset_name,
            persist=False,
            ref_frames=ref_frames,
        )
    except Exception as exc:
        save_registry("FAILED", "FAILED", "NOT_RUN", row_count=tx_rows)
        return jsonify({"ok": False, "error": f"AML scoring gagal: {exc}", "batch_id": batch_id}), 503

    try:
        from backend.fraud.processor import execute_fraud_pipeline

        fraud_result = execute_fraud_pipeline(
            frames=frames,
            user_id=user_id,
            batch_id=batch_id,
            dataset_name=dataset_name,
        )
    except Exception as exc:
        save_registry("PARTIAL", "NOT_SAVED", "FAILED", aml_stats, row_count=tx_rows)
        return jsonify({"ok": False, "partial": True, "error": f"Fraud scoring gagal: {exc}", "batch_id": batch_id}), 500

    if not fraud_result.get("ok"):
        save_registry("FAILED", "NOT_SAVED", "FAILED", aml_stats, fraud_result, row_count=tx_rows)
        return jsonify({
            "ok": False,
            "error": fraud_result.get("error", "Fraud scoring gagal."),
            "details": fraud_result.get("details"),
            "batch_id": batch_id,
        }), 422

    try:
        persist_scored_upload(scored)
        aml_alerts_created = _persist_aml_predictions(scored, batch_id, dataset_name, user_id)
    except Exception as exc:
        save_registry("PARTIAL", "FAILED", "COMPLETED", aml_stats, fraud_result, row_count=tx_rows)
        return jsonify({
            "ok": False,
            "partial": True,
            "error": f"Fraud selesai, tetapi penyimpanan hasil AML gagal: {exc}",
            "batch_id": batch_id,
        }), 500

    if not quarantined_frame.empty:
        try:
            _persist_quarantine_rows(
                batch_id,
                ", ".join(safe_names),
                dataset_name,
                user_id,
                quarantined_frame,
                original_transaction_rows,
                tx_rows,
                quality_summary,
                safe_names,
                batch_exists=True,
            )
        except Exception as exc:
            save_registry("PARTIAL", "FAILED", "COMPLETED", aml_stats, fraud_result, row_count=tx_rows)
            return jsonify({
                "ok": False,
                "partial": True,
                "error": "Scoring selesai, tetapi baris karantina gagal disimpan ke Supabase.",
                "details": str(exc),
                "batch_id": batch_id,
            }), 503

    overall_status = "PARTIAL" if not quarantined_frame.empty else "COMPLETED"
    save_registry(overall_status, "COMPLETED", "COMPLETED", aml_stats, fraud_result, row_count=tx_rows)
    fraud_samples = {
        row["transaction_id"]: row
        for row in fraud_result.get("sample_transactions", [])
    }
    sample_transactions = []
    for row in scored.head(15).to_dict(orient="records"):
        fraud_row = fraud_samples.get(str(row["transaction_id"]), {})
        sample_transactions.append({
            "transaction_id": str(row["transaction_id"]),
            "account_id": str(row["account_id"]),
            "amount_idr": float(row["amount_idr"]),
            "channel": str(row["channel"]),
            "aml_score": float(row["risk_score"]),
            "fraud_score": float(fraud_row.get("fraud_score", 0.0)),
            "risk_level": str(row["risk_level"]),
            "rules_triggered": fraud_row.get("rules_triggered", "NONE"),
        })

    return jsonify({
        "ok": True,
        "message": (
            f"Berhasil memproses {len(transaction):,} transaksi valid dari "
            f"{original_transaction_rows:,} baris dengan AML dan Fraud; "
            f"{len(quarantined_frame):,} baris dikarantina. "
            f"AML mendeteksi {aml_stats['predicted_suspicious']:,}; "
            f"Fraud mendeteksi {fraud_result.get('predicted_suspicious', 0):,}."
        ),
        "batch_id": batch_id,
        "upload_type": "DUAL",
        "total_transactions": int(len(transaction)),
        "overall_status": overall_status,
        "aml_status": "COMPLETED",
        "aml_suspicious": aml_stats["predicted_suspicious"],
        "aml_alerts_created": aml_alerts_created,
        "fraud_status": "COMPLETED",
        "fraud_detected": fraud_result.get("predicted_suspicious", 0),
        "fraud_alerts_created": fraud_result.get("fraud_alerts_created", 0),
        "accepted_rows": len(transaction),
        "quarantined_rows": int(len(quarantined_frame)),
        "quality_summary": quality_summary,
        "quarantine_url": f"/api/datasets/{batch_id}/quarantine" if quarantine_name else None,
        "sample_transactions": sample_transactions,
    }), 201


@dataset_bp.route("/api/dummy/generate", methods=["GET", "POST"])
@require_roles(*OPS_WRITE_ROLES)
def api_generate_dummy():
    """Generates synthetic test transactions."""
    try:
        records = generate_dummy_batch()
        return jsonify({"ok": True, "count": len(records), "transactions": records})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@dataset_bp.post("/api/fraud/upload")
@require_roles(*OPS_WRITE_ROLES)
def upload_fraud():
    """Processes relational Fraud multi-dataset uploads with the fraud classifier."""
    try:
        from backend.fraud.processor import execute_fraud_pipeline
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Modul Fraud processor tidak tersedia: {exc}"}), 500

    uploaded_files = request.files.getlist("files")
    if not uploaded_files:
        single_f = request.files.get("file")
        if single_f:
            uploaded_files = [single_f]

    if not uploaded_files:
        return jsonify({"ok": False, "error": "Pilih minimal satu file dataset Fraud."}), 400
    type_overrides = {
        upload.filename: request.form.get(f"type_{upload.filename}") or request.form.get("dataset_type")
        for upload in uploaded_files
        if upload.filename
    }
    frames, _, error, status = _read_upload_frames(uploaded_files, type_overrides)
    if error:
        return jsonify({"ok": False, "error": error}), status
    if "transaction" not in frames:
        return jsonify({"ok": False, "error": "Dataset transaksi ('transaction') wajib disertakan dalam upload Fraud."}), 400

    batch_name = (request.form.get("dataset_name") or "Fraud Dataset Batch").strip()[:80]
    threshold_input = request.form.get("threshold")
    try:
        threshold = float(threshold_input) if threshold_input not in (None, "") else None
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "threshold harus berupa angka antara 0 dan 1."}), 400
    if threshold is not None and not 0 <= threshold <= 1:
        return jsonify({"ok": False, "error": "threshold harus antara 0 dan 1."}), 400

    batch_id = f"FRD-BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    current_user = get_current_user()
    user_id = current_user.get("user_id") if current_user else "usr_admin"

    try:
        pipeline_res = execute_fraud_pipeline(
            frames=frames,
            user_id=user_id,
            batch_id=batch_id,
            dataset_name=batch_name,
            threshold=threshold
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Eksekusi model Fraud gagal: {exc}"}), 500

    if not pipeline_res.get("ok"):
        return jsonify(pipeline_res), 422

    # Map pipeline result for frontend
    total_tx = pipeline_res.get("total_transactions", 0)
    susp_cnt = pipeline_res.get("predicted_suspicious", 0)
    risk_breakdown = pipeline_res.get("risk_breakdown", {})
    high_cnt = risk_breakdown.get("high", 0) + risk_breakdown.get("critical", 0)
    alerts_created = pipeline_res.get("fraud_alerts_created", 0)

    # Format sample transactions for preview table
    sample_txs = []
    if "sample_alerts" in pipeline_res:
        for sa in pipeline_res["sample_alerts"]:
            score_float = float(sa.get("risk_score", 0)) / 100.0 if float(sa.get("risk_score", 0)) > 1.0 else float(sa.get("risk_score", 0))
            sample_txs.append({
                "transaction_id": sa.get("transaction_id"),
                "account_id": sa.get("account_id"),
                "amount_idr": sa.get("amount_idr"),
                "channel": "MOBILE_APP",
                "fraud_score": score_float,
                "risk_level": sa.get("risk_level", "HIGH"),
                "rules_triggered": sa.get("reason", "Fraud model")
            })

    frontend_pipeline_result = {
        "total_transactions": total_tx,
        "fraud_detected": susp_cnt,
        "high_risk": high_cnt,
        "alerts_created": alerts_created,
        "sample_transactions": sample_txs
    }

    # Register in dataset_registry so global selectors see it
    registry_entry = {
        "dataset_id": batch_id,
        "upload_id": batch_id,
        "dataset_name": batch_name,
        "dataset_type": "FRAUD",
        "category": "FRAUD",
        "filename": f"{batch_id}.csv",
        "rows": total_tx,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "processing_status": "COMPLETED",
        "note": "Scored with the fraud classification pipeline and integrated into alerts."
    }
    registry = read_registry()
    registry.insert(0, registry_entry)
    write_registry(registry)

    return jsonify({
        "ok": True,
        "message": f"Dataset Fraud '{batch_name}' berhasil diproses oleh model Fraud! {susp_cnt} transaksi ditandai suspicious.",
        "batch_id": batch_id,
        "pipeline_result": frontend_pipeline_result
    }), 201


@dataset_bp.post("/api/fraud/process")
@require_roles(*OPS_WRITE_ROLES)
def process_fraud_batch():
    """Executes fraud model scoring against an existing AML batch."""
    try:
        from backend.fraud.processor import execute_fraud_pipeline
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Modul Fraud processor tidak tersedia: {exc}"}), 500

    payload = request.get_json(silent=True) or {}
    batch_id = str(payload.get("batch_id") or "").strip() or None
    threshold_input = payload.get("threshold")
    try:
        threshold = float(threshold_input) if threshold_input is not None else None
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "threshold harus berupa angka antara 0 dan 1."}), 400
    if threshold is not None and not 0 <= threshold <= 1:
        return jsonify({"ok": False, "error": "threshold harus antara 0 dan 1."}), 400

    current_usr = get_current_user()
    user_id = current_usr.get("user_id") if current_usr else "usr_admin"
    res = execute_fraud_pipeline(
        frames={},
        user_id=user_id,
        dataset_name=f"Fraud Re-score ({batch_id or 'Latest AML'})",
        threshold=threshold,
        aml_batch_id=batch_id,
    )
    return jsonify(res), (200 if res.get("ok") else 422)


@dataset_bp.get("/api/fraud/batches")
@require_roles(*OPS_READ_ROLES)
def get_fraud_batches():
    """Returns list of processed fraud dataset batches from upload_batches table."""
    try:
        from backend.utils.db import get_db_cursor
        with get_db_cursor(commit=False) as cur:
            cur.execute("""
                SELECT 
                    batch_id, dataset_name, filename, total_rows, predicted_suspicious,
                    high_risk, medium_risk, low_risk, status AS processing_status,
                    user_id, created_at, files_summary
                FROM upload_batches
                WHERE upload_type = 'FRAUD' OR dataset_name LIKE '%Fraud%'
                ORDER BY created_at DESC
                LIMIT 50
            """)
            batches = cur.fetchall() or []
            for b in batches:
                if b.get("created_at") and hasattr(b["created_at"], "strftime"):
                    b["created_at"] = b["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            return jsonify({"ok": True, "batches": batches})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat fraud batches: {exc}"}), 500


@dataset_bp.post("/api/datasets/<upload_id>/close")
@require_roles("admin", "supervisor")
def close_dataset_endpoint(upload_id):
    """Marks an upload batch as CLOSED so it no longer appears as active."""
    try:
        from backend.config.settings import MYSQL_AVAILABLE
        from backend.utils.db import get_db_cursor

        if not MYSQL_AVAILABLE:
            return jsonify({"ok": False, "error": "Database tidak tersedia"}), 503

        current_user = get_current_user()
        actor = (
            current_user.get("name") or current_user.get("email")
            if current_user else "System Admin"
        )
        with get_db_cursor(commit=True) as cur:
            cur.execute("SELECT batch_id, dataset_name, upload_type FROM upload_batches WHERE batch_id = %s", (upload_id,))
            batch = cur.fetchone()
            if not batch:
                return jsonify({"ok": False, "error": f"Dataset {upload_id} tidak ditemukan."}), 404
            cur.execute("UPDATE upload_batches SET status = 'CLOSED' WHERE batch_id = %s", (upload_id,))
            cur.execute(
                "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                (actor, "CLOSE_DATASET", f"Batch {upload_id} ({batch.get('dataset_name')})", "SUCCESS")
            )
        return jsonify({
            "ok": True,
            "message": f"Dataset {batch.get('dataset_name') or upload_id} berhasil ditutup (CLOSED). Status telah diperbarui dan tidak lagi aktif pada sistem.",
            "upload_id": upload_id,
            "status": "CLOSED",
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500

