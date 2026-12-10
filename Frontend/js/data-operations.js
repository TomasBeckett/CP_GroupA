/**
 * FCIP Unified Data Operations & AI Model Health
 * Automatic Dataset Recognition, Relational Integrity Validation, Dual Pipeline Execution, and Diagnostic Scoring.
 */
'use strict';

// Global state for Unified Data Upload & V3 Metrics
let stagedFiles = [];
let detectionResult = null;
let lastProcessedTransactions = [];
let cachedAmlMetrics = null;
let cachedFraudMetrics = null;
let activeEvalFilter = 'both';

function formatFileSize(bytes) {
  if (!bytes || isNaN(bytes)) return '0 B';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
}

function formatNumber(n) {
  return new Intl.NumberFormat('id-ID').format(Number(n) || 0);
}

function formatRupiah(amount) {
  return 'Rp ' + new Intl.NumberFormat('id-ID').format(Number(amount) || 0);
}

// =========================================================================
// 1. HEALTH & V3 MODEL METRICS
// =========================================================================
function fmtMetric4(val) {
  const num = Number(val);
  return Number.isFinite(num) ? num.toFixed(4).replace('.', ',') : '—';
}

function fmtPct(val, digits = 2) {
  const num = Number(val);
  return Number.isFinite(num) ? `${(num * 100).toFixed(digits).replace('.', ',')}%` : '—';
}

function formatShortPeriod(startStr, endStr) {
  if (!startStr || !endStr) return '—';
  const fmt = (raw) => {
    const dt = new Date(String(raw).replace(' ', 'T') + 'Z');
    if (Number.isNaN(dt.getTime())) return String(raw).slice(0, 10);
    return dt.toLocaleDateString('id-ID', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' });
  };
  return `${fmt(startStr)} – ${fmt(endStr)}`;
}

async function refreshHealth() {
  try {
    const [data, amlRes, fraudRes] = await Promise.all([
      API.getHealth().catch(() => null),
      API.getModelMetrics().catch(() => null),
      API.getFraudMetrics().catch(() => null),
    ]);

    if (amlRes?.ok && amlRes.metrics) cachedAmlMetrics = amlRes.metrics;
    if (fraudRes?.ok && fraudRes.metrics) cachedFraudMetrics = fraudRes.metrics;

    const dbPill = $('#healthDbPill');
    const modelPill = $('#healthModelPill');
    const modelTag = $('#modelTag');

    if (data?.ok) {
      const dbConnected = Boolean(data.database_connected || data.database?.ok);
      const amlReady = Boolean(data.models?.aml);
      const fraudReady = Boolean(data.models?.fraud || data.fraud_model_ready);
      const bothReady = amlReady && fraudReady;

      if (dbPill) {
        dbPill.innerHTML = `<span class="dot ${dbConnected ? 'green' : 'red'}"></span> Supabase: ${dbConnected ? 'Connected' : 'Disconnected'}`;
      }
      if (modelPill) {
        modelPill.innerHTML = `<span class="dot ${bothReady ? 'cyan' : 'amber'}"></span> Dual Pipeline: Supervised Random Forest V3 (AML &amp; Fraud)`;
      }
      if (modelTag) {
        modelTag.className = bothReady ? 'tag green' : 'tag amber';
        modelTag.textContent = bothReady ? 'V3 Ready' : 'Partial';
      }
      if ($('#modelStatusText')) {
        $('#modelStatusText').textContent = bothReady
          ? `Aktif: ${data.aml_model_path || 'AML V3'} & ${data.fraud_model_path || 'Fraud V3'}`
          : 'Salah satu model V3 belum termuat sepenuhnya.';
      }
      $('#featureCount') && ($('#featureCount').textContent = data.feature_count || 46);
    }

    const amlTrees = cachedAmlMetrics?.parameters?.n_estimators || 150;
    const amlThr = cachedAmlMetrics?.decision_threshold ?? 0.674719;
    const fraudThr = cachedFraudMetrics?.decision_threshold ?? 0.694745;

    $('#amlTreeCount') && ($('#amlTreeCount').textContent = amlTrees);
    $('#amlThrMeta') && ($('#amlThrMeta').textContent = `Random Forest · Thr ${fmtPct(amlThr)}`);
    $('#fraudTreeCount') && ($('#fraudTreeCount').textContent = 150);
    $('#fraudThrMeta') && ($('#fraudThrMeta').textContent = `Random Forest · Thr ${fmtPct(fraudThr)}`);

    const trRows = cachedAmlMetrics?.train_rows || cachedFraudMetrics?.train_rows || 70000;
    const vaRows = cachedAmlMetrics?.validation_rows || cachedFraudMetrics?.validation_rows || 15000;
    const teRows = cachedAmlMetrics?.test_rows || cachedFraudMetrics?.test_rows || 15000;
    $('#splitSummaryCount') && ($('#splitSummaryCount').textContent = `${Math.round(trRows / 1000)}k / ${Math.round(vaRows / 1000)}k / ${Math.round(teRows / 1000)}k`);

    const dsSource = cachedFraudMetrics?.dataset_source || cachedAmlMetrics?.dataset_source;
    if (dsSource && $('#v3DatasetSource')) $('#v3DatasetSource').textContent = dsSource;

    if (cachedFraudMetrics?.train_period_start) {
      $('#trainPeriodText') && ($('#trainPeriodText').textContent = formatShortPeriod(cachedFraudMetrics.train_period_start, cachedFraudMetrics.train_period_end));
      $('#valPeriodText') && ($('#valPeriodText').textContent = formatShortPeriod(cachedFraudMetrics.validation_period_start, cachedFraudMetrics.validation_period_end));
      $('#testPeriodText') && ($('#testPeriodText').textContent = formatShortPeriod(cachedFraudMetrics.test_period_start, cachedFraudMetrics.test_period_end));
    }

    renderV3EvaluationCharts(activeEvalFilter);
  } catch (err) {
    console.warn('Health check error:', err);
  }
}

function buildEvalCardHtml(kind, metrics) {
  if (!metrics) {
    return `
      <div class="eval-card ${kind}">
        <div class="eval-card-head">
          <div>
            <strong>${kind === 'aml' ? 'AML Random Forest V3' : 'Fraud Random Forest V3'}</strong>
            <small>Metrik JSON belum tersedia.</small>
          </div>
          <span class="tag gray">Unavailable</span>
        </div>
      </div>`;
  }

  const isAml = kind === 'aml';
  const title = isAml ? 'AML Random Forest V3' : 'Fraud Random Forest V3';
  const targetCol = isAml ? 'scenario_label' : (metrics.target_label_column || 'fraud_label');
  const trainF1 = Number(isAml ? metrics.train_f1 : metrics.train_f1_suspicious) || 0;
  const valF1 = Number(metrics.validation_f1_suspicious) || 0;
  const testF1 = Number(metrics.test_f1_suspicious ?? metrics.f1_suspicious) || 0;
  const trainAuc = Number(metrics.train_roc_auc) || 0;
  const testAuc = Number(metrics.test_roc_auc) || 0;
  const aucGap = Math.abs(trainAuc - testAuc);
  const prAuc = Number(metrics.test_pr_auc) || 0;
  const precision = Number(metrics.precision_suspicious) || 0;
  const recall = Number(metrics.recall_suspicious) || 0;
  const accuracy = Number(metrics.classification_report?.accuracy) || 0;
  const thr = Number(metrics.decision_threshold) || 0.5;
  const cm = Array.isArray(metrics.confusion_matrix) ? metrics.confusion_matrix : [[0, 0], [0, 0]];
  const tn = Number(cm[0]?.[0]) || 0;
  const fp = Number(cm[0]?.[1]) || 0;
  const fn = Number(cm[1]?.[0]) || 0;
  const tp = Number(cm[1]?.[1]) || 0;
  const normalTotal = tn + fp || 1;
  const suspTotal = fn + tp || 1;

  let patternBlock = '';
  if (!isAml && metrics.pattern_detection_rates && typeof metrics.pattern_detection_rates === 'object') {
    const priorityOrder = [
      'FRAUD_COMPROMISED_DEVICE',
      'P03_RAPID_FUND_MOVEMENT',
      'SUSPICIOUS_HARD_CASE',
      'LEGITIMATE_RISK_LIKE_ACTIVITY',
      'NORMAL',
    ];
    const rows = priorityOrder
      .filter(k => metrics.pattern_detection_rates[k])
      .map(k => ({ name: k, ...metrics.pattern_detection_rates[k] }));
    if (rows.length) {
      patternBlock = `
        <div class="eval-subblock">
          <div class="eval-sub-title">
            <span>Deteksi per Pola Simulasi (Test)</span>
            <small>Prevalensi Fraud: ${fmtPct(suspTotal / (metrics.test_rows || 15000), 1)}</small>
          </div>
          ${rows.map(r => {
            const ratePct = Math.min(100, Math.max(0, Number(r.detection_rate || 0) * 100));
            const barColor = ratePct >= 50 ? 'var(--red)' : ratePct >= 10 ? 'var(--amber)' : 'var(--accent-soft)';
            return `
              <div class="eval-bar-row">
                <div class="eval-bar-lbl">
                  <span>${escapeHtml(r.name)} (${formatNumber(r.detected_suspicious)}/${formatNumber(r.total)})</span>
                  <strong>${fmtPct(r.detection_rate, 2)}</strong>
                </div>
                <div class="meter"><span style="width:${ratePct > 0 ? Math.max(2, ratePct) : 0}%;background:${barColor}"></span></div>
              </div>`;
          }).join('')}
        </div>`;
    }
  }

  return `
    <div class="eval-card ${kind}">
      <div class="eval-card-head">
        <div>
          <strong>${title}</strong>
          <small>Target: <code>${escapeHtml(targetCol)}</code> · Thr Validation: ${fmtMetric4(thr)}</small>
        </div>
        <span class="tag ${isAml ? 'cyan' : 'red'}">${escapeHtml(metrics.artifact_suffix || '_v3')}</span>
      </div>

      <div class="eval-subblock">
        <div class="eval-sub-title">
          <span>Progresi F1 SUSPICIOUS (Train → Val → Test)</span>
          <small>Target optimasi threshold</small>
        </div>
        <div class="eval-bar-row">
          <div class="eval-bar-lbl"><span>1 · Train (70.000 baris)</span><strong>${fmtMetric4(trainF1)}</strong></div>
          <div class="meter"><span style="width:${(trainF1 * 100).toFixed(1)}%;background:var(--accent)"></span></div>
        </div>
        <div class="eval-bar-row">
          <div class="eval-bar-lbl"><span>2 · Validation (15.000 baris)</span><strong>${fmtMetric4(valF1)}</strong></div>
          <div class="meter"><span style="width:${(valF1 * 100).toFixed(1)}%;background:var(--amber)"></span></div>
        </div>
        <div class="eval-bar-row">
          <div class="eval-bar-lbl"><span>3 · Test (15.000 baris)</span><strong>${fmtMetric4(testF1)}</strong></div>
          <div class="meter"><span style="width:${(testF1 * 100).toFixed(1)}%;background:var(--green)"></span></div>
        </div>
      </div>

      <div class="eval-subblock">
        <div class="eval-sub-title">
          <span>Generalisasi ROC-AUC (Train vs Test)</span>
          <span class="tag gray">Gap ${fmtMetric4(aucGap)}</span>
        </div>
        <div class="eval-bar-row">
          <div class="eval-bar-lbl"><span>Train ROC-AUC</span><strong>${fmtMetric4(trainAuc)}</strong></div>
          <div class="meter"><span style="width:${(trainAuc * 100).toFixed(1)}%;background:var(--accent)"></span></div>
        </div>
        <div class="eval-bar-row">
          <div class="eval-bar-lbl"><span>Test ROC-AUC</span><strong>${fmtMetric4(testAuc)}</strong></div>
          <div class="meter"><span style="width:${(testAuc * 100).toFixed(1)}%;background:var(--green)"></span></div>
        </div>
      </div>

      <div class="eval-subblock">
        <div class="eval-sub-title"><span>Metrik Test Set (Threshold ${fmtMetric4(thr)})</span></div>
        <div class="eval-kpi-strip">
          <div class="eval-kpi-cell"><span>PR-AUC</span><strong>${fmtMetric4(prAuc)}</strong></div>
          <div class="eval-kpi-cell"><span>Precision</span><strong>${fmtMetric4(precision)}</strong></div>
          <div class="eval-kpi-cell"><span>Recall</span><strong>${fmtMetric4(recall)}</strong></div>
          <div class="eval-kpi-cell"><span>Accuracy</span><strong>${fmtMetric4(accuracy)}</strong></div>
        </div>
      </div>

      <div class="eval-subblock">
        <div class="eval-sub-title"><span>Confusion Matrix Test (15.000 baris)</span></div>
        <div class="cm-grid">
          <div class="cm-head"></div>
          <div class="cm-head">Pred NORMAL</div>
          <div class="cm-head">Pred SUSPICIOUS</div>

          <div class="cm-row-lbl">Akt NORMAL</div>
          <div class="cm-cell tn"><strong>${formatNumber(tn)}</strong><small>Benar Normal (${((tn / normalTotal) * 100).toFixed(1)}%)</small></div>
          <div class="cm-cell fp"><strong>${formatNumber(fp)}</strong><small>False Positive (${((fp / normalTotal) * 100).toFixed(1)}%)</small></div>

          <div class="cm-row-lbl">Akt SUSPICIOUS</div>
          <div class="cm-cell fn"><strong>${formatNumber(fn)}</strong><small>Terlewat / FN (${((fn / suspTotal) * 100).toFixed(1)}%)</small></div>
          <div class="cm-cell tp"><strong>${formatNumber(tp)}</strong><small>Tertangkap / TP (${((tp / suspTotal) * 100).toFixed(1)}%)</small></div>
        </div>
      </div>

      ${patternBlock}
    </div>`;
}

function renderV3EvaluationCharts(filterMode = 'both') {
  const grid = $('#v3EvaluationGrid');
  if (!grid) return;

  activeEvalFilter = filterMode;
  grid.classList.toggle('single-col', filterMode !== 'both');

  const cards = [];
  if (filterMode === 'both' || filterMode === 'aml') {
    cards.push(buildEvalCardHtml('aml', cachedAmlMetrics));
  }
  if (filterMode === 'both' || filterMode === 'fraud') {
    cards.push(buildEvalCardHtml('fraud', cachedFraudMetrics));
  }
  grid.innerHTML = cards.join('');
}

function setupEvalSwitcher() {
  const buttons = document.querySelectorAll('.eval-model-switch .eval-pill');
  buttons.forEach(btn => {
    btn.addEventListener('click', () => {
      buttons.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      renderV3EvaluationCharts(btn.getAttribute('data-eval-model') || 'both');
    });
  });
}

// =========================================================================
// 2. TABS MANAGEMENT
// =========================================================================
function setupTabs() {
  const tabButtons = document.querySelectorAll('.operations-nav-tabs .tab-btn');
  tabButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      const targetId = btn.getAttribute('data-tab');
      tabButtons.forEach(b => {
        b.classList.remove('active');
        const tag = b.querySelector('.tag');
        if (tag) tag.className = 'tag gray';
      });
      btn.classList.add('active');
      const activeTag = btn.querySelector('.tag');
      if (activeTag) activeTag.className = 'tag cyan';

      document.querySelectorAll('.tab-pane').forEach(pane => {
        pane.style.display = (pane.id === targetId) ? 'block' : 'none';
      });
    });
  });
}

// =========================================================================
// 3. LOAD EXISTING AML DATASETS INTO DROPDOWN
// =========================================================================
async function loadExistingAmlDatasets() {
  const select = $('#existingAmlSelect');
  if (!select) return;

  try {
    const res = await API.getJson('/api/datasets/recent?category=aml').catch(() => ({ ok: false }));
    select.innerHTML = '<option value="">-- Tidak Memilih (Akan menggunakan Transaksi dari Dropzone) --</option>';

    if (res.ok && Array.isArray(res.datasets) && res.datasets.length > 0) {
      res.datasets.forEach(ds => {
        const opt = document.createElement('option');
        opt.value = ds.upload_id;
        opt.textContent = `${ds.dataset_name} (${ds.upload_id}) · ${formatNumber(ds.total_transactions || ds.total_rows || 0)} tx`;
        select.appendChild(opt);
      });
    }
  } catch (e) {
    console.warn('Gagal memuat daftar dataset AML:', e);
  }
}

// =========================================================================
// 4. UNIFIED DROPZONE & FILE SELECTION
// =========================================================================
function setupUnifiedUpload() {
  const dropzone = $('#unifiedDropzone');
  const fileInput = $('#unifiedFileInput');
  const clearBtn = $('#unifiedClearBtn');
  const submitBtn = $('#unifiedSubmitBtn');
  const existingAmlSelect = $('#existingAmlSelect');

  if (dropzone && fileInput) {
    dropzone.addEventListener('click', () => fileInput.click());
    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.classList.add('dragover');
    });
    dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragover'));
    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
      if (e.dataTransfer.files.length > 0) {
        handleFilesAdded(Array.from(e.dataTransfer.files));
      }
    });

    fileInput.addEventListener('change', () => {
      if (fileInput.files.length > 0) {
        handleFilesAdded(Array.from(fileInput.files));
      }
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener('click', () => {
      stagedFiles = [];
      detectionResult = null;
      if (fileInput) fileInput.value = '';
      if (existingAmlSelect) existingAmlSelect.value = '';
      hideValidationMsg();
      renderStagedFiles();
    });
  }

  if (existingAmlSelect) {
    existingAmlSelect.addEventListener('change', () => {
      triggerDatasetDetection();
    });
  }

  if (submitBtn) {
    submitBtn.addEventListener('click', executeUnifiedUpload);
  }

  $('#refreshHistoryBtn')?.addEventListener('click', loadUnifiedHistory);
  $('#unifiedTxTableSearch')?.addEventListener('input', (e) => {
    renderFilteredResults(e.target.value.trim().toLowerCase());
  });
}

function handleFilesAdded(newFiles) {
  for (const f of newFiles) {
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase();
    if (!['.csv', '.xlsx', '.xls'].includes(ext)) {
      toast(`File '${f.name}' bukan format CSV atau Excel (.csv, .xlsx, .xls) yang valid.`, 'err');
      continue;
    }
    // Prevent duplicate filenames in staging
    if (!stagedFiles.some(item => item.file.name === f.name)) {
      stagedFiles.push({
        file: f,
        detectedType: 'detecting...',
        isValid: false,
        missingColumns: [],
        qualityWarnings: [],
        rowCount: 0
      });
    }
  }

  renderStagedFiles();
  triggerDatasetDetection();
}

window.removeStagedFileUnified = function(fileName) {
  stagedFiles = stagedFiles.filter(item => item.file.name !== fileName);
  renderStagedFiles();
  triggerDatasetDetection();
};

function renderStagedFiles() {
  const tbody = $('#stagedFilesTableBody');
  const countTag = $('#stagedFilesCountTag');
  const clearBtn = $('#unifiedClearBtn');

  if (!tbody) return;

  if (stagedFiles.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="6" class="empty-staged-cell">
          <div class="empty-notice-inner">
            <span>📂</span> Belum ada file dipilih. Tarik atau pilih file dataset ke dropzone sebelah kiri.
          </div>
        </td>
      </tr>`;
    if (countTag) countTag.textContent = '0 file dipilih';
    if (clearBtn) clearBtn.disabled = true;
    resetRelationalChecklist();
    updateActionControl(null);
    return;
  }

  if (countTag) countTag.textContent = `${stagedFiles.length} file dipilih`;
  if (clearBtn) clearBtn.disabled = false;

  tbody.innerHTML = stagedFiles.map(item => {
    const type = item.detectedType || 'unknown';
    const typeLabel = type.toUpperCase();
    const typeBadgeClass = (type === 'customer' || type === 'account' || type === 'device' || type === 'merchant' || type === 'transaction')
      ? type : 'unknown';

    const colBadge = item.isValid && item.qualityWarnings?.length
      ? `<span class="badge-valid-col" style="background:rgba(245,158,11,.12);color:var(--amber)" title="${escapeHtml(item.qualityWarnings.join('; '))}">⚠ Karantina baris</span>`
      : item.isValid
        ? '<span class="badge-valid-col ok">✓ Valid</span>'
      : (item.missingColumns && item.missingColumns.length > 0)
        ? `<span class="badge-valid-col err" title="Kurang: ${item.missingColumns.join(', ')}">✕ Kolom Kurang</span>`
        : '<span class="badge-valid-col" style="background:var(--bg-secondary);color:var(--text-muted)">Memeriksa...</span>';

    return `
      <tr>
        <td>
          <div style="font-weight:500;color:var(--text-primary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:180px" title="${escapeHtml(item.file.name)}">
            📄 ${escapeHtml(item.file.name)}
          </div>
        </td>
        <td class="nowrap" style="color:var(--text-muted);font-size:11px">${formatFileSize(item.file.size)}</td>
        <td>
          <span class="badge-detected ${typeBadgeClass}">${typeLabel}</span>
        </td>
        <td>${colBadge}</td>
        <td class="nowrap" style="font-size:11px">${item.rowCount > 0 ? formatNumber(item.rowCount) : '—'}</td>
        <td style="text-align:center">
          <button type="button" class="btn text small" style="color:var(--red);padding:2px 6px" onclick="removeStagedFileUnified('${escapeHtml(item.file.name)}')" title="Hapus file">✕</button>
        </td>
      </tr>
    `;
  }).join('');
}

// =========================================================================
// 5. AUTOMATIC DATASET DETECTION & RELATIONAL INTEGRITY PREVIEW
// =========================================================================
async function triggerDatasetDetection() {
  if (stagedFiles.length === 0) {
    updateActionControl(null);
    return;
  }

  const formData = new FormData();
  stagedFiles.forEach(item => {
    formData.append('files', item.file);
  });

  const existingAmlSelect = $('#existingAmlSelect');
  const selectedAmlBatchId = existingAmlSelect ? existingAmlSelect.value : '';
  if (selectedAmlBatchId) {
    formData.append('aml_batch_id', selectedAmlBatchId);
  }

  try {
    const res = await API.detectDatasets(formData);
    if (res.ok) {
      detectionResult = res;

      // Update staging metadata based on detected files
      if (Array.isArray(res.detected_files)) {
        res.detected_files.forEach(df => {
          const matched = stagedFiles.find(sf => sf.file.name === df.file_name);
          if (matched) {
            matched.detectedType = df.detected_type;
            matched.isValid = df.is_valid;
            matched.missingColumns = df.missing_columns || [];
            matched.qualityWarnings = df.quality_warnings || [];
            matched.rowCount = df.row_count || 0;
          }
        });
      }

      renderStagedFiles();
      updateRelationalChecklist(res.relational_summary, res.pipeline_mode);
      updateActionControl(res);
    } else {
      showValidationMsg('error', res.error || 'Gagal melakukan deteksi dataset.');
    }
  } catch (err) {
    console.warn('Dataset detection failed:', err);
  }
}

function resetRelationalChecklist() {
  ['relCustAcc', 'relAccTx', 'relTxDev', 'relTxMer'].forEach(id => {
    const el = $(`#${id}`);
    if (el) {
      el.className = 'rel-item';
      const icon = el.querySelector('.rel-icon');
      if (icon) icon.textContent = '⚪';
    }
  });
  const summaryBadge = $('#relationalSummaryBadge');
  if (summaryBadge) {
    summaryBadge.className = 'tag gray';
    summaryBadge.textContent = 'Menunggu Input';
  }
  ['badgeCust', 'badgeAcc', 'badgeDev', 'badgeMer', 'badgeTx'].forEach(id => {
    $(`#${id}`)?.classList.remove('highlight');
  });
}

function updateRelationalChecklist(summary, pipelineMode) {
  if (!summary) return;

  const summaryBadge = $('#relationalSummaryBadge');
  if (summaryBadge) {
    if (summary.overall_valid) {
      summaryBadge.className = 'tag green';
      summaryBadge.textContent = 'Relasi Terverifikasi';
    } else if (pipelineMode === 'AML_ONLY') {
      summaryBadge.className = 'tag cyan';
      summaryBadge.textContent = 'Mode AML (Standar Transaksi)';
    } else {
      summaryBadge.className = 'tag red';
      summaryBadge.textContent = 'Perlu Perbaikan Relasi';
    }
  }

  function applyItem(elemId, checkKey, successMsg, defaultMsg) {
    const el = $(`#${elemId}`);
    if (!el) return;
    const check = summary[checkKey];
    const icon = el.querySelector('.rel-icon');
    const small = el.querySelector('small');

    if (check && check.status === 'OK') {
      el.className = 'rel-item ok';
      if (icon) icon.textContent = '🟢';
      if (small) small.textContent = check.message || successMsg;
    } else if (check && check.status === 'ERROR') {
      el.className = 'rel-item error';
      if (icon) icon.textContent = '🔴';
      if (small) small.textContent = check.message || 'Foreign key tidak cocok!';
    } else if (check && check.status === 'WARNING') {
      el.className = 'rel-item warn';
      if (icon) icon.textContent = '🟡';
      if (small) small.textContent = check.message || 'Mengecek terhadap master database';
    } else {
      el.className = 'rel-item';
      if (icon) icon.textContent = '⚪';
      if (small) small.textContent = defaultMsg;
    }
  }

  applyItem('relCustAcc', 'customer_to_account', 'Customer ➔ Account tervalidasi 100%', 'Validasi keberadaan customer_id');
  applyItem('relAccTx', 'account_to_transaction', 'Account ➔ Transaction tervalidasi 100%', 'Validasi keberadaan account_id');
  applyItem('relTxDev', 'transaction_to_device', 'Transaction ➔ Device tervalidasi 100%', 'Validasi keberadaan device_id');
  applyItem('relTxMer', 'transaction_to_merchant', 'Transaction ➔ Merchant tervalidasi 100%', 'Validasi keberadaan merchant_id');

  // Highlight active badges in top banner
  const dTypes = stagedFiles.map(s => s.detectedType);
  $('#badgeCust')?.classList.toggle('highlight', dTypes.includes('customer'));
  $('#badgeAcc')?.classList.toggle('highlight', dTypes.includes('account'));
  $('#badgeDev')?.classList.toggle('highlight', dTypes.includes('device'));
  $('#badgeMer')?.classList.toggle('highlight', dTypes.includes('merchant'));
  $('#badgeTx')?.classList.toggle('highlight', dTypes.includes('transaction'));
}

// =========================================================================
// 6. DYNAMIC ACTION BUTTON & DECISION TABLE
// =========================================================================
function updateActionControl(detection) {
  const submitBtn = $('#unifiedSubmitBtn');
  const btnIcon = $('#unifiedBtnIcon');
  const btnText = $('#unifiedBtnText');
  const amlWrap = $('#existingAmlContainer');
  const amlSelect = $('#existingAmlSelect');
  const amlHint = $('#existingAmlHint');

  if (!detection || stagedFiles.length === 0) {
    if (submitBtn) submitBtn.disabled = true;
    if (btnIcon) btnIcon.textContent = '⏳';
    if (btnText) btnText.textContent = 'Menunggu File Dataset...';
    if (amlSelect) amlSelect.disabled = false;
    if (amlWrap) amlWrap.classList.remove('disabled');
    hideValidationMsg();
    return;
  }

  const mode = detection.pipeline_mode;
  const canExec = detection.can_execute;
  const hasTx = stagedFiles.some(f => f.detectedType === 'transaction');

  // Manage Existing AML Dropdown: If Transaction file is in Dropzone, disable the dropdown
  if (hasTx) {
    if (amlSelect) {
      amlSelect.disabled = true;
      amlSelect.value = '';
    }
    if (amlWrap) amlWrap.classList.add('disabled');
    if (amlHint) amlHint.textContent = 'Nonaktif: File Transaksi baru aktif dari Dropzone.';
  } else {
    if (amlSelect) amlSelect.disabled = false;
    if (amlWrap) amlWrap.classList.remove('disabled');
    if (amlHint) amlHint.textContent = 'Gunakan jika hanya mengunggah 4 entitas Fraud tanpa file Transaksi baru.';
  }

  if (mode === 'AML_ONLY') {
    if (submitBtn) submitBtn.disabled = !canExec;
    if (btnIcon) btnIcon.textContent = '🚀';
    if (btnText) btnText.textContent = 'Jalankan AML Processing';
    if (canExec) {
      showValidationMsg('info', 'File Transaksi terdeteksi. Sistem siap menjalankan AML Anomaly Detection & Scoring.');
    } else {
      showValidationMsg('warning', detection.validation_reason || 'File Transaksi memerlukan perbaikan kolom.');
    }
  } else if (mode === 'DUAL') {
    if (submitBtn) submitBtn.disabled = !canExec;
    if (btnIcon) btnIcon.textContent = '🚀';
    if (btnText) btnText.textContent = 'Jalankan Fraud + AML Processing (Dual Pipeline)';
    if (canExec) {
      showValidationMsg('info', '5 dataset lengkap (Customer, Account, Device, Merchant, Transaction) terdeteksi dengan relasi valid. Siap mengeksekusi Dual ML Pipeline.');
    } else {
      showValidationMsg('error', detection.validation_reason || 'Integritas relasional belum terpenuhi untuk Dual Pipeline.');
    }
  } else if (mode === 'FRAUD_WITH_EXISTING_AML') {
    if (submitBtn) submitBtn.disabled = !canExec;
    if (btnIcon) btnIcon.textContent = '🚀';
    if (btnText) btnText.textContent = 'Jalankan Fraud Processing';
    if (canExec) {
      showValidationMsg('info', '4 entitas Fraud terhubung dengan dataset transaksi AML yang dipilih. Siap mengeksekusi Pipeline Fraud.');
    } else {
      showValidationMsg('error', detection.validation_reason || 'Integritas relasional dengan dataset AML belum valid.');
    }
  } else {
    // INCOMPLETE OR INVALID COMBINATION
    if (submitBtn) submitBtn.disabled = true;
    if (btnIcon) btnIcon.textContent = '⛔';
    if (btnText) btnText.textContent = 'Kombinasi Dataset Belum Lengkap';
    showValidationMsg('warning', detection.validation_reason || 'Kombinasi file belum memenuhi kriteria eksekusi.');
  }
}

function showValidationMsg(type, text) {
  const box = $('#unifiedValidationMsg');
  if (!box) return;
  box.className = `validation-msg-box ${type}`;
  const icon = type === 'error' ? '❌' : type === 'warning' ? '⚠️' : 'ℹ️';
  box.innerHTML = `<span>${icon}</span> <div>${escapeHtml(text)}</div>`;
  box.style.display = 'flex';
}

function hideValidationMsg() {
  const box = $('#unifiedValidationMsg');
  if (box) {
    box.style.display = 'none';
    box.innerHTML = '';
  }
}

// =========================================================================
// 7. UNIFIED UPLOAD EXECUTION & DUAL PIPELINE RUNNER
// =========================================================================
async function executeUnifiedUpload() {
  if (stagedFiles.length === 0) {
    toast('Pilih minimal satu file dataset untuk diunggah.', 'err');
    return;
  }

  const submitBtn = $('#unifiedSubmitBtn');
  const clearBtn = $('#unifiedClearBtn');
  const btnIcon = $('#unifiedBtnIcon');
  const btnText = $('#unifiedBtnText');
  const progressBox = $('#unifiedProgressBox');
  const progressBar = $('#unifiedProgressBar');
  const progressStepName = $('#unifiedProgressStepName');
  const progressPercent = $('#unifiedProgressPercent');

  submitBtn.disabled = true;
  clearBtn.disabled = true;
  if (progressBox) progressBox.style.display = 'block';

  function updateStage(stageNum, name, percent) {
    if (progressBar) progressBar.style.width = `${percent}%`;
    if (progressPercent) progressPercent.textContent = `${percent}%`;
    if (progressStepName) progressStepName.textContent = name;

    for (let i = 1; i <= 6; i++) {
      const stageEl = $(`#stage${i}`);
      if (!stageEl) continue;
      if (i < stageNum) {
        stageEl.className = 'stage-item completed';
      } else if (i === stageNum) {
        stageEl.className = 'stage-item in-progress';
      } else {
        stageEl.className = 'stage-item';
      }
    }
  }

  updateStage(1, 'Tahap 1: Validasi Integritas Relasional...', 15);

  const formData = new FormData();
  stagedFiles.forEach(item => {
    formData.append('files', item.file);
  });

  const batchName = $('#unifiedBatchName')?.value.trim() || `Unified Batch ${new Date().toLocaleDateString('id-ID')}`;
  const autoProcess = $('#unifiedAutoProcess') ? $('#unifiedAutoProcess').checked : true;
  const amlBatchId = $('#existingAmlSelect')?.value || '';

  formData.append('dataset_name', batchName);
  formData.append('auto_process', autoProcess ? 'true' : 'false');
  if (amlBatchId) {
    formData.append('aml_batch_id', amlBatchId);
  }

  try {
    updateStage(2, 'Tahap 2: Ingesti ke Supabase PostgreSQL...', 35);
    await new Promise(r => setTimeout(r, 400));

    updateStage(3, 'Tahap 3 & 4: Mengeksekusi Dual ML Pipelines...', 60);

    const res = await API.unifiedUpload(formData);

    updateStage(5, 'Tahap 5: Pembuatan Alert FCIP...', 85);
    await new Promise(r => setTimeout(r, 300));

    updateStage(6, 'Tahap 6: Sinkronisasi Dashboard & Selector...', 100);
    for (let i = 1; i <= 6; i++) {
      $(`#stage${i}`)?.setAttribute('class', 'stage-item completed');
    }

    if (res.ok) {
      toast(res.message || 'Dataset berhasil diproses melalui Dual Pipeline!', 'ok');

      // Update Global FCIP_DATASET context if available
      if (window.FCIP_DATASET && res.batch_id) {
        if (res.upload_type === 'DUAL' || res.upload_type === 'FRAUD') {
          FCIP_DATASET.setActiveFraudUploadId(res.batch_id);
        }
        if (res.upload_type === 'DUAL' || res.upload_type === 'AML') {
          FCIP_DATASET.setActiveAmlUploadId(res.batch_id);
        }
      }

      displayUnifiedResults(res);

      // Clear staged files after success
      stagedFiles = [];
      const fileInput = $('#unifiedFileInput');
      if (fileInput) fileInput.value = '';
      renderStagedFiles();
      loadUnifiedHistory();
      loadExistingAmlDatasets();
      if (window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.syncWorkspaceBadges === 'function') {
        window.FCIP_GLOBAL.syncWorkspaceBadges();
      }
    } else {
      throw res;
    }
  } catch (err) {
    console.error('Unified upload failed:', err);
    const msg = err.error || err.message || 'Gagal memproses Unified Upload.';
    const qualitySummary = err.quarantined_rows !== undefined
      ? ` Baris diterima: ${formatNumber(err.accepted_rows || 0)}; dikarantina: ${formatNumber(err.quarantined_rows)}.`
      : '';
    showValidationMsg(
      err.overall_status === 'QUARANTINED' ? 'warning' : 'error',
      `${msg}${qualitySummary}`
    );
    if (err.quarantine_url || err.batch_id) {
      appendQuarantineDownloadButton(err.batch_id);
    }
    toast(msg, 'err');
  } finally {
    submitBtn.disabled = false;
    clearBtn.disabled = false;
    setTimeout(() => {
      if (progressBox) progressBox.style.display = 'none';
      if (progressBar) progressBar.style.width = '0%';
    }, 4000);
  }
}

// =========================================================================
// 8. DISPLAY DUAL PIPELINE EXECUTION RESULTS
// =========================================================================
function displayUnifiedResults(data) {
  const panel = $('#unifiedResultsPanel');
  if (!panel) return;
  panel.style.display = 'block';

  $('#resBatchId') && ($('#resBatchId').textContent = data.batch_id || '—');
  $('#resBatchType') && ($('#resBatchType').textContent = (data.upload_type || 'DUAL').toUpperCase());
  $('#resTotalTx') && ($('#resTotalTx').textContent = formatNumber(data.total_transactions || data.total_rows || 0));
  const overallStatus = (data.overall_status || 'COMPLETED').toUpperCase();
  const overallStatusElement = $('#resOverallStatus');
  if (overallStatusElement) {
    overallStatusElement.textContent = overallStatus;
    overallStatusElement.className = overallStatus === 'COMPLETED'
      ? 'status closed'
      : 'status in-progress';
  }
  const qualityPanel = $('#qualityResultPanel');
  if (qualityPanel) {
    const quarantinedCount = Number(data.quarantined_rows || 0);
    qualityPanel.style.display = data.accepted_rows !== undefined || quarantinedCount > 0 ? 'block' : 'none';
    $('#resAcceptedRows') && ($('#resAcceptedRows').textContent = formatNumber(data.accepted_rows || 0));
    $('#resQuarantinedRows') && ($('#resQuarantinedRows').textContent = formatNumber(quarantinedCount));
    $('#resReceivedRows') && ($('#resReceivedRows').textContent = formatNumber(
      Number(data.accepted_rows || 0) + quarantinedCount
    ));
    const downloadButton = $('#downloadQuarantineBtn');
    if (downloadButton) {
      downloadButton.style.display = quarantinedCount > 0 ? 'inline-flex' : 'none';
      downloadButton.onclick = () => downloadQuarantineForBatch(data.batch_id);
    }
  }

  // Fraud Result Card
  const cardFraud = $('#cardFraudPipeline');
  if (data.fraud_status === 'COMPLETED' || data.fraud_status === 'PROCESSED' || data.upload_type === 'DUAL' || data.upload_type === 'FRAUD') {
    cardFraud && (cardFraud.style.opacity = '1');
    $('#resFraudStatus') && ($('#resFraudStatus').textContent = 'COMPLETED');
    $('#resFraudDetected') && ($('#resFraudDetected').textContent = formatNumber(data.fraud_detected || 0));
    $('#resFraudAlerts') && ($('#resFraudAlerts').textContent = formatNumber(data.fraud_alerts_created || 0));
  } else {
    cardFraud && (cardFraud.style.opacity = '0.5');
    $('#resFraudStatus') && ($('#resFraudStatus').textContent = 'NOT APPLICABLE');
    $('#resFraudDetected') && ($('#resFraudDetected').textContent = '—');
    $('#resFraudAlerts') && ($('#resFraudAlerts').textContent = '—');
  }

  function appendQuarantineDownloadButton(batchId) {
    if (!batchId) return;
    const box = $('#unifiedValidationMsg');
    if (!box || box.querySelector('[data-quarantine-download]')) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn secondary small';
    button.dataset.quarantineDownload = 'true';
    button.textContent = 'Unduh Baris Karantina';
    button.addEventListener('click', () => downloadQuarantineForBatch(batchId));
    box.appendChild(button);
  }

  async function downloadQuarantineForBatch(batchId) {
    try {
      await API.downloadQuarantine(batchId);
      toast('File karantina berhasil diunduh.', 'ok');
    } catch (error) {
      toast(error.error || 'Gagal mengunduh file karantina.', 'err');
    }
  }

  // AML Result Card
  const cardAml = $('#cardAmlPipeline');
  if (data.aml_status === 'COMPLETED' || data.aml_status === 'PROCESSED' || data.upload_type === 'DUAL' || data.upload_type === 'AML') {
    cardAml && (cardAml.style.opacity = '1');
    $('#resAmlStatus') && ($('#resAmlStatus').textContent = 'COMPLETED');
    $('#resAmlSuspicious') && ($('#resAmlSuspicious').textContent = formatNumber(data.aml_suspicious || data.predicted_suspicious || 0));
    $('#resAmlAlerts') && ($('#resAmlAlerts').textContent = formatNumber(data.aml_alerts_created || 0));
  } else {
    cardAml && (cardAml.style.opacity = '0.5');
    $('#resAmlStatus') && ($('#resAmlStatus').textContent = 'NOT APPLICABLE');
    $('#resAmlSuspicious') && ($('#resAmlSuspicious').textContent = '—');
    $('#resAmlAlerts') && ($('#resAmlAlerts').textContent = '—');
  }

  lastProcessedTransactions = data.sample_transactions || [];
  renderFilteredResults('');

  panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderFilteredResults(query) {
  const tbody = $('#unifiedResultTableBody');
  if (!tbody) return;

  let filtered = lastProcessedTransactions;
  if (query) {
    filtered = filtered.filter(t =>
      String(t.transaction_id || '').toLowerCase().includes(query) ||
      String(t.account_id || '').toLowerCase().includes(query)
    );
  }

  if (filtered.length === 0) {
    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;padding:16px;color:var(--muted)">Tidak ada data transaksi sample.</td></tr>';
    return;
  }

  tbody.innerHTML = filtered.map(tx => {
    const fraudScore = tx.fraud_score !== undefined ? (Number(tx.fraud_score) * 100).toFixed(1) + '%' : '—';
    const amlScore = tx.aml_score !== undefined ? (Number(tx.aml_score) * 100).toFixed(1) + '%' : '—';
    const riskLvl = (tx.risk_level || (tx.fraud_score >= 0.7 || tx.aml_score >= 0.7 ? 'CRITICAL' : 'LOW')).toUpperCase();
    const lvlCls = riskLvl === 'CRITICAL' ? 'critical' : riskLvl === 'HIGH' ? 'high' : riskLvl === 'MEDIUM' ? 'medium' : 'low';
    const reasons = Array.isArray(tx.rules_triggered) ? tx.rules_triggered.join(', ') : (tx.rules_triggered || 'Standard ML Scoring');

    return `
      <tr>
        <td><strong style="color:var(--accent)">${escapeHtml(tx.transaction_id || '—')}</strong></td>
        <td>${escapeHtml(tx.account_id || '—')}</td>
        <td class="nowrap">${formatRupiah(tx.amount_idr || 0)}</td>
        <td><span class="tag gray">${escapeHtml(tx.channel || 'MOBILE')}</span></td>
        <td><strong>${fraudScore}</strong></td>
        <td><strong>${amlScore}</strong></td>
        <td><span class="priority ${lvlCls}">${riskLvl}</span></td>
        <td style="max-width:240px;font-size:10px;color:var(--text-muted)" title="${escapeHtml(reasons)}">${escapeHtml(reasons)}</td>
        <td><span class="status open">OPEN</span></td>
      </tr>
    `;
  }).join('');
}

// =========================================================================
// 9. UNIFIED UPLOAD HISTORY (10 COLUMNS)
// =========================================================================
async function loadUnifiedHistory() {
  const tbody = $('#unifiedHistoryTableBody');
  if (!tbody) return;

  try {
    const res = await API.getDatasetHistory();
    if (res.ok && Array.isArray(res.batches)) {
      if (res.batches.length === 0) {
        tbody.innerHTML = '<tr><td colspan="10" style="text-align:center;padding:16px;color:var(--muted)">Belum ada riwayat batch upload terpadu.</td></tr>';
        return;
      }

      tbody.innerHTML = res.batches.map(b => {
        const fStatus = (b.fraud_status || 'N/A').toUpperCase();
        const aStatus = (b.aml_status || 'N/A').toUpperCase();
        const ovrStatus = (b.overall_status || 'COMPLETED').toUpperCase();

        const fStatusBadge = fStatus === 'COMPLETED' ? '<span class="status closed">COMPLETED</span>' : fStatus === 'FAILED' ? '<span class="priority critical">FAILED</span>' : '<span class="tag gray">N/A</span>';
        const aStatusBadge = aStatus === 'COMPLETED' ? '<span class="status closed">COMPLETED</span>' : aStatus === 'FAILED' ? '<span class="priority critical">FAILED</span>' : '<span class="tag gray">N/A</span>';
        const ovrStatusBadge = ovrStatus === 'COMPLETED' ? '<span class="status closed">COMPLETED</span>' : ovrStatus === 'PARTIAL' ? '<span class="status in-progress">PARTIAL</span>' : '<span class="priority critical">FAILED</span>';

        const typeBadge = b.raw_upload_type === 'DUAL'
          ? '<span class="tag cyan">DUAL (FRAUD + AML)</span>'
          : b.raw_upload_type === 'FRAUD'
            ? '<span class="tag red">FRAUD</span>'
            : '<span class="tag green">AML</span>';

        return `
          <tr>
            <td><strong style="color:var(--accent)">${escapeHtml(b.batch_id)}</strong></td>
            <td>${escapeHtml(b.dataset_name || b.batch_id)}</td>
            <td>${typeBadge}</td>
            <td class="nowrap" style="color:var(--text-muted);font-size:11px">${escapeHtml(b.upload_date || b.created_at || '—')}</td>
            <td style="text-align:center">${formatNumber(b.total_files || 1)}</td>
            <td><strong>${formatNumber(b.total_transactions || b.total_rows || 0)}</strong></td>
            <td>${fStatusBadge}</td>
            <td>${aStatusBadge}</td>
            <td>${ovrStatusBadge}</td>
            <td style="font-size:11px;color:var(--text-secondary)">${escapeHtml(b.user_id || 'Admin')}</td>
          </tr>
        `;
      }).join('');
    }
  } catch (err) {
    console.warn('Failed to load unified history:', err);
    tbody.innerHTML = '<tr><td colspan="10" style="text-align:center;padding:16px;color:var(--red)">Gagal memuat riwayat upload terpadu.</td></tr>';
  }
}

// =========================================================================
// 10. INIT ON DOM READY
// =========================================================================
document.addEventListener('DOMContentLoaded', () => {
  refreshHealth();
  setupTabs();
  setupEvalSwitcher();
  loadExistingAmlDatasets();
  setupUnifiedUpload();
  loadUnifiedHistory();
  $('#refreshHealthTop')?.addEventListener('click', refreshHealth);
});

window.onAuthSuccess = function() {
  refreshHealth();
  loadExistingAmlDatasets();
  loadUnifiedHistory();
};
window.addEventListener('fcip:auth-success', () => {
  refreshHealth();
  loadExistingAmlDatasets();
  loadUnifiedHistory();
});
