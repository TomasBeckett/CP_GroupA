/**
 * FCIP Alert Queue Management & Triage
 * Displays unique accounts having alert records, isolated by selected dataset & detection pipeline.
 */
(function() {
'use strict';

let criticalAccounts = [];
let accountPage = 0;
const accountPageSize = 25;
let totalAccountCount = 0;
let totalPages = 1;
let searchDebounceTimer = null;
let lastFilterMismatchMessage = '';
let alertsFetchSeq = 0;

function canAccessCases() {
  if (window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.canAccessView === 'function') {
    return window.FCIP_GLOBAL.canAccessView('cases');
  }
  const role = String(document.documentElement.getAttribute('data-fcip-role') || 'analyst').trim().toLowerCase();
  return role !== 'analyst';
}

function canCreateCases() {
  const role = window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.getCurrentRoleKey === 'function'
    ? window.FCIP_GLOBAL.getCurrentRoleKey()
    : String(document.documentElement.getAttribute('data-fcip-role') || 'analyst').trim().toLowerCase();
  return role === 'admin' || role === 'analyst' || role === 'investigator' || role === 'supervisor';
}

function getSelectedDatasetContext() {
  const datasetSelect = $('#alertDatasetSelector');
  const urlParams = new URLSearchParams(window.location.search);
  const explicitUploadId = (urlParams.get('upload_id') || '').trim();
  const explicitType = (urlParams.get('type') || '').trim().toUpperCase();

  if (datasetSelect && datasetSelect.value) {
    const val = datasetSelect.value;
    if (val === 'ALL') {
      return { uploadId: 'ALL', datasetType: '' };
    }
    const opt = datasetSelect.selectedOptions ? datasetSelect.selectedOptions[0] : null;
    const dsCtx = window.FCIP_DATASET && window.FCIP_DATASET.parseAlertSelectorValue
      ? window.FCIP_DATASET.parseAlertSelectorValue(val)
      : { upload_id: val, dataset_type: '' };
    const uploadId = (opt && opt.getAttribute('data-upload-id')) || dsCtx.upload_id || val;
    const datasetType = ((opt && opt.getAttribute('data-type')) || dsCtx.dataset_type || '').toUpperCase();
    return { uploadId, datasetType };
  }

  if (explicitUploadId && explicitUploadId.toUpperCase() !== 'ALL') {
    return {
      uploadId: explicitUploadId,
      datasetType: (explicitType === 'FRAUD' || explicitType === 'AML') ? explicitType : ''
    };
  }

  return { uploadId: 'ALL', datasetType: '' };
}

function formatNumber(n) {
  return new Intl.NumberFormat('id-ID').format(Number(n) || 0);
}

function rupiah(amount) {
  return 'Rp ' + new Intl.NumberFormat('id-ID').format(Number(amount) || 0);
}

function statusClass(status) {
  const s = String(status || '').toUpperCase();
  if (s.includes('CLOSED')) return 'closed';
  if (s.includes('ESCALAT')) return 'escalated';
  if (s.includes('INVESTIGAT') || s.includes('PROGRESS')) return 'in-progress';
  return 'open';
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

async function loadAlertsFromApi() {
  const { uploadId: activeUploadId, datasetType } = getSelectedDatasetContext();
  const urlParams = new URLSearchParams(window.location.search);
  const urlType = (urlParams.get('type') || '').trim().toUpperCase();

  // Set type filter if coming from URL (only if not yet set)
  const typeFilterEl = $('#alertTypeFilter');
  if (typeFilterEl && !typeFilterEl.value && (urlType === 'FRAUD' || urlType === 'AML')) {
    typeFilterEl.value = urlType;
  }
  const activeTypeFilter = (typeFilterEl?.value || '').trim().toUpperCase();
  const effectiveLabel = activeTypeFilter || datasetType || 'ALL';

  const queueSource = $('#alertQueueSource');
  if (queueSource) {
    if (activeUploadId && activeUploadId !== 'ALL') {
      queueSource.textContent = `Batch: ${activeUploadId} (${datasetType || effectiveLabel})`;
    } else {
      queueSource.textContent = activeTypeFilter ? `All Datasets · Filter: ${activeTypeFilter}` : 'All Datasets Active';
    }
  }

  const queueHint = $('#alertQueueHint');
  if (queueHint) {
    if (datasetType === 'AML' || activeTypeFilter === 'AML') {
      queueHint.textContent = 'Menampilkan khusus akun dengan indikasi AML · Total Alerts, Highest Risk Score & Nominal hanya dari pipeline AML.';
    } else if (datasetType === 'FRAUD' || activeTypeFilter === 'FRAUD') {
      queueHint.textContent = 'Menampilkan khusus akun dengan indikasi Fraud · Total Alerts, Highest Risk Score & Nominal hanya dari pipeline Fraud.';
    } else {
      queueHint.textContent = 'Akun terindikasi mencurigakan dari Fraud dan AML · Diurutkan skor risiko tertinggi & volume alert.';
    }
  }

  const searchVal = ($('#alertSearch')?.value || '').trim();
  const priorityVal = ($('#alertPriorityFilter')?.value || '').trim();
  const statusVal = ($('#alertStatusFilter')?.value || '').trim();
  const assigneeVal = ($('#alertAssigneeFilter')?.value || '').trim();

  const tbody = $('#alertQueueBody') || $('#alertQueueTableBody');
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="10"><div style="text-align:center;padding:28px;color:var(--text-muted)"><span style="display:inline-block;animation:spin 1s infinite linear">⏳</span> Memuat daftar akun terindikasi dari database...</div></td></tr>`;
  }

  lastFilterMismatchMessage = '';
  const reqId = ++alertsFetchSeq;
  try {
    const params = {
      page: accountPage,
      limit: accountPageSize
    };

    if (activeUploadId && activeUploadId !== 'ALL') {
      params.upload_id = activeUploadId;
    }
    if (datasetType) {
      params.dataset_type = datasetType;
    }
    if (activeTypeFilter && activeTypeFilter !== 'ALL') {
      params.type = activeTypeFilter;
    }
    params.priority = (priorityVal && priorityVal.toUpperCase() !== 'ALL')
      ? priorityVal.toUpperCase()
      : 'ALL';
    if (searchVal) {
      params.search = searchVal;
    }
    if (statusVal && statusVal !== 'ALL') {
      params.status = statusVal;
    }
    if (assigneeVal && assigneeVal !== 'ALL' && assigneeVal.toLowerCase() !== 'anyone') {
      params.analyst = assigneeVal;
    }

    const res = await API.getCriticalAccounts(params);
    if (reqId !== alertsFetchSeq) return;
    if (res && res.ok && Array.isArray(res.accounts)) {
      criticalAccounts = res.accounts;
      totalAccountCount = Number(res.total_accounts) || 0;
      totalPages = Number(res.total_pages) || 1;
      if (res.filter_mismatch && res.message) {
        lastFilterMismatchMessage = res.message;
      }
    } else {
      criticalAccounts = [];
      totalAccountCount = 0;
      totalPages = 1;
    }
  } catch (err) {
    if (reqId !== alertsFetchSeq) return;
    console.warn('API getCriticalAccounts error:', err);
    criticalAccounts = [];
    totalAccountCount = 0;
    totalPages = 1;
  }

  if (reqId !== alertsFetchSeq) return;
  renderAlertQueue();
}

function renderAlertQueue() {
  const tbody = $('#alertQueueBody') || $('#alertQueueTableBody');
  if (!tbody) return;

  if (criticalAccounts.length === 0) {
    const emptyMsg = lastFilterMismatchMessage || 'Tidak ada akun dengan alert yang cocok dengan kriteria filter pada dataset ini.';
    tbody.innerHTML = `<tr><td colspan="10"><div class="empty-state" style="text-align:center;padding:36px;color:var(--text-muted)">${escapeHtml(emptyMsg)}</div></td></tr>`;
  } else {
    const startIndex = accountPage * accountPageSize;
    tbody.innerHTML = criticalAccounts.map((a, idx) => {
      const rowNo = startIndex + idx + 1;
      const typeStr = (a.alert_type || 'AML').toUpperCase();
      let typeClass = 'aml';
      if (typeStr.includes('FRAUD') && typeStr.includes('AML')) {
        typeClass = 'fraud-aml';
      } else if (typeStr === 'FRAUD') {
        typeClass = 'fraud';
      }

      const scoreVal = Number(a.highest_risk_score) || 0;
      let scoreColor = 'var(--text-secondary)';
      if (scoreVal >= 80) scoreColor = 'var(--red)';
      else if (scoreVal >= 60) scoreColor = 'var(--amber)';
      else if (scoreVal >= 30) scoreColor = 'var(--amber)';

      const prioRaw = String(a.priority || 'MEDIUM').toUpperCase();
      let prioClass = 'medium';
      if (prioRaw.includes('CRIT')) prioClass = 'critical';
      else if (prioRaw.includes('HIGH')) prioClass = 'high';
      else if (prioRaw.includes('LOW')) prioClass = 'low';

      const totalAlerts = Number(a.total_alerts || a.total_critical_alerts) || 1;
      const totalAmt = Number(a.total_amount_idr) || 0;
      const statusText = (a.status || 'OPEN').toUpperCase();
      const analystName = a.analyst || 'Unassigned';

      return `
        <tr>
          <td class="nowrap" style="color:var(--text-muted);font-size:11px">${rowNo}</td>
          <td>
            <a href="javascript:void(0)" 
               class="account-interactive-link acct-id-link" 
               data-account="${escapeHtml(a.account_id)}" 
               data-type="${escapeHtml(typeStr)}" 
               data-batch="${escapeHtml(a.upload_batch_id || '')}" 
               title="Klik untuk membuka Account Detail">
              ${escapeHtml(a.account_id)}
            </a>
          </td>
          <td>
            <strong style="color:var(--text-primary);font-size:12px">${escapeHtml(a.customer_name || '—')}</strong>
          </td>
          <td>
            <span class="type-pill ${typeClass}">${escapeHtml(typeStr)}</span>
          </td>
          <td>
            <span class="priority ${prioClass}">${escapeHtml(prioRaw)}</span>
          </td>
          <td class="nowrap text-right" style="text-align:right">
            <strong style="color:var(--text-primary);font-size:12px">${formatNumber(totalAlerts)}</strong>
          </td>
          <td class="nowrap text-right" style="text-align:right">
            <strong style="color:${scoreColor};font-size:12px">${scoreVal.toFixed(1)}%</strong>
          </td>
          <td class="nowrap text-right" style="text-align:right;color:var(--text-secondary)">
            ${rupiah(totalAmt)}
          </td>
          <td>
            <span class="status ${statusClass(statusText)}">${escapeHtml(statusText)}</span>
          </td>
          <td class="nowrap">
            <span style="color:${analystName === 'Unassigned' ? 'var(--text-muted)' : 'var(--text-primary)'}">
              ${escapeHtml(analystName)}
            </span>
          </td>
        </tr>
      `;
    }).join('');
  }

  // Update text & counters
  const countText = $('#alertCountText');
  if (countText) {
    countText.textContent = `Menampilkan ${criticalAccounts.length} akun pada halaman ini · ${formatNumber(totalAccountCount)} total akun terindikasi`;
  }
  const pagText = $('#alertPaginationText');
  if (pagText) {
    pagText.textContent = `Halaman ${accountPage + 1} dari ${totalPages} · Urutan: Skor Tertinggi, Total Alert, Waktu Terbaru`;
  }

  const prevBtn = $('#alertPrevPage');
  const nextBtn = $('#alertNextPage');
  if (prevBtn) prevBtn.disabled = accountPage === 0;
  if (nextBtn) nextBtn.disabled = (accountPage + 1) >= totalPages;

  const navCount = $('#navAlertCount');
  if (navCount) navCount.textContent = formatNumber(totalAccountCount);
}

function initAlertQueue() {
  const dsContext = window.FCIP_DATASET || (typeof FCIP_DATASET !== 'undefined' ? FCIP_DATASET : null);
  if (dsContext) {
    dsContext.init((selDetail) => {
      if (selDetail && (selDetail.dataset_type === 'FRAUD' || selDetail.dataset_type === 'AML')) {
        const typeF = $('#alertTypeFilter');
        if (typeF) typeF.value = selDetail.dataset_type;
      } else if (selDetail && selDetail.upload_id === 'ALL') {
        const typeF = $('#alertTypeFilter');
        if (typeF) typeF.value = '';
      }
      accountPage = 0;
      loadAlertsFromApi();
    }).then(() => {
      const { datasetType } = getSelectedDatasetContext();
      const typeF = $('#alertTypeFilter');
      if (typeF && (datasetType === 'FRAUD' || datasetType === 'AML')) {
        typeF.value = datasetType;
      }
      loadAlertsFromApi();
    }).catch(() => {
      loadAlertsFromApi();
    });
  } else {
    loadAlertsFromApi();
  }

  // Deep-link support: /alerts?account=ACC-...
  const urlParams = new URLSearchParams(window.location.search);
  const deepAcct = (urlParams.get('account') || '').trim();
  if (deepAcct) {
    const deepType = (urlParams.get('type') || '').trim().toUpperCase();
    const deepBatch = (urlParams.get('upload_id') || '').trim();
    openAccountInvestigation(deepAcct, deepType, deepBatch);
  }

  // Search input with debounce
  $('#alertSearch')?.addEventListener('input', () => {
    clearTimeout(searchDebounceTimer);
    searchDebounceTimer = setTimeout(() => {
      accountPage = 0;
      loadAlertsFromApi();
    }, 300);
  });

  // Filter dropdown listeners
  ['#alertPriorityFilter', '#alertAssigneeFilter', '#alertStatusFilter'].forEach(sel => {
    $(sel)?.addEventListener('change', () => {
      accountPage = 0;
      loadAlertsFromApi();
    });
  });

  $('#alertTypeFilter')?.addEventListener('change', () => {
    accountPage = 0;
    loadAlertsFromApi();
  });

  window.addEventListener('fcip:alert-dataset-changed', (e) => {
    const det = e?.detail || {};
    const typeF = $('#alertTypeFilter');
    if (typeF) {
      if (det.dataset_type === 'FRAUD' || det.dataset_type === 'AML') {
        typeF.value = det.dataset_type;
      } else if (det.upload_id === 'ALL') {
        typeF.value = '';
      }
    }
    accountPage = 0;
    loadAlertsFromApi();
  });

  // Reset filters button
  $('#resetAlertFilters')?.addEventListener('click', () => {
    const searchInp = $('#alertSearch');
    if (searchInp) searchInp.value = '';
    const prioF = $('#alertPriorityFilter');
    if (prioF) prioF.value = '';
    const assigneeF = $('#alertAssigneeFilter');
    if (assigneeF) assigneeF.value = '';
    const statusF = $('#alertStatusFilter');
    if (statusF) statusF.value = '';
    const typeF = $('#alertTypeFilter');
    if (typeF) typeF.value = '';
    if (window.history && window.history.replaceState) {
      window.history.replaceState({}, '', window.location.pathname);
    }
    const dsSelect = $('#alertDatasetSelector');
    if (dsSelect) {
      dsSelect.value = 'ALL';
      dsSelect.dispatchEvent(new Event('change'));
    } else {
      accountPage = 0;
      loadAlertsFromApi();
    }
    if (typeof toast === 'function') toast('Filter alert berhasil direset.', 'info');
  });

  // Pagination buttons
  $('#alertPrevPage')?.addEventListener('click', () => {
    if (accountPage > 0) {
      accountPage--;
      loadAlertsFromApi();
    }
  });
  $('#alertNextPage')?.addEventListener('click', () => {
    if ((accountPage + 1) < totalPages) {
      accountPage++;
      loadAlertsFromApi();
    }
  });

  // Export CSV button (exports ALL matching active filters via backend endpoint)
  $('#exportAlertsBtn')?.addEventListener('click', async () => {
    if (!criticalAccounts.length) {
      if (typeof toast === 'function') toast('Tidak ada data akun untuk diekspor.', 'err');
      return;
    }
    try {
      const { uploadId: activeUploadId, datasetType } = getSelectedDatasetContext();
      const activeTypeFilter = ($('#alertTypeFilter')?.value || '').trim().toUpperCase();
      const searchVal = ($('#alertSearch')?.value || '').trim();
      const priorityVal = ($('#alertPriorityFilter')?.value || '').trim();
      const statusVal = ($('#alertStatusFilter')?.value || '').trim();
      const assigneeVal = ($('#alertAssigneeFilter')?.value || '').trim();

      const params = new URLSearchParams();
      if (activeUploadId && activeUploadId !== 'ALL') params.set('upload_id', activeUploadId);
      if (datasetType) params.set('dataset_type', datasetType);
      if (activeTypeFilter && activeTypeFilter !== 'ALL') params.set('type', activeTypeFilter);
      params.set('priority', (priorityVal && priorityVal.toUpperCase() !== 'ALL') ? priorityVal.toUpperCase() : 'ALL');
      if (searchVal) params.set('search', searchVal);
      if (statusVal && statusVal !== 'ALL') params.set('status', statusVal);
      if (assigneeVal && assigneeVal !== 'ALL' && assigneeVal.toLowerCase() !== 'anyone') params.set('analyst', assigneeVal);

      const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
      const headers = {};
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch(`/api/alerts/critical-accounts/export?${params.toString()}`, { headers });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const detLabel = (activeTypeFilter || datasetType || 'ALL').toLowerCase();
      link.setAttribute('download', `FCIP_Incoming_Alerts_${detLabel}_${new Date().toISOString().slice(0, 10)}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      if (typeof toast === 'function') toast('Export CSV sesuai filter aktif selesai.', 'ok');
    } catch (err) {
      console.warn('Backend CSV export failed, falling back to current page rows:', err);
      const headers = ['No', 'Account ID', 'Customer', 'Alert Type', 'Priority', 'Total Alerts', 'Highest Risk Score', 'Total Transaction Amount', 'Status', 'Analyst'];
      const rows = criticalAccounts.map((a, i) => [
        i + 1,
        a.account_id,
        `"${(a.customer_name || '').replace(/"/g, '""')}"`,
        a.alert_type,
        String(a.priority || 'MEDIUM').toUpperCase(),
        Number(a.total_alerts || a.total_critical_alerts) || 0,
        a.highest_risk_score,
        a.total_amount_idr,
        a.status,
        `"${(a.analyst || 'Unassigned').replace(/"/g, '""')}"`
      ]);
      const csvContent = 'data:text/csv;charset=utf-8,' + [headers.join(','), ...rows.map(e => e.join(','))].join('\n');
      const link = document.createElement('a');
      link.setAttribute('href', encodeURI(csvContent));
      link.setAttribute('download', `FCIP_Incoming_Alerts_${new Date().toISOString().slice(0, 10)}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }
  });

  // Full-Page Account Investigation triggers & listeners
  document.addEventListener('click', (e) => {
    const acctLink = e.target.closest('.account-interactive-link');
    if (acctLink) {
      e.preventDefault();
      const acct = acctLink.getAttribute('data-account');
      const type = acctLink.getAttribute('data-type');
      const batch = acctLink.getAttribute('data-batch');
      openAccountInvestigation(acct, type, batch);
    }
  });

  $('#openSelectedAlertBtn')?.addEventListener('click', () => {
    if (criticalAccounts && criticalAccounts.length > 0) {
      const top = criticalAccounts[0];
      const { uploadId: activeUploadId, datasetType } = getSelectedDatasetContext();
      const detCtx = datasetType || ($('#alertTypeFilter')?.value || top.alert_type || '');
      openAccountInvestigation(top.account_id, detCtx, activeUploadId);
    } else if (typeof toast === 'function') {
      toast('Tidak ada akun terindikasi yang dapat dibuka saat ini.', 'err');
    }
  });

  $('#backToAlertQueueBtn')?.addEventListener('click', () => backToAlertQueue(false));
  $('#createCaseFromInvestigationBtn')?.addEventListener('click', createCaseForCurrentAccount);
  $('#invCreateCaseTabBtn')?.addEventListener('click', createCaseForCurrentAccount);

  // Investigation Tabs switching
  $$('#invDetailTabs [data-inv-tab]').forEach(tabBtn => {
    tabBtn.addEventListener('click', () => {
      const targetTab = tabBtn.getAttribute('data-inv-tab');
      switchInvestigationTab(targetTab);
    });
  });

  // Browser back button returns cleanly from investigation view
  window.addEventListener('popstate', () => {
    const params = new URLSearchParams(window.location.search);
    const acct = (params.get('account') || '').trim();
    if (acct) {
      openAccountInvestigation(acct, params.get('type') || '', params.get('upload_id') || '', true);
    } else {
      backToAlertQueue(true);
    }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initAlertQueue);
} else {
  initAlertQueue();
}

// =====================================================================
// FULL-PAGE ACCOUNT INVESTIGATION WORKSPACE
// =====================================================================
let activeInvestigationState = null;
let preInvestigationSearch = null;

function switchInvestigationTab(tabName) {
  $$('#invDetailTabs [data-inv-tab]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-inv-tab') === tabName);
  });
  $$('.inv-tab-pane[data-inv-pane]').forEach(pane => {
    const isActive = pane.getAttribute('data-inv-pane') === tabName;
    pane.classList.toggle('active', isActive);
    pane.style.display = isActive ? 'block' : 'none';
  });
}

function renderCaseActionHeader(activeCase) {
  const topActions = $('.inv-top-actions');
  const badgeEl = $('#invExistingCaseBadge');
  const createBtn = $('#createCaseFromInvestigationBtn');
  const tabCreateBtn = $('#invCreateCaseTabBtn');
  const goToCasesLink = $('#invGoToCasesLink');
  const actionHeaderCol = $('#invCaseHistoryActionCol');
  const caseTabBtn = $('#invDetailTabs [data-inv-tab="case"]');
  const caseTabPane = $('.inv-tab-pane[data-inv-pane="case"]');
  const allowCases = canAccessCases();
  const allowCreate = canCreateCases();

  if (topActions) {
    topActions.style.display = (allowCases || allowCreate) ? '' : 'none';
  }
  if (caseTabBtn) {
    caseTabBtn.style.display = allowCases ? '' : 'none';
  }
  if (!allowCases) {
    if (caseTabPane) caseTabPane.style.display = 'none';
    if (caseTabBtn && caseTabBtn.classList.contains('active')) {
      switchInvestigationTab('overview');
    }
  }
  if (goToCasesLink) {
    goToCasesLink.style.display = allowCases ? '' : 'none';
  }
  if (actionHeaderCol) {
    actionHeaderCol.style.display = allowCases ? '' : 'none';
  }

  if (createBtn) createBtn.style.display = allowCreate ? '' : 'none';
  if (tabCreateBtn) tabCreateBtn.style.display = (allowCases && allowCreate) ? '' : 'none';

  if (activeCase && activeCase.case_id) {
    if (badgeEl) {
      badgeEl.className = 'inv-case-linked-pill';
      badgeEl.style.display = 'inline-flex';
      badgeEl.innerHTML = allowCases
        ? `
        <span>✓ Case Terhubung: <strong>${escapeHtml(activeCase.case_id)}</strong> (${escapeHtml(activeCase.status || 'OPEN')})</span>
        <a href="/cases">Lihat di Case Management ↗</a>
      `
        : `
        <span>✓ Case Terhubung: <strong>${escapeHtml(activeCase.case_id)}</strong> (${escapeHtml(activeCase.status || 'OPEN')})</span>
      `;
    }
    if (createBtn) {
      createBtn.disabled = false;
      createBtn.textContent = '✓ Case Sudah Aktif';
      createBtn.className = 'btn secondary';
    }
    if (tabCreateBtn) {
      tabCreateBtn.disabled = false;
      tabCreateBtn.textContent = 'Lihat Case Aktif';
    }
  } else {
    if (badgeEl) {
      badgeEl.style.display = 'none';
      badgeEl.innerHTML = '';
    }
    if (createBtn) {
      createBtn.disabled = false;
      createBtn.textContent = '+ Create Case';
      createBtn.className = 'btn';
    }
    if (tabCreateBtn) {
      tabCreateBtn.disabled = false;
      tabCreateBtn.textContent = '+ Create Case';
    }
  }
}

function renderCaseHistoryTable(existingCases) {
  const tbody = $('#invCaseHistoryBody');
  if (!tbody) return;
  const allowCases = canAccessCases();
  const actionHeaderCol = $('#invCaseHistoryActionCol');
  if (actionHeaderCol) {
    actionHeaderCol.style.display = allowCases ? '' : 'none';
  }
  if (!existingCases || !existingCases.length) {
    tbody.innerHTML = `<tr><td colspan="${allowCases ? 8 : 7}" style="text-align:center;padding:24px;color:var(--muted)">Belum ada Case yang dibuat untuk akun ini. Klik <strong>+ Create Case</strong> untuk membuat kasus investigasi baru di MariaDB.</td></tr>`;
    return;
  }
  tbody.innerHTML = existingCases.map(c => {
    const dt = String(c.detection_type || c.case_type || 'AML').toUpperCase();
    const dtClass = dt.includes('FRAUD') && dt.includes('AML') ? 'fraud-aml' : dt.includes('FRAUD') ? 'fraud' : 'aml';
    const prio = String(c.priority || c.risk || 'HIGH').toUpperCase();
    const pClass = prio === 'CRITICAL' ? 'critical' : prio === 'HIGH' ? 'high' : prio === 'MEDIUM' ? 'medium' : 'low';
    const actionCell = allowCases
      ? `<td><a href="/cases?case_id=${encodeURIComponent(c.case_id)}" class="btn secondary small">Buka di Case Management</a></td>`
      : '';
    return `
      <tr>
        <td class="mono" style="font-weight:600;color:var(--accent)">${escapeHtml(c.case_id)}</td>
        <td><span class="type-pill ${dtClass}">${escapeHtml(dt)}</span></td>
        <td><span class="priority ${pClass}">${escapeHtml(prio)}</span></td>
        <td style="font-weight:700">${(Number(c.risk_score) || 0).toFixed(1)}%</td>
        <td><span class="status ${statusClass(c.status)}">${escapeHtml(c.status || 'OPEN')}</span></td>
        <td>${escapeHtml(c.assignee || 'Unassigned')}</td>
        <td class="muted">${escapeHtml(c.created_at || '—')}</td>
        ${actionCell}
      </tr>
    `;
  }).join('');
}

function renderTransactionPatternChart(pattern) {
  const chartWrap = $('#acctPatternChartWrap');
  const scaleLabel = $('#acctPatternScaleLabel');
  const reqGran = (pattern?.requested_granularity || 'auto').toLowerCase();

  if (scaleLabel) {
    scaleLabel.textContent = pattern?.granularity_label || 'Skala adaptif otomatis';
  }

  document.querySelectorAll('#acctPatternGranularityBar .pattern-gran-btn').forEach(btn => {
    const isActive = (btn.getAttribute('data-granularity') || 'auto') === reqGran;
    btn.classList.toggle('active', isActive);
    btn.style.background = isActive ? 'var(--accent)' : 'transparent';
    btn.style.color = isActive ? '#ffffff' : 'var(--text-secondary)';
    btn.style.fontWeight = isActive ? '600' : '400';
  });

  if (!chartWrap) return;
  const periods = pattern?.periods || [];
  if (!periods.length) {
    chartWrap.innerHTML = '<div style="width:100%;text-align:center;color:var(--text-muted);font-size:11px;align-self:center">Belum ada riwayat transaksi untuk divisualisasikan.</div>';
    return;
  }

  const maxVal = Math.max(1, ...periods.map(p => Math.max(p.in_amount || 0, p.out_amount || 0)));
  const barWidth = periods.length > 9 ? 12 : 16;
  chartWrap.innerHTML = periods.map(p => {
    const inAmt = Number(p.in_amount || 0);
    const outAmt = Number(p.out_amount || 0);
    const inH = inAmt > 0 ? Math.max(8, Math.round((inAmt / maxVal) * 108)) : 2;
    const outH = outAmt > 0 ? Math.max(8, Math.round((outAmt / maxVal) * 108)) : 2;
    const susp = Number(p.suspicious_count || 0);
    const txTotal = Number(p.tx_count ?? ((p.normal_count || 0) + susp));
    const fullInfo = `${p.full_period || p.period} · ${txTotal} tx` + (susp > 0 ? ` (${susp} alert)` : '');
    const suspBadge = susp > 0 ? `<span title="${susp} transaksi terindikasi alert" style="width:5px;height:5px;border-radius:50%;background:var(--red);display:inline-block;margin-bottom:2px"></span>` : '';

    return `
      <div title="${escapeHtml(fullInfo)}&#10;Masuk (IN): ${rupiah(inAmt)}&#10;Keluar (OUT): ${rupiah(outAmt)}" style="display:flex;flex-direction:column;align-items:center;gap:4px;height:100%;justify-content:flex-end;min-width:${barWidth * 2 + 10}px;flex:0 0 auto">
        ${suspBadge}
        <div style="display:flex;align-items:flex-end;gap:3px">
          <div style="width:${barWidth}px;height:${inH}px;background:var(--accent);opacity:${inAmt > 0 ? 1 : 0.25};border-radius:3px 3px 0 0;transition:height 0.3s"></div>
          <div style="width:${barWidth}px;height:${outH}px;background:var(--red);opacity:${outAmt > 0 ? 1 : 0.25};border-radius:3px 3px 0 0;transition:height 0.3s"></div>
        </div>
        <span style="font-size:9px;color:var(--muted);white-space:nowrap">${escapeHtml(p.period)}</span>
      </div>
    `;
  }).join('');
}

async function reloadPatternChartGranularity(granularity) {
  if (!activeInvestigationState || !activeInvestigationState.accountId) return;
  const { accountId, alertType, uploadBatchId } = activeInvestigationState;
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    let url = `/api/accounts/${encodeURIComponent(accountId)}/detail?type=${encodeURIComponent(alertType || '')}&granularity=${encodeURIComponent(granularity || 'auto')}`;
    if (uploadBatchId && uploadBatchId !== 'ALL') {
      url += `&upload_id=${encodeURIComponent(uploadBatchId)}`;
    }
    const res = await fetch(url, { headers });
    if (!res.ok) return;
    const data = await res.json();
    if (data && data.ok && data.pattern_analysis) {
      activeInvestigationState.data.pattern_analysis = data.pattern_analysis;
      renderTransactionPatternChart(data.pattern_analysis);
    }
  } catch (err) {
    console.warn('Failed to switch pattern chart granularity:', err);
  }
}

document.addEventListener('click', (e) => {
  const granBtn = e.target.closest('#acctPatternGranularityBar .pattern-gran-btn');
  if (granBtn) {
    const gran = granBtn.getAttribute('data-granularity') || 'auto';
    reloadPatternChartGranularity(gran);
  }
});

async function openAccountInvestigation(accountId, alertType, uploadBatchId, skipPushState = false) {
  const listSection = $('#alertQueueListSection');
  const invView = $('#accountInvestigationView');
  if (!invView) return;

  if (listSection) listSection.style.display = 'none';
  invView.style.display = 'block';
  window.scrollTo({ top: 0, behavior: 'smooth' });
  switchInvestigationTab('overview');

  if (!skipPushState && window.history && window.history.pushState) {
    if (preInvestigationSearch === null) {
      const curUrl = new URL(window.location.href);
      curUrl.searchParams.delete('account');
      preInvestigationSearch = curUrl.search;
    }
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.set('account', accountId);
    if (alertType) nextUrl.searchParams.set('type', alertType);
    if (uploadBatchId && uploadBatchId !== 'ALL') nextUrl.searchParams.set('upload_id', uploadBatchId);
    window.history.pushState({ accountId }, '', nextUrl.toString());
  }

  const isFraud = String(alertType).toUpperCase().includes('FRAUD');
  const isBoth = String(alertType).toUpperCase().includes('FRAUD') && String(alertType).toUpperCase().includes('AML');

  const acctPill = $('#acctInvAccountPill');
  if (acctPill) acctPill.textContent = accountId;
  const typeTag = $('#acctModalTypeTag');
  if (typeTag) {
    typeTag.textContent = isBoth ? 'FRAUD & AML ENGINES' : isFraud ? 'FRAUD ENGINE' : alertType ? 'AML ENGINE' : 'ALL PIPELINES';
    typeTag.className = `tag ${isBoth ? 'cyan' : isFraud ? 'red' : 'cyan'}`;
  }

  const loadingEl = $('#acctInvLoading');
  const contentEl = $('#acctInvContent');
  if (loadingEl) {
    loadingEl.style.display = 'block';
    loadingEl.textContent = `Memuat profil investigasi lengkap akun ${accountId} dari database MariaDB...`;
  }
  if (contentEl) contentEl.style.display = 'none';
  renderCaseActionHeader(null);

  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    let url = `/api/accounts/${encodeURIComponent(accountId)}/detail?type=${encodeURIComponent(alertType || '')}`;
    if (uploadBatchId && uploadBatchId !== 'ALL') {
      url += `&upload_id=${encodeURIComponent(uploadBatchId)}`;
    }

    const res = await fetch(url, { headers });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error((data && data.error) ? data.error : `HTTP ${res.status}`);
    if (!data || !data.ok) throw new Error((data && data.error) || 'Failed to fetch account detail');

    const acct = data.account || {};
    const cross = data.cross_pipeline || null;
    const pattern = data.pattern_analysis || {};
    const recommendations = data.recommendations || [];
    const riskMgmt = data.risk_management || {};
    const txList = data.related_transactions || [];
    const alerts = data.alerts || [];
    const existingCases = data.existing_cases || [];
    const activeCase = data.active_case || null;

    activeInvestigationState = {
      accountId,
      alertType: alertType || '',
      uploadBatchId: uploadBatchId || '',
      data
    };

    // Update top header & banner
    const bannerTitle = $('#acctInvBannerTitle');
    if (bannerTitle) bannerTitle.textContent = `${acct.customer_name || accountId} · ${accountId}`;

    const bannerSub = $('#acctInvBannerSub');
    if (bannerSub) {
      const batchInfo = (uploadBatchId && uploadBatchId !== 'ALL') ? `Batch ${uploadBatchId}` : 'All Uploaded Batches';
      const corrSuffix = cross && cross.has_cross_pipeline
        ? ` · Korelasi lintas pipeline terdeteksi (${cross.correlated_tx_count || 0} transaksi bersama)`
        : '';
      bannerSub.textContent = `${acct.account_type || 'Account'} · ${acct.currency || 'IDR'} · ${batchInfo}${corrSuffix}`;
    }

    const ctxSub = $('#invContextSubtitle');
    if (ctxSub) {
      ctxSub.textContent = `Akun ${accountId} (${acct.customer_name || 'Nasabah'})`;
    }

    const primaryAlertTag = $('#acctInvPrimaryAlertTag');
    if (primaryAlertTag) {
      primaryAlertTag.textContent = alerts.length
        ? `Primary Alert: ${alerts[0].alert_id} (${alerts.length} total)`
        : '0 Alerts';
    }

    // Refine Type Tag based on actual pipeline detections if ALL/generic
    if (typeTag && cross) {
      if (cross.has_fraud && cross.has_aml) {
        typeTag.textContent = 'FRAUD & AML DETECTED';
        typeTag.className = 'tag cyan';
      } else if (cross.has_fraud) {
        typeTag.textContent = 'FRAUD DETECTION ONLY';
        typeTag.className = 'tag red';
      } else if (cross.has_aml) {
        typeTag.textContent = 'AML DETECTION ONLY';
        typeTag.className = 'tag cyan';
      }
    }

    renderCaseActionHeader(activeCase);
    renderCaseHistoryTable(existingCases);

    // SECTION A: ACCOUNT SUMMARY (ALL 11 METRICS)
    $('#acctSummaryName') && ($('#acctSummaryName').textContent = acct.customer_name || '—');
    $('#acctSummaryId') && ($('#acctSummaryId').textContent = acct.account_id || accountId);
    $('#acctSummaryType') && ($('#acctSummaryType').textContent = `${acct.account_type || 'Digital Wallet / Giro'}${acct.owner_type ? ` (${acct.owner_type})` : ''}`);
    $('#acctSummaryCurrency') && ($('#acctSummaryCurrency').textContent = acct.currency || 'IDR');
    $('#acctSummaryStatus') && ($('#acctSummaryStatus').textContent = acct.status || 'Active');
    $('#acctSummaryAlerts') && ($('#acctSummaryAlerts').textContent = `${acct.total_alerts || 0} alerts`);
    $('#acctSummaryTxCount') && ($('#acctSummaryTxCount').textContent = `${formatNumber(acct.total_transactions || 0)} tx`);
    $('#acctSummaryTotalAmount') && ($('#acctSummaryTotalAmount').textContent = rupiah(acct.total_amount || 0));
    $('#acctSummarySuspAmount') && ($('#acctSummarySuspAmount').textContent = rupiah(acct.total_suspicious_amount || 0));
    $('#acctSummaryRiskScore') && ($('#acctSummaryRiskScore').textContent = `${(Number(acct.risk_score) || 0).toFixed(1)}%`);
    $('#acctSummaryRiskLevel') && ($('#acctSummaryRiskLevel').textContent = acct.risk_level || 'LOW');

    const riskPill = $('#acctRiskPill');
    if (riskPill) {
      riskPill.textContent = `RISK: ${acct.risk_level || 'LOW'} (${(Number(acct.risk_score) || 0).toFixed(1)}%)`;
      riskPill.className = `tag ${acct.risk_level === 'CRITICAL' || acct.risk_level === 'HIGH' ? 'red' : acct.risk_level === 'MEDIUM' ? 'amber' : 'green'}`;
    }

    // SECTION B: STRICT CONDITIONAL PIPELINE CORRELATION (FRAUD vs AML)
    const crossSec = $('#acctCrossPipelineSection');
    const crossGrid = $('#acctCrossPipelineGrid');
    const crossBadge = $('#acctCrossCorrBadge');
    const crossHeading = $('#acctCrossPipelineHeading');
    const hasFraud = Boolean(cross && cross.has_fraud);
    const hasAml = Boolean(cross && cross.has_aml);

    if (crossSec && crossGrid && cross && (hasFraud || hasAml)) {
      crossSec.style.display = 'block';
      if (crossHeading) {
        crossHeading.textContent = (hasFraud && hasAml)
          ? 'B. Korelasi Lintas Pipeline (Fraud & AML)'
          : hasFraud
            ? 'B. Hasil Deteksi Pipeline Fraud'
            : 'B. Hasil Deteksi Pipeline AML';
      }
      if (crossBadge) {
        crossBadge.textContent = (hasFraud && hasAml)
          ? `Dual Detection (${cross.correlated_tx_count || 0} Shared Tx)`
          : hasFraud ? 'Fraud Pipeline Only' : 'AML Pipeline Only';
        crossBadge.className = `tag ${(hasFraud && hasAml) ? 'amber' : hasFraud ? 'red' : 'cyan'}`;
      }

      crossGrid.style.gridTemplateColumns = (hasFraud && hasAml) ? '1fr 1fr' : '1fr';

      const fDet = cross.fraud || {};
      const aDet = cross.aml || {};
      const renderPipelineCard = (title, badgeClass, det, activeCtx) => `
        <div style="background:var(--bg-secondary);border:1px solid ${activeCtx ? 'var(--border-active)' : 'var(--border)'};border-radius:4px;padding:14px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
            <strong style="font-size:12px;color:var(--text-primary)">${escapeHtml(title)}${activeCtx ? ' (Konteks Utama)' : ''}</strong>
            <span class="tag ${badgeClass}" style="font-size:10px">${escapeHtml(det.priority || 'HIGH')}</span>
          </div>
          <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;font-size:11px;margin-bottom:10px">
            <div><small style="color:var(--muted);display:block;font-size:9px">TOTAL ALERTS</small><strong style="font-size:14px">${formatNumber(det.total_alerts)}</strong></div>
            <div><small style="color:var(--muted);display:block;font-size:9px">HIGHEST RISK</small><strong style="font-size:14px;color:${det.highest_risk_score>=80?'var(--red)':'var(--amber)'}">${Number(det.highest_risk_score || 0).toFixed(1)}%</strong></div>
            <div><small style="color:var(--muted);display:block;font-size:9px">NOMINAL TERINDIKASI</small><strong style="font-size:13px">${rupiah(det.total_amount_idr || 0)}</strong></div>
          </div>
          <div style="font-size:11px;color:var(--text-secondary);margin-bottom:4px">
            <strong>Pola Terdeteksi:</strong> ${escapeHtml((det.patterns && det.patterns.length) ? det.patterns.join(', ') : '—')}
          </div>
          ${det.latest_reason ? `<div style="font-size:11px;color:var(--text-muted)"><strong>Indikator Terbaru:</strong> ${escapeHtml(det.latest_reason)}</div>` : ''}
        </div>
      `;

      let cardsHtml = '';
      if (hasFraud) cardsHtml += renderPipelineCard('Fraud Detection Engine (Isolation Forest)', 'red', fDet, cross.active_context === 'FRAUD');
      if (hasAml) cardsHtml += renderPipelineCard('AML Detection Engine (Random Forest)', 'cyan', aDet, cross.active_context === 'AML');
      crossGrid.innerHTML = cardsHtml;
    } else if (crossSec) {
      crossSec.style.display = 'none';
    }

    // TAB 1: OVERVIEW - ALERTS TABLE
    const alertsCountBadge = $('#invAlertsCountBadge');
    if (alertsCountBadge) alertsCountBadge.textContent = `${alerts.length} Alerts`;
    const alertsTbody = $('#invAlertsTableBody');
    if (alertsTbody) {
      if (alerts.length) {
        alertsTbody.innerHTML = alerts.slice(0, 25).map(a => {
          const dt = String(a.alert_type || a.detection_type || 'AML').toUpperCase();
          const dtCls = dt === 'FRAUD' ? 'fraud' : 'aml';
          const prio = String(a.priority || 'MEDIUM').toUpperCase();
          const pCls = prio === 'CRITICAL' ? 'critical' : prio === 'HIGH' ? 'high' : prio === 'MEDIUM' ? 'medium' : 'low';
          const scoreVal = Number(a.risk_score || 0);
          const pct = scoreVal <= 1 ? scoreVal * 100 : scoreVal;
          return `
            <tr>
              <td class="mono" style="font-size:11px;color:var(--accent)">${escapeHtml(a.alert_id || '—')}</td>
              <td><span class="type-pill ${dtCls}">${escapeHtml(dt)}</span></td>
              <td><span class="priority ${pCls}">${escapeHtml(prio)}</span></td>
              <td style="font-weight:700;color:${pct>=80?'var(--red)':pct>=60?'var(--amber)':'var(--text-primary)'}">${pct.toFixed(1)}%</td>
              <td>${escapeHtml(a.synthetic_pattern || a.reason || 'Anomali Transaksi')}</td>
              <td>${rupiah(a.amount_idr || 0)}</td>
              <td><span class="status ${statusClass(a.status)}">${escapeHtml(a.status || 'OPEN')}</span></td>
            </tr>
          `;
        }).join('');
      } else {
        alertsTbody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:16px;color:var(--muted)">Tidak ada alert tercatat dalam konteks filter ini.</td></tr>';
      }
    }

    // TRANSACTION PATTERN BAR CHART (Adaptive from real transactions)
    renderTransactionPatternChart(pattern);

    // Normal vs Suspicious Composition
    const normSuspMeter = $('#acctNormalSuspMeter');
    if (normSuspMeter) {
      const normCnt = pattern.normal_count || 0;
      const suspCnt = pattern.suspicious_count || 0;
      const totalCnt = Math.max(1, normCnt + suspCnt);
      normSuspMeter.innerHTML = `
        <div style="display:flex;justify-content:space-between"><span>Normal:</span><strong>${normCnt} tx (${((normCnt/totalCnt)*100).toFixed(1)}%)</strong></div>
        <div style="height:6px;background:var(--bg-secondary);border-radius:4px;overflow:hidden"><div style="height:100%;width:${(normCnt/totalCnt)*100}%;background:var(--green)"></div></div>
        <div style="display:flex;justify-content:space-between;margin-top:4px"><span style="color:var(--red)">Suspicious Alerts:</span><strong style="color:var(--red)">${suspCnt} (${((suspCnt/totalCnt)*100).toFixed(1)}%)</strong></div>
        <div style="height:6px;background:var(--bg-secondary);border-radius:4px;overflow:hidden"><div style="height:100%;width:${(suspCnt/totalCnt)*100}%;background:var(--red)"></div></div>
      `;
    }

    // Channels list
    const chanEl = $('#acctChannelsList');
    if (chanEl) {
      const channels = pattern.channels || {};
      const chKeys = Object.keys(channels);
      chanEl.innerHTML = chKeys.length
        ? chKeys.map(ch => `<span class="tag gray" style="font-size:10px">${escapeHtml(ch)} (${channels[ch]})</span>`).join('')
        : '<span class="tag gray" style="font-size:10px">ONLINE (100%)</span>';
    }

    // INVESTIGATION TIMELINE
    const timelineEl = $('#invTimelineList');
    if (timelineEl) {
      const tlItems = [];
      if (alerts.length) {
        const latestA = alerts[0];
        tlItems.push({
          title: `Alert ${latestA.alert_id} (${latestA.alert_type || latestA.detection_type}) Terpicu`,
          desc: latestA.reason || latestA.synthetic_pattern || 'Indikasi anomali oleh ML Engine',
          time: latestA.created_at || 'Terbaru'
        });
      }
      if (txList.length) {
        const latestTx = txList[0];
        tlItems.push({
          title: `Aktivitas Transaksi ${latestTx.transaction_id} (${latestTx.direction || 'OUT'})`,
          desc: `${rupiah(latestTx.amount_idr || 0)} melalui ${latestTx.channel || 'ONLINE'} · Prediksi: ${latestTx.prediction || 'NORMAL'}`,
          time: latestTx.value_datetime_utc || 'Terbaru'
        });
      }
      if (existingCases.length) {
        const latestCase = existingCases[0];
        tlItems.push({
          title: `Case ${latestCase.case_id} (${latestCase.status})`,
          desc: `Tipe Deteksi: ${latestCase.detection_type || latestCase.case_type || 'AML'} · Assignee: ${latestCase.assignee || 'Unassigned'}`,
          time: latestCase.updated_at || latestCase.created_at || '—'
        });
      }
      timelineEl.innerHTML = tlItems.length
        ? tlItems.map(item => `<li><div><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.desc)}</span></div><small>${escapeHtml(item.time)}</small></li>`).join('')
        : '<li><div><strong>Menunggu aktivitas investigasi</strong><span>Belum ada riwayat event tambahan.</span></div><small>—</small></li>';
    }

    // RISK ASSESSMENT SIDEBAR
    const maxScoreNum = Number(acct.risk_score) || 0;
    const riskCircle = $('#invRiskCircle');
    if (riskCircle) riskCircle.textContent = `${Math.round(maxScoreNum)}%`;
    const riskHeadline = $('#invRiskHeadline');
    if (riskHeadline) riskHeadline.textContent = `Risk Level: ${acct.risk_level || 'LOW'} (${maxScoreNum.toFixed(1)}%)`;
    const riskPrioSub = $('#invRiskPrioritySub');
    if (riskPrioSub) riskPrioSub.textContent = riskMgmt.priority || 'Prioritas Investigasi';
    const handlingTag = $('#invHandlingStatusTag');
    if (handlingTag) {
      handlingTag.textContent = riskMgmt.handling_status || 'Under Review';
      handlingTag.className = `tag ${maxScoreNum >= 80 ? 'red' : maxScoreNum >= 50 ? 'amber' : 'green'}`;
    }

    const factorMeters = $('#invFactorMeters');
    if (factorMeters) {
      const suspRatio = Math.min(100, Math.round(((acct.total_alerts || 0) / Math.max(1, acct.total_transactions || 1)) * 100));
      const amtRatio = acct.total_amount > 0 ? Math.min(100, Math.round(((acct.total_suspicious_amount || 0) / acct.total_amount) * 100)) : 0;
      const corrBoost = (hasFraud && hasAml) ? 95 : Math.round(maxScoreNum * 0.85);
      const factors = [
        { label: 'Skor Risiko Tertinggi Model ML', val: Math.round(maxScoreNum), cls: maxScoreNum >= 80 ? 'red' : maxScoreNum >= 50 ? 'amber' : 'green' },
        { label: 'Eksposur Nominal Mencurigakan', val: amtRatio, cls: amtRatio >= 60 ? 'red' : amtRatio >= 30 ? 'amber' : 'green' },
        { label: 'Kepadatan Alert per Transaksi', val: suspRatio, cls: suspRatio >= 50 ? 'red' : suspRatio >= 20 ? 'amber' : 'green' },
        { label: (hasFraud && hasAml) ? 'Korelasi Lintas Pipeline (Fraud + AML)' : 'Konsistensi Indikator Pipeline', val: corrBoost, cls: corrBoost >= 80 ? 'red' : 'amber' }
      ];
      factorMeters.innerHTML = factors.map(f => `
        <div class="factor-row">
          <header><span>${escapeHtml(f.label)}</span><strong>${f.val}%</strong></header>
          <div class="meter ${f.cls}"><span style="width:${f.val}%"></span></div>
        </div>
      `).join('');
    }

    // RECOMMENDATIONS & RISK MANAGEMENT
    const recList = $('#acctRecommendationsList');
    if (recList) {
      recList.innerHTML = recommendations.length
        ? recommendations.map(r => `
            <div style="background:var(--bg-secondary);border-left:3px solid ${r.type==='CRITICAL'?'var(--red)':r.type==='WARNING'?'var(--amber)':'var(--accent)'};padding:10px 12px;border-radius:2px">
              <strong style="color:var(--text-primary);font-size:11px">${escapeHtml(r.title)}</strong>
              <p style="margin:4px 0 0;font-size:11px;color:var(--text-secondary)">${escapeHtml(r.action)}</p>
              ${r.warning ? `<small style="display:block;margin-top:4px;font-size:10px;color:${r.type==='CRITICAL'?'var(--red)':'var(--amber)'}">[Perhatian] ${escapeHtml(r.warning)}</small>` : ''}
            </div>
          `).join('')
        : '<div style="color:var(--muted);font-size:11px">Belum ada rekomendasi khusus untuk akun ini.</div>';
    }

    const riskBody = $('#acctRiskMgmtBody');
    if (riskBody) {
      const drivers = riskMgmt.risk_drivers || [];
      riskBody.innerHTML = `
        <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border-hairline);padding-bottom:6px">
          <span style="color:var(--text-muted)">Status Penanganan:</span>
          <span class="status ${statusClass(riskMgmt.handling_status || 'Under Review')}">${escapeHtml(riskMgmt.handling_status || 'Under Review')}</span>
        </div>
        <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border-hairline);padding-bottom:6px">
          <span style="color:var(--text-muted)">Prioritas Tindak Lanjut:</span>
          <strong style="color:var(--amber)">${escapeHtml(riskMgmt.priority || 'P1 - Critical')}</strong>
        </div>
        <div style="border-bottom:1px solid var(--border-hairline);padding-bottom:6px">
          <span style="color:var(--text-muted)">Faktor Risiko Utama:</span>
          <ul style="margin:4px 0 0;padding-left:16px;color:var(--text-primary)">
            ${drivers.map(d => `<li style="margin-bottom:2px">${escapeHtml(d)}</li>`).join('')}
          </ul>
        </div>
        <div>
          <span style="color:var(--text-muted)">Langkah Investigasi Berikutnya:</span>
          <div style="margin-top:3px;font-weight:600;color:var(--accent)">${escapeHtml(riskMgmt.next_action || 'Eskalasi ke Analis Senior')}</div>
        </div>
      `;
    }

    // TAB 2: RISK FACTORS FULL PANEL
    const factorsFullPanel = $('#invFactorsFullPanel');
    if (factorsFullPanel) {
      const distinctReasons = [];
      const seenR = new Set();
      alerts.forEach(a => {
        const txt = (a.reason || a.synthetic_pattern || '').trim();
        if (txt && !seenR.has(txt)) {
          seenR.add(txt);
          distinctReasons.push({ reason: txt, type: a.alert_type || a.detection_type, score: a.risk_score, pattern: a.synthetic_pattern });
        }
      });
      factorsFullPanel.innerHTML = distinctReasons.length
        ? distinctReasons.map(r => `
            <div style="padding:12px;background:var(--bg-secondary);border:1px solid var(--border-hairline);border-radius:3px;display:flex;justify-content:space-between;align-items:center;gap:12px">
              <div>
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
                  <span class="type-pill ${String(r.type).toUpperCase()==='FRAUD'?'fraud':'aml'}">${escapeHtml(r.type || 'AML')}</span>
                  <strong>${escapeHtml(r.pattern || 'Anomaly Factor')}</strong>
                </div>
                <div style="font-size:12px;color:var(--text-secondary)">${escapeHtml(r.reason)}</div>
              </div>
              <strong style="font-size:15px;color:var(--red)">${((Number(r.score)||0)<=1?(Number(r.score)||0)*100:(Number(r.score)||0)).toFixed(1)}%</strong>
            </div>
          `).join('')
        : '<div style="color:var(--muted);padding:12px">Tidak ada atribusi faktor tambahan di atas ambang normal.</div>';
    }

    // TAB 3: RELATED TRANSACTIONS TABLE
    const txBody = $('#acctRelatedTxBody');
    if (txBody) {
      if (txList.length) {
        txBody.innerHTML = txList.map(t => `
          <tr>
            <td class="mono" style="color:var(--accent)">${escapeHtml(t.transaction_id || '—')}</td>
            <td class="muted">${escapeHtml(t.value_datetime_utc || '—')}</td>
            <td style="text-align:center">
              <span class="tag ${t.direction === 'IN' ? 'cyan' : 'red'}" style="font-size:9px;padding:1px 5px">${escapeHtml(t.direction || '—')}</span>
            </td>
            <td style="text-align:right;font-weight:600">${rupiah(t.amount_idr || 0)}</td>
            <td class="muted">${escapeHtml(t.channel || 'ONLINE')}</td>
            <td>${escapeHtml(t.transaction_type || t.synthetic_pattern || 'Transfer')}</td>
            <td style="text-align:center">
              <span class="tag ${t.prediction === 'SUSPICIOUS' ? 'red' : 'green'}" style="font-size:9px;padding:1px 5px">${escapeHtml(t.prediction || 'NORMAL')}</span>
            </td>
            <td style="text-align:center;font-weight:700;color:${Number(t.risk_score)>=70?'var(--red)':Number(t.risk_score)>=40?'var(--amber)':'var(--green)'}">${Number(t.risk_score || 0).toFixed(0)}</td>
            <td style="text-align:center">
              <span class="status ${statusClass(t.status_from_source || 'COMPLETED')}" style="font-size:9px">${escapeHtml(t.status_from_source || 'COMPLETED')}</span>
            </td>
          </tr>
        `).join('');
      } else {
        txBody.innerHTML = '<tr><td colspan="9" style="text-align:center;padding:16px;color:var(--muted)">Belum ada riwayat transaksi pada batch ini.</td></tr>';
      }
    }

    // TAB 4: SUBJECT PROFILE & KYC
    const kycBadge = $('#invSubjectKycBadge');
    if (kycBadge) kycBadge.textContent = `KYC: ${acct.kyc_status || 'VERIFIED'}`;
    const subjGrid = $('#invSubjectProfileGrid');
    if (subjGrid) {
      const kycComp = acct.kyc_completeness_score !== null && acct.kyc_completeness_score !== undefined
        ? `${Number(acct.kyc_completeness_score).toFixed(1)}%` : '—';
      const fields = [
        ['Customer ID', acct.customer_id || '—'],
        ['Nama Lengkap Nasabah', acct.customer_name || '—'],
        ['Tipe Akun / Pemilik', `${acct.account_type || '—'} (${acct.owner_type || 'individu'})`],
        ['Status KYC & Skor Kelengkapan', `${acct.kyc_status || 'VERIFIED'} (${kycComp})`],
        ['Kewarganegaraan', acct.nationality || 'ID'],
        ['Pekerjaan / Sektor', acct.occupation || '—'],
        ['Rentang Pendapatan', acct.income_band || '—'],
        ['Saldo Snapshot', rupiah(acct.balance_snapshot || 0)],
        ['Tanggal Pembukaan', acct.opened_date || '—'],
        ['Status Risiko Customer', acct.customer_risk || 'ACTIVE']
      ];
      subjGrid.innerHTML = fields.map(([k, v]) => `
        <div class="summary-item">
          <small style="display:block;font-size:10px;color:var(--text-muted);text-transform:uppercase">${escapeHtml(k)}</small>
          <strong style="font-size:13px;color:var(--text-primary)">${escapeHtml(v)}</strong>
        </div>
      `).join('');
    }

    // TAB 5: DETECTION LOGIC
    const rulePanel = $('#invDetectionLogicPanel');
    if (rulePanel) {
      const logicCards = [];
      if (hasFraud) {
        const fDet = cross.fraud || {};
        logicCards.push(`
          <div style="padding:14px;background:var(--bg-secondary);border:1px solid var(--red-border);border-radius:4px">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
              <strong style="color:var(--red)">Fraud Isolation Forest Pipeline</strong>
              <span class="tag red">${fDet.total_alerts || 0} Alerts</span>
            </div>
            <p style="margin:0 0 6px;font-size:12px;color:var(--text-secondary)">Unsupervised anomaly scoring pada fitur velocity transaksi, lonjakan nominal deviasi historis, channel digital, dan pola anomali perangkat.</p>
            <div style="font-size:11px"><strong>Pola Teridentifikasi:</strong> ${escapeHtml((fDet.patterns || []).join(', ') || 'Anomali Perilaku Transaksi')}</div>
          </div>
        `);
      }
      if (hasAml) {
        const aDet = cross.aml || {};
        logicCards.push(`
          <div style="padding:14px;background:var(--bg-secondary);border:1px solid var(--border-active);border-radius:4px">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
              <strong style="color:var(--accent)">AML Typology &amp; Risk Pipeline</strong>
              <span class="tag cyan">${aDet.total_alerts || 0} Alerts</span>
            </div>
            <p style="margin:0 0 6px;font-size:12px;color:var(--text-secondary)">Deteksi skema pencucian uang mencakup structuring, smurfing, layering lintas rekening/jurisdiksi, dan akumulasi volume mendekati ambang pelaporan PPATK.</p>
            <div style="font-size:11px"><strong>Tipologi Teridentifikasi:</strong> ${escapeHtml((aDet.patterns || []).join(', ') || 'Indikasi AML')}</div>
          </div>
        `);
      }
      rulePanel.innerHTML = logicCards.length
        ? logicCards.join('')
        : '<div style="color:var(--muted)">Belum ada rule pipeline yang terpicu.</div>';
    }

    if (loadingEl) loadingEl.style.display = 'none';
    if (contentEl) contentEl.style.display = 'flex';
  } catch (err) {
    console.error('Failed to load account investigation:', err);
    if (loadingEl) {
      loadingEl.innerHTML = `<div style="color:var(--red);padding:20px">⚠️ Gagal memuat data akun: ${escapeHtml(err.message || String(err))}</div>`;
    }
  }
}

async function createCaseForCurrentAccount() {
  if (!activeInvestigationState || !activeInvestigationState.accountId) return;
  const { accountId, uploadBatchId, data } = activeInvestigationState;

  if (data && data.active_case && data.active_case.case_id) {
    if (canAccessCases()) {
      switchInvestigationTab('case');
    }
    if (typeof toast === 'function') {
      toast(`Akun ${accountId} sudah memiliki Case aktif: ${data.active_case.case_id}`, 'info');
    }
    return;
  }

  const createBtn = $('#createCaseFromInvestigationBtn');
  const tabCreateBtn = $('#invCreateCaseTabBtn');
  if (createBtn) {
    createBtn.disabled = true;
    createBtn.textContent = 'Membuat Case...';
  }
  if (tabCreateBtn) tabCreateBtn.disabled = true;

  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json', 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/cases', {
      method: 'POST',
      headers,
      body: JSON.stringify({
        account_id: accountId,
        upload_id: uploadBatchId && uploadBatchId !== 'ALL' ? uploadBatchId : ''
      })
    });
    const result = await res.json();

    if (res.status === 409 && result.duplicate && result.case_id) {
      const existing = { case_id: result.case_id, status: result.status || 'OPEN' };
      activeInvestigationState.data.active_case = existing;
      renderCaseActionHeader(existing);
      if (canAccessCases()) {
        switchInvestigationTab('case');
      }
      if (typeof toast === 'function') toast(result.error || `Case aktif sudah ada: ${result.case_id}`, 'info');
      return;
    }

    if (!res.ok || !result.ok) {
      throw new Error(result.error || `HTTP ${res.status}`);
    }

    const newCase = result.case || { case_id: result.case_id, status: 'OPEN' };
    activeInvestigationState.data.active_case = newCase;
    activeInvestigationState.data.existing_cases = [newCase, ...(activeInvestigationState.data.existing_cases || [])];

    renderCaseActionHeader(newCase);
    renderCaseHistoryTable(activeInvestigationState.data.existing_cases);
    if (window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.syncWorkspaceBadges === 'function') {
      window.FCIP_GLOBAL.syncWorkspaceBadges();
    }
    if (typeof toast === 'function') {
      toast(`Case ${newCase.case_id} (${newCase.detection_type || 'AML'}) berhasil dibuat & disimpan ke MariaDB!`, 'ok');
    }
  } catch (err) {
    console.error('Create case error:', err);
    if (typeof toast === 'function') toast(`Gagal membuat Case: ${err.message}`, 'err');
    if (createBtn) {
      createBtn.disabled = false;
      createBtn.textContent = '+ Create Case';
    }
    if (tabCreateBtn) tabCreateBtn.disabled = false;
  }
}

function backToAlertQueue(skipHistory = false) {
  const listSection = $('#alertQueueListSection');
  const invView = $('#accountInvestigationView');
  if (invView) invView.style.display = 'none';
  if (listSection) listSection.style.display = 'block';
  activeInvestigationState = null;

  if (!skipHistory && window.history && window.history.replaceState) {
    const restoredSearch = preInvestigationSearch !== null ? preInvestigationSearch : '';
    window.history.replaceState({}, '', window.location.pathname + restoredSearch);
  }
  preInvestigationSearch = null;
}

window.openAccountInvestigation = openAccountInvestigation;
window.openAccountDetailModal = openAccountInvestigation;
window.backToAlertQueue = backToAlertQueue;
window.closeAccountDetailModal = backToAlertQueue;
window.loadAlertsFromApi = loadAlertsFromApi;

window.onAuthSuccess = function() {
  loadAlertsFromApi();
};
window.addEventListener('fcip:auth-success', () => {
  loadAlertsFromApi();
});

})();

