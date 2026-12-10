/**
 * FCIP Case Management Workspace
 * Integrated directly with MariaDB `investigations` table and audit logging.
 */
'use strict';

let dbCases = [];
let dbInvestigators = [];
let casePage = 0;
const casePageSize = 10;
let activeModalCaseState = null;

function populateInvestigatorDropdowns(currentAssignee = '') {
  const modalSelect = $('#editCaseAssignee');
  if (modalSelect) {
    const prevVal = modalSelect.value;
    modalSelect.innerHTML = '';

    const seenNames = new Set();
    dbInvestigators.forEach(inv => {
      const name = String(inv?.name || '').trim();
      if (!name || seenNames.has(name.toLowerCase())) return;
      seenNames.add(name.toLowerCase());
      const opt = document.createElement('option');
      opt.value = name;
      const roleLabel = inv?.role ? ` (${inv.role})` : '';
      opt.textContent = `${name}${roleLabel}`;
      modalSelect.appendChild(opt);
    });

    const unassignedOpt = document.createElement('option');
    unassignedOpt.value = 'Unassigned';
    unassignedOpt.textContent = 'Unassigned (Belum Ditugaskan)';
    modalSelect.appendChild(unassignedOpt);

    const targetVal = (currentAssignee || prevVal || 'Unassigned').trim();
    if (targetVal) {
      ensureSelectValue(modalSelect, targetVal);
    }
  }

  const filterSelect = $('#caseAssigneeFilter');
  if (filterSelect) {
    const prevFilter = filterSelect.value;
    filterSelect.innerHTML = '';

    const anyOpt = document.createElement('option');
    anyOpt.value = '';
    anyOpt.textContent = 'Assignee: Anyone';
    filterSelect.appendChild(anyOpt);

    const seenFilterNames = new Set();
    dbInvestigators.forEach(inv => {
      const name = String(inv?.name || '').trim();
      if (!name || seenFilterNames.has(name.toLowerCase())) return;
      seenFilterNames.add(name.toLowerCase());
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      filterSelect.appendChild(opt);
    });

    dbCases.forEach(c => {
      const name = String(c?.assignee || '').trim();
      if (!name || name.toLowerCase() === 'unassigned' || seenFilterNames.has(name.toLowerCase())) return;
      seenFilterNames.add(name.toLowerCase());
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      filterSelect.appendChild(opt);
    });

    const unassignedFilterOpt = document.createElement('option');
    unassignedFilterOpt.value = 'Unassigned';
    unassignedFilterOpt.textContent = 'Unassigned';
    filterSelect.appendChild(unassignedFilterOpt);

    if (prevFilter) {
      ensureSelectValue(filterSelect, prevFilter);
    }
  }
}

async function loadInvestigatorsFromApi() {
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/cases/investigators', { headers });
    if (!res.ok) return;
    const data = await res.json();
    if (data && data.ok && Array.isArray(data.investigators)) {
      dbInvestigators = data.investigators;
      populateInvestigatorDropdowns(activeModalCaseState?.existingAssignee || '');
    }
  } catch (err) {
    console.warn('Failed to load investigators from API:', err);
  }
}

function getSessionUserInfo() {
  try {
    if (typeof FCIP_GLOBAL !== 'undefined') {
      const stored = FCIP_GLOBAL.getStoredAuth();
      if (stored && stored.user) return stored.user;
    }
    const raw = localStorage.getItem('fcip_user') || sessionStorage.getItem('fcip_user');
    if (raw) return JSON.parse(raw);
  } catch (e) {}
  return null;
}

function getSessionActorName() {
  const user = getSessionUserInfo();
  if (!user) return '';
  return String(user.name || user.full_name || user.email || '').trim();
}

function ensureSelectValue(selectEl, val, fallbackVal = '') {
  if (!selectEl) return;
  const target = (val || fallbackVal || '').trim();
  if (!target) return;
  const exists = Array.from(selectEl.options).some(opt => opt.value === target);
  if (!exists) {
    const opt = document.createElement('option');
    opt.value = target;
    opt.textContent = target;
    selectEl.appendChild(opt);
  }
  selectEl.value = target;
}

function showCaseConflictAlert(message, type = 'error', allowTakeover = false, onTakeoverClick = null) {
  const box = $('#caseEditConflictAlert');
  if (!box) return;
  if (!message) {
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  box.style.display = 'block';
  box.style.background = type === 'warning' ? 'rgba(245, 158, 11, 0.12)' : 'rgba(239, 68, 68, 0.12)';
  box.style.border = type === 'warning' ? '1px solid rgba(245, 158, 11, 0.45)' : '1px solid rgba(239, 68, 68, 0.45)';
  box.style.color = type === 'warning' ? 'var(--amber)' : 'var(--red)';
  box.innerHTML = `<div>${escapeHtml(message)}</div>` + (
    allowTakeover
      ? `<div style="margin-top:8px"><button type="button" class="btn secondary small" id="caseTakeoverUnlockBtn">Ambil Alih Penugasan</button></div>`
      : ''
  );
  if (allowTakeover) {
    $('#caseTakeoverUnlockBtn')?.addEventListener('click', () => {
      if (typeof onTakeoverClick === 'function') {
        onTakeoverClick();
      } else if (activeModalCaseState) {
        activeModalCaseState.forceTakeover = true;
        handleCaseFormSubmit({ preventDefault: () => {} });
      }
    });
  }
}

function applyCaseModalPermissions(preserveSelectedAssignee = false) {
  if (!activeModalCaseState) return;
  const user = getSessionUserInfo();
  const userRole = String(user?.role || '').trim().toLowerCase();
  const sessionActor = getSessionActorName();
  const existingAssignee = String(activeModalCaseState.existingAssignee || 'Unassigned').trim();
  const caseStatus = String(activeModalCaseState.caseStatus || 'OPEN').trim().toUpperCase();

  const isAuditor = userRole === 'auditor';
  const isPrivileged = userRole === 'admin' || userRole === 'supervisor';
  const isClosed = caseStatus === 'CLOSED';
  const isEscalated = caseStatus === 'ESCALATED';
  const isAssigned = Boolean(existingAssignee && !['unassigned', 'none', 'null', ''].includes(existingAssignee.toLowerCase()));
  const isOwnedByOther = Boolean(isAssigned && (!sessionActor || existingAssignee.toLowerCase() !== sessionActor.toLowerCase()));
  const isEscalatedLocked = isEscalated && !isPrivileged;
  const isReadOnly = isAuditor || isEscalatedLocked || (!isEscalated && isOwnedByOther && !isClosed && !activeModalCaseState.forceTakeover);
  const canReassignDropdown = isPrivileged && !isReadOnly && (isEscalated || Boolean(activeModalCaseState.forceTakeover));

  ['#editCaseStatus', '#editCasePriority', '#editCaseDisposition', '#editCaseNotes'].forEach(sel => {
    const el = $(sel);
    if (el) el.disabled = isReadOnly;
  });

  const assigneeEl = $('#editCaseAssignee');
  if (assigneeEl) {
    const currentSelected = assigneeEl.value;
    populateInvestigatorDropdowns(existingAssignee || 'Unassigned');

    if (canReassignDropdown) {
      assigneeEl.disabled = false;
      assigneeEl.style.opacity = '1';
      assigneeEl.style.cursor = 'pointer';
      const targetAssignee = preserveSelectedAssignee && currentSelected
        ? currentSelected
        : (existingAssignee || 'Unassigned');
      ensureSelectValue(assigneeEl, targetAssignee);
    } else {
      assigneeEl.disabled = true;
      assigneeEl.style.opacity = '0.85';
      assigneeEl.style.cursor = 'not-allowed';
      const lockedAssignee = isReadOnly
        ? (existingAssignee || 'Unassigned')
        : (sessionActor || existingAssignee || 'Unassigned');
      ensureSelectValue(assigneeEl, lockedAssignee);
    }
  }

  const saveBtn = $('#saveCaseModalBtn');
  if (saveBtn) saveBtn.style.display = isReadOnly ? 'none' : '';

  const releaseBtn = $('#releaseCaseBtn');
  if (releaseBtn) {
    const canRelease = !isAuditor && !isClosed && isAssigned && !isEscalatedLocked && (!isOwnedByOther || isPrivileged);
    releaseBtn.style.display = canRelease ? '' : 'none';
  }

  const releaseBox = $('#caseReleaseBox');
  if (releaseBox && (!releaseBtn || releaseBtn.style.display === 'none')) {
    releaseBox.style.display = 'none';
  }

  const assigneeHint = $('#editCaseAssigneeHint');
  if (assigneeHint) {
    if (isAuditor) {
      assigneeHint.textContent = 'Mode Read-Only: Auditor hanya dapat melihat detail kasus.';
    } else if (isEscalatedLocked) {
      assigneeHint.textContent = 'Kasus berstatus ESCALATED: Hanya Admin atau Supervisor yang dapat mengambil alih atau menugaskan ulang kasus ini.';
    } else if (canReassignDropdown) {
      assigneeHint.textContent = 'Admin / Supervisor dapat memilih Investigator yang tersedia dari database atau pilih Unassigned pada dropdown.';
    } else if (isReadOnly && isOwnedByOther) {
      assigneeHint.textContent = `Terkunci ke penyidik aktif (${existingAssignee}) — Mode Read-Only.`;
    } else if (sessionActor) {
      const prevOwner = (isOwnedByOther && isClosed) ? ` (Penyidik sebelumnya: ${existingAssignee})` : '';
      assigneeHint.textContent = `Otomatis ditugaskan ke sesi aktif (${sessionActor})${prevOwner}. Jika tidak mampu menangani, ubah status ke ESCALATED agar dapat diambil alih Supervisor/Admin.`;
    } else {
      assigneeHint.textContent = 'Penyelidik otomatis ditugaskan ke sesi login aktif saat menyimpan perubahan.';
    }
  }

  if (isAuditor) {
    showCaseConflictAlert('Mode Read-Only: Akun Auditor tidak diperbolehkan mengubah atau melepas kasus.', 'warning');
  } else if (isEscalatedLocked) {
    showCaseConflictAlert('Mode Read-Only: Kasus ini berstatus ESCALATED. Khusus Admin dan Supervisor yang dapat mengambil alih atau menugaskan ulang penyelidik.', 'warning');
  } else if (isReadOnly && isOwnedByOther) {
    const msg = isPrivileged
      ? `Mode Read-Only: Kasus ini sedang ditugaskan ke '${existingAssignee}'. Form dikunci untuk mencegah tabrakan. Klik 'Ambil Alih Penugasan' untuk mengedit atau menugaskan ulang, atau 'Lepas Kasus ke Antrean' di bawah.`
      : `Mode Read-Only: Kasus ini sedang ditangani oleh '${existingAssignee}'. Anda hanya dapat melihat detail tanpa mengubah agar tidak bertabrakan.`;
    showCaseConflictAlert(msg, 'warning', isPrivileged, () => {
      if (activeModalCaseState) {
        activeModalCaseState.forceTakeover = true;
        applyCaseModalPermissions(true);
        showCaseConflictAlert(`Mode edit aktif. Pilih penyelidik dari database atau Unassigned, lalu klik Simpan Perubahan ke MariaDB.`, 'warning');
      }
    });
  } else if (!activeModalCaseState.forceTakeover) {
    showCaseConflictAlert('');
  }
}

function formatRupiah(val) {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0
  }).format(Number(val) || 0);
}

async function loadCasesFromApi() {
  const tbody = $('#caseTableBody');
  if (tbody && !dbCases.length) {
    tbody.innerHTML = '<tr><td colspan="11" style="text-align:center;padding:24px;color:var(--cyan)">⏳ Memuat kasus investigasi dari MariaDB...</td></tr>';
  }

  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/cases', { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    if (data && data.ok) {
      dbCases = data.cases || [];
      const stats = data.stats || {};

      // Update KPI Cards
      const elActive = $('#caseStatActive');
      const activeCount = stats.active_cases ?? dbCases.filter(c => !['CLOSED', 'REJECTED'].includes((c.status || '').toUpperCase())).length;
      if (elActive) elActive.textContent = activeCount;
      const navCaseCount = $('#navCaseCount');
      if (navCaseCount) navCaseCount.textContent = new Intl.NumberFormat('id-ID').format(Number(activeCount) || 0);

      const elHigh = $('#caseStatHighRisk');
      if (elHigh) elHigh.textContent = stats.high_critical_risk ?? dbCases.filter(c => ['CRITICAL', 'HIGH'].includes((c.risk || '').toUpperCase())).length;

      const elSla = $('#caseStatSlaRisk');
      if (elSla) elSla.textContent = stats.sla_at_risk ?? dbCases.filter(c => String(c.sla || '').toLowerCase().includes('overdue')).length;

      const elExp = $('#caseStatExposure');
      if (elExp) elExp.textContent = formatRupiah(stats.total_exposure || dbCases.reduce((acc, c) => acc + (Number(c.exposure) || 0), 0));
    }
  } catch (err) {
    console.warn('Failed to load cases from API:', err);
  }

  renderCases();
  populateInvestigatorDropdowns();
}

function getFilteredCases() {
  const q = ($('#caseSearch')?.value || '').trim().toLowerCase();
  const riskFilter = ($('#caseRiskFilter')?.value || '').trim().toUpperCase();
  const statusFilter = ($('#caseStatusFilter')?.value || '').trim().toUpperCase();
  const assigneeFilter = ($('#caseAssigneeFilter')?.value || '').trim().toLowerCase();
  const detFilter = ($('#caseDetectionFilter')?.value || '').trim().toUpperCase();

  return dbCases.filter(c => {
    const detVal = (c.detection_type || (String(c.case_type || '').toUpperCase().includes('FRAUD') ? 'FRAUD' : 'AML')).toUpperCase();
    const hay = `${c.case_id || ''} ${c.subject || ''} ${c.account_id || ''} ${c.alert_id || ''} ${c.case_type || ''} ${detVal} ${c.notes || ''}`.toLowerCase();
    const matchQ = !q || hay.includes(q);
    const matchRisk = !riskFilter || (c.risk || '').toUpperCase() === riskFilter;
    const matchStatus = !statusFilter || (c.status || '').toUpperCase() === statusFilter;
    const matchAssignee = !assigneeFilter || (c.assignee || '').toLowerCase().includes(assigneeFilter);
    const matchDet = !detFilter || detVal === detFilter;
    return matchQ && matchRisk && matchStatus && matchAssignee && matchDet;
  });
}

function detectionBadgeHtml(detType) {
  const dt = String(detType || 'AML').toUpperCase();
  if (dt.includes('FRAUD') && dt.includes('AML')) {
    return '<span class="tag amber" style="font-size:10px;font-weight:700">FRAUD &amp; AML</span>';
  }
  if (dt.includes('FRAUD')) {
    return '<span class="tag red" style="font-size:10px;font-weight:700">FRAUD</span>';
  }
  return '<span class="tag cyan" style="font-size:10px;font-weight:700">AML</span>';
}

function renderCases() {
  const tbody = $('#caseTableBody');
  if (!tbody) return;

  const filtered = getFilteredCases();
  const total = filtered.length;
  const start = casePage * casePageSize;
  const pageItems = filtered.slice(start, start + casePageSize);

  if (pageItems.length === 0) {
    tbody.innerHTML = '<tr><td colspan="11" style="text-align:center;padding:24px;color:var(--text-muted)">Tidak ada kasus investigasi yang sesuai dengan kriteria filter. Klik <strong>+ Create Case</strong> dari halaman investigasi akun di Alert Queue untuk membuat kasus baru.</td></tr>';
  } else {
    tbody.innerHTML = pageItems.map(c => {
      const risk = (c.priority || c.risk || 'MEDIUM').toUpperCase();
      const status = (c.status || 'OPEN').toUpperCase();
      const score = Number(c.risk_score || (risk === 'CRITICAL' ? 92 : risk === 'HIGH' ? 78 : risk === 'MEDIUM' ? 55 : 30));
      const scoreColor = score >= 80 ? 'var(--red)' : score >= 60 ? 'var(--amber)' : 'var(--green)';
      const detType = (c.detection_type || (String(c.case_type || '').toUpperCase().includes('FRAUD') ? 'FRAUD' : 'AML')).toUpperCase();

      return `
        <tr>
          <td><a href="#" onclick="event.preventDefault();openCaseModal('${escapeHtml(c.case_id)}')" style="color:var(--accent);font-family:monospace;font-weight:700;text-decoration:none;border-bottom:1px dashed var(--accent)">${escapeHtml(c.case_id)}</a></td>
          <td><span style="font-family:monospace;color:var(--muted);font-size:10px">${escapeHtml(c.alert_id || 'ALR-LINKED')}</span></td>
          <td>
            <strong>${escapeHtml(c.subject || 'Entitas')}</strong><br>
            <a href="/alerts?account=${encodeURIComponent(c.account_id || '')}" style="color:var(--cyan);font-family:monospace;font-size:11px;text-decoration:none">${escapeHtml(c.account_id || '—')} ↗</a>
          </td>
          <td>
            ${detectionBadgeHtml(detType)}<br>
            <small class="muted" style="font-size:10px">${escapeHtml(c.case_type || 'Suspicious Activity')}</small>
          </td>
          <td><strong style="color:${scoreColor}">${score.toFixed(1)}%</strong></td>
          <td><span class="tag ${priorityClass(risk)}">${escapeHtml(risk)}</span></td>
          <td><span class="status ${statusClass(status)}">${escapeHtml(status)}</span></td>
          <td>${escapeHtml(c.assignee || 'Unassigned')}</td>
          <td>
            <small>${escapeHtml(c.updated_at || c.created_at || 'Hari ini')}</small><br>
            <span style="font-size:9px;color:${String(c.sla).includes('overdue') ? 'var(--red)' : 'var(--amber)'}">${escapeHtml(c.sla || '24h left')}</span>
          </td>
          <td><span class="tag gray" style="font-size:9px">${escapeHtml(c.disposition || 'Pending Investigation')}</span></td>
          <td>
            <button class="btn ghost small" onclick="openCaseModal('${escapeHtml(c.case_id)}')">Detail &amp; Update</button>
          </td>
        </tr>
      `;
    }).join('');
  }

  const countText = $('#caseCountText');
  if (countText) {
    countText.textContent = `Menampilkan ${pageItems.length} kasus · ${total} total kasus`;
  }
}

window.openCaseModal = async function(caseId) {
  const c = dbCases.find(x => x.case_id === caseId);
  if (!c) return;

  if (!dbInvestigators.length) {
    await loadInvestigatorsFromApi();
  }

  const backdrop = $('#caseEditBackdrop');
  if (!backdrop) return;

  const detType = (c.detection_type || (String(c.case_type || '').toUpperCase().includes('FRAUD') ? 'FRAUD' : 'AML')).toUpperCase();
  const detTag = $('#editCaseDetTypeBadge');
  if (detTag) {
    detTag.textContent = detType;
    detTag.className = `tag ${detType.includes('FRAUD') && detType.includes('AML') ? 'amber' : detType.includes('FRAUD') ? 'red' : 'cyan'}`;
  }

  const existingAssignee = (c.assignee || 'Unassigned').trim();
  const caseStatus = (c.status || 'OPEN').toUpperCase();

  activeModalCaseState = {
    caseId: c.case_id,
    expectedUpdatedAt: c.updated_at || '',
    existingAssignee,
    caseStatus,
    forceTakeover: false
  };
  showCaseConflictAlert('');
  const releaseBox = $('#caseReleaseBox');
  if (releaseBox) releaseBox.style.display = 'none';
  const releaseInp = $('#caseReleaseReasonInput');
  if (releaseInp) releaseInp.value = '';

  $('#editCaseId') && ($('#editCaseId').value = c.case_id);
  $('#editCaseTitle') && ($('#editCaseTitle').textContent = `Kasus: ${c.case_id} · ${c.subject || 'Entitas'}`);
  $('#editCaseSubtitle') && ($('#editCaseSubtitle').textContent = `Target: ${c.account_id || 'Akun'} | Eksposur: ${formatRupiah(c.exposure)} | Modus: ${c.case_type || detType}`);
  $('#editCaseStatus') && ($('#editCaseStatus').value = caseStatus);
  $('#editCasePriority') && ($('#editCasePriority').value = (c.priority || c.risk || 'HIGH').toUpperCase());

  ensureSelectValue($('#editCaseDisposition'), c.disposition, 'Pending Investigation');
  $('#editCaseNotes') && ($('#editCaseNotes').value = c.notes || '');
  applyCaseModalPermissions();

  $('#metaCaseAccount') && ($('#metaCaseAccount').textContent = c.account_id || '—');
  $('#metaCaseDetection') && ($('#metaCaseDetection').textContent = detType);
  $('#metaCaseScore') && ($('#metaCaseScore').textContent = `${Number(c.risk_score || 0).toFixed(1)}%`);
  $('#metaCaseExposure') && ($('#metaCaseExposure').textContent = formatRupiah(c.exposure || 0));

  const invLink = $('#editCaseInvestigateLink');
  if (invLink) {
    invLink.href = `/alerts?account=${encodeURIComponent(c.account_id || '')}`;
    invLink.style.display = c.account_id ? 'inline-flex' : 'none';
  }

  const alertsWrap = $('#caseLinkedAlertsWrap');
  const txWrap = $('#caseRelatedTxWrap');
  if (alertsWrap) alertsWrap.innerHTML = '<div class="muted">Memuat linked alerts...</div>';
  if (txWrap) txWrap.innerHTML = '<div class="muted">Memuat related transactions...</div>';

  backdrop.style.display = 'flex';

  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}`, { headers });
    if (res.ok) {
      const detail = await res.json();
      if (detail.case && activeModalCaseState && activeModalCaseState.caseId === caseId) {
        activeModalCaseState.expectedUpdatedAt = detail.case.updated_at || activeModalCaseState.expectedUpdatedAt;
        activeModalCaseState.existingAssignee = detail.case.assignee || activeModalCaseState.existingAssignee;
        activeModalCaseState.caseStatus = (detail.case.status || activeModalCaseState.caseStatus || 'OPEN').toUpperCase();
        applyCaseModalPermissions();
      }
      const linkedAlerts = detail.linked_alerts || [];
      const relTx = detail.related_transactions || [];
      $('#caseLinkedAlertsCount') && ($('#caseLinkedAlertsCount').textContent = linkedAlerts.length);
      $('#caseRelatedTxCount') && ($('#caseRelatedTxCount').textContent = relTx.length);

      if (alertsWrap) {
        alertsWrap.innerHTML = linkedAlerts.length
          ? linkedAlerts.map(a => `
              <div style="display:flex;justify-content:space-between;padding:4px 6px;background:var(--bg-dark);border-radius:2px">
                <span><strong class="mono">${escapeHtml(a.alert_id)}</strong> · ${escapeHtml(a.alert_type || a.detection_type)}</span>
                <span style="color:var(--red);font-weight:700">${escapeHtml(a.priority || '')} (${((Number(a.risk_score)||0)<=1?(Number(a.risk_score)||0)*100:(Number(a.risk_score)||0)).toFixed(0)}%)</span>
              </div>
            `).join('')
          : '<div class="muted">Tidak ada alert terkait tercatat.</div>';
      }
      if (txWrap) {
        txWrap.innerHTML = relTx.length
          ? relTx.map(t => `
              <div style="display:flex;justify-content:space-between;padding:4px 6px;background:var(--bg-dark);border-radius:2px">
                <span class="mono">${escapeHtml(t.transaction_id)}</span>
                <span>${formatRupiah(t.amount_idr || 0)} (${escapeHtml(t.direction || 'OUT')})</span>
              </div>
            `).join('')
          : '<div class="muted">Tidak ada transaksi terkait tercatat.</div>';
      }
    }
  } catch (err) {
    if (alertsWrap) alertsWrap.innerHTML = '<div class="muted">Gagal memuat alert terkait.</div>';
    if (txWrap) txWrap.innerHTML = '<div class="muted">Gagal memuat transaksi terkait.</div>';
  }
};

function closeCaseModal() {
  const backdrop = $('#caseEditBackdrop');
  if (backdrop) backdrop.style.display = 'none';
  const releaseBox = $('#caseReleaseBox');
  if (releaseBox) releaseBox.style.display = 'none';
  activeModalCaseState = null;
  showCaseConflictAlert('');
}

async function handleReleaseCase() {
  const caseId = $('#editCaseId')?.value;
  if (!caseId) return;

  const reason = ($('#caseReleaseReasonInput')?.value || '').trim();
  if (reason.length < 5) {
    const msg = 'Harap isi alasan pelepasan kasus minimal 5 karakter sebelum mengembalikan ke antrean.';
    showCaseConflictAlert(msg);
    $('#caseReleaseReasonInput')?.focus();
    return toast(msg, 'err');
  }

  const confirmBtn = $('#confirmReleaseCaseBtn');
  if (confirmBtn) confirmBtn.disabled = true;
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/release`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        reason,
        expected_updated_at: activeModalCaseState?.expectedUpdatedAt || ''
      })
    });
    const data = await res.json();
    if (res.status === 409 && data && data.conflict) {
      showCaseConflictAlert(data.error || 'Terjadi konflik pembaruan saat melepas kasus.');
      toast(data.error || 'Konflik saat melepas kasus.', 'err');
      await loadCasesFromApi();
      await window.openCaseModal(caseId);
      return;
    }
    if (res.ok && data && data.ok) {
      const synced = Number(data.linked_alerts_released || 0);
      const syncMsg = synced > 0 ? ` (${synced} alert terkait ikut dikembalikan ke Unassigned)` : '';
      toast(`Kasus ${caseId} berhasil dilepas ke antrean (Unassigned)${syncMsg}.`, 'ok');
      closeCaseModal();
      await loadCasesFromApi();
      window.FCIP_GLOBAL?.syncWorkspaceBadges?.();
    } else {
      showCaseConflictAlert(data.error || 'Gagal melepas kasus.');
      toast(data.error || 'Gagal melepas kasus.', 'err');
    }
  } catch (err) {
    toast(`Gagal tersambung ke server: ${err.message}`, 'err');
  } finally {
    if (confirmBtn) confirmBtn.disabled = false;
  }
}

async function handleCaseFormSubmit(e) {
  e.preventDefault();
  const caseId = $('#editCaseId')?.value;
  if (!caseId) return;

  const user = getSessionUserInfo();
  const userRole = String(user?.role || '').trim().toLowerCase();
  if (userRole === 'auditor') {
    return toast('Akses dibatasi: Auditor berstatus Read-Only.', 'err');
  }
  const isPrivileged = userRole === 'admin' || userRole === 'supervisor';
  if (activeModalCaseState?.caseStatus === 'ESCALATED' && !isPrivileged) {
    const msg = 'Khusus Admin dan Supervisor yang dapat mengubah kasus berstatus ESCALATED.';
    showCaseConflictAlert(msg);
    return toast(msg, 'err');
  }

  const sessionActor = getSessionActorName();
  if (!sessionActor) {
    showCaseConflictAlert('Sesi login tidak terdeteksi. Silakan masuk ulang agar perubahan dapat di-assign dengan benar.');
    return toast('Sesi login tidak ditemukan.', 'err');
  }

  const statusVal = ($('#editCaseStatus')?.value || '').toUpperCase();
  const dispVal = ($('#editCaseDisposition')?.value || '').trim();
  if (statusVal === 'CLOSED' && (!dispVal || dispVal === 'Pending Investigation' || dispVal === 'Under Review')) {
    const msg = 'Konflik status & disposisi: Untuk menutup kasus (CLOSED), pilih disposisi akhir (SAR/STR Filed, Confirmed Crime, False Positive, atau No Action).';
    showCaseConflictAlert(msg);
    return toast(msg, 'err');
  }
  if (statusVal === 'OPEN' && ['SAR/STR Filed', 'Confirmed Crime', 'False Positive', 'No Action'].includes(dispVal)) {
    const msg = 'Konflik status & disposisi: Disposisi akhir sudah dipilih; ubah status ke IN PROGRESS, ESCALATED, atau CLOSED agar tidak bertabrakan.';
    showCaseConflictAlert(msg);
    return toast(msg, 'err');
  }

  showCaseConflictAlert('');
  const isEscalatedCase = activeModalCaseState?.caseStatus === 'ESCALATED';
  const canReassignDropdown = isPrivileged && (isEscalatedCase || Boolean(activeModalCaseState?.forceTakeover));
  const selectedAssignee = ($('#editCaseAssignee')?.value || 'Unassigned').trim() || 'Unassigned';
  const payload = {
    status: statusVal,
    priority: $('#editCasePriority')?.value,
    disposition: dispVal,
    notes: $('#editCaseNotes')?.value,
    assign_to_current_user: !canReassignDropdown,
    expected_updated_at: activeModalCaseState?.expectedUpdatedAt || '',
    force_takeover: Boolean(activeModalCaseState?.forceTakeover)
  };
  if (canReassignDropdown) {
    payload.assignee = selectedAssignee;
  }

  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/update`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (res.status === 409 && data && data.conflict) {
      if (activeModalCaseState) activeModalCaseState.forceTakeover = false;
      showCaseConflictAlert(
        data.error || 'Terjadi konflik perubahan dengan pengguna lain.',
        'error',
        Boolean(data.can_takeover)
      );
      toast(data.error || 'Konflik perubahan terdeteksi.', 'err');
      if (data.conflict_type === 'stale_data') {
        await loadCasesFromApi();
        await window.openCaseModal(caseId);
        showCaseConflictAlert(data.error, 'warning');
      }
      return;
    }
    if (res.ok && data && data.ok) {
      const assignedTo = data.assignee || (canReassignDropdown ? selectedAssignee : sessionActor);
      const syncedAlerts = Number(data.linked_alerts_updated || 0);
      const syncMsg = syncedAlerts > 0 ? ` & ${syncedAlerts} alert terkait` : '';
      const msg = String(assignedTo).toLowerCase() === 'unassigned'
        ? `Kasus ${caseId}${syncMsg} berhasil disimpan dengan status Unassigned (siap diambil penyelidik).`
        : `Kasus ${caseId}${syncMsg} berhasil disimpan dan di-assign ke ${assignedTo}!`;
      toast(msg, 'ok');
      closeCaseModal();
      await loadCasesFromApi();
      window.FCIP_GLOBAL?.syncWorkspaceBadges?.();
    } else {
      showCaseConflictAlert(data.error || 'Gagal memperbarui status kasus.');
      toast(data.error || 'Gagal memperbarui status kasus.', 'err');
    }
  } catch (err) {
    toast(`Gagal tersambung ke server: ${err.message}`, 'err');
  }
}

function exportCasesCsv() {
  if (!dbCases.length) return toast('Tidak ada data kasus untuk diekspor.', 'err');
  const headers = ['Case ID', 'Alert ID', 'Account ID', 'Subject', 'Case Type', 'Exposure IDR', 'Risk Level', 'Risk Score', 'Status', 'Assignee', 'SLA', 'Disposition', 'Notes', 'Updated At'];
  const rows = dbCases.map(c => [
    c.case_id, c.alert_id || '', c.account_id || '', c.subject || '', c.case_type || '',
    c.exposure || 0, c.risk || '', c.risk_score || '', c.status || '', c.assignee || '',
    c.sla || '', c.disposition || '', (c.notes || '').replace(/[\r\n]+/g, ' '), c.updated_at || c.created_at || ''
  ]);

  let csv = headers.join(',') + '\n';
  rows.forEach(r => {
    csv += r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(',') + '\n';
  });

  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `FCIP_Cases_Export_${new Date().toISOString().slice(0,10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
  toast('Data kasus berhasil diekspor ke CSV.', 'ok');
}

document.addEventListener('DOMContentLoaded', async () => {
  await Promise.all([loadInvestigatorsFromApi(), loadCasesFromApi()]);

  const deepCaseId = new URLSearchParams(window.location.search).get('case_id');
  if (deepCaseId) {
    openCaseModal(deepCaseId);
  }

  $('#caseSearch')?.addEventListener('input', () => { casePage = 0; renderCases(); });
  $('#caseRiskFilter')?.addEventListener('change', () => { casePage = 0; renderCases(); });
  $('#caseStatusFilter')?.addEventListener('change', () => { casePage = 0; renderCases(); });
  $('#caseAssigneeFilter')?.addEventListener('change', () => { casePage = 0; renderCases(); });
  $('#caseDetectionFilter')?.addEventListener('change', () => { casePage = 0; renderCases(); });

  $('#exportCasesBtn')?.addEventListener('click', exportCasesCsv);
  $('#editCaseForm')?.addEventListener('submit', handleCaseFormSubmit);
  $('#releaseCaseBtn')?.addEventListener('click', () => {
    const box = $('#caseReleaseBox');
    if (!box) return;
    const nextOpen = box.style.display === 'none' || !box.style.display;
    box.style.display = nextOpen ? 'block' : 'none';
    if (nextOpen) $('#caseReleaseReasonInput')?.focus();
  });
  $('#cancelReleaseCaseBtn')?.addEventListener('click', () => {
    const box = $('#caseReleaseBox');
    if (box) box.style.display = 'none';
  });
  $('#confirmReleaseCaseBtn')?.addEventListener('click', handleReleaseCase);
  $('#closeCaseModalBtn')?.addEventListener('click', closeCaseModal);
  $('#cancelCaseModalBtn')?.addEventListener('click', closeCaseModal);
  $('#caseEditBackdrop')?.addEventListener('click', (e) => {
    if (e.target.id === 'caseEditBackdrop') closeCaseModal();
  });
});
