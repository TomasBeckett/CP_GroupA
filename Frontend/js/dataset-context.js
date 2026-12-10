/**
 * FCIP Dual Dataset Selector & Context Manager
 * Maintains independent active upload batch selection for Fraud and AML across pages.
 */
'use strict';

const FCIP_DATASET = (function() {
  const STORAGE_KEY_FRAUD_ID = 'fcip_active_fraud_upload_id';
  const STORAGE_KEY_AML_ID = 'fcip_active_aml_upload_id';
  const STORAGE_KEY_LAST_USER = 'fcip_last_logged_in_user';

  // Legacy fallback key
  const STORAGE_KEY_LEGACY = 'fcip_active_upload_id';

  let fraudDatasets = [];
  let amlDatasets = [];
  let activeFraudDataset = null;
  let activeAmlDataset = null;
  let onChangeCallback = null;

  function getCurrentUserId() {
    try {
      const uStr = localStorage.getItem('fcip_user') || sessionStorage.getItem('fcip_user');
      if (uStr) {
        const u = JSON.parse(uStr);
        return String(u.user_id || u.sub || u.email || '');
      }
    } catch(e) {}
    return '';
  }

  function getStoredFraudId() {
    return localStorage.getItem(STORAGE_KEY_FRAUD_ID) || sessionStorage.getItem(STORAGE_KEY_FRAUD_ID) || '';
  }

  function getStoredAmlId() {
    return localStorage.getItem(STORAGE_KEY_AML_ID) || sessionStorage.getItem(STORAGE_KEY_AML_ID) || '';
  }

  function saveStoredFraudId(id) {
    if (!id) return;
    try {
      localStorage.setItem(STORAGE_KEY_FRAUD_ID, id);
      sessionStorage.setItem(STORAGE_KEY_FRAUD_ID, id);
      // Update legacy key if fraud was active
      localStorage.setItem(STORAGE_KEY_LEGACY, id);
    } catch(e) {}
  }

  function saveStoredAmlId(id) {
    if (!id) return;
    try {
      localStorage.setItem(STORAGE_KEY_AML_ID, id);
      sessionStorage.setItem(STORAGE_KEY_AML_ID, id);
    } catch(e) {}
  }

  function formatTime(str) {
    if (!str) return '—';
    try {
      const d = new Date(str);
      return isNaN(d.getTime()) ? str : d.toLocaleString('id-ID', {
        dateStyle: 'medium',
        timeStyle: 'short'
      });
    } catch(e) {
      return str;
    }
  }

  async function fetchRecentDatasets() {
    try {
      const res = await API.getJson('/api/datasets/recent');
      if (res && res.ok) {
        fraudDatasets = Array.isArray(res.fraud_datasets) ? res.fraud_datasets : [];
        amlDatasets = Array.isArray(res.aml_datasets) ? res.aml_datasets : [];
        return {
          fraudDatasets,
          amlDatasets,
          defaultFraudId: res.default_fraud_upload_id,
          defaultAmlId: res.default_aml_upload_id,
          allDatasets: res.datasets || []
        };
      }
    } catch(err) {
      console.warn('Failed to fetch recent datasets:', err);
    }
    return { fraudDatasets: [], amlDatasets: [], defaultFraudId: null, defaultAmlId: null, allDatasets: [] };
  }

  function resolveActive(list, storedId, defaultId) {
    if (!list || !list.length) return null;
    if (storedId) {
      const match = list.find(d => d.upload_id === storedId && d.selectable);
      if (match) return match;
    }
    if (defaultId) {
      const matchDefault = list.find(d => d.upload_id === defaultId && d.selectable);
      if (matchDefault) return matchDefault;
    }
    const firstSelectable = list.find(d => d.selectable);
    if (firstSelectable) return firstSelectable;
    return list[0] || null;
  }

  function checkUserSessionChange() {
    const curUser = getCurrentUserId();
    const lastUser = localStorage.getItem(STORAGE_KEY_LAST_USER) || '';
    if (curUser && curUser !== lastUser) {
      // New user logged in! Reset active dataset choices so defaults (latest user batch) take effect
      localStorage.removeItem(STORAGE_KEY_FRAUD_ID);
      sessionStorage.removeItem(STORAGE_KEY_FRAUD_ID);
      localStorage.removeItem(STORAGE_KEY_AML_ID);
      sessionStorage.removeItem(STORAGE_KEY_AML_ID);
      localStorage.removeItem(STORAGE_KEY_LEGACY);
      localStorage.setItem(STORAGE_KEY_LAST_USER, curUser);
    }
  }

  function canCloseDataset() {
    let role = '';
    if (window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.getCurrentRoleKey === 'function') {
      role = String(window.FCIP_GLOBAL.getCurrentRoleKey() || '').trim().toLowerCase();
    } else {
      role = String(document.documentElement.getAttribute('data-fcip-role') || '').trim().toLowerCase();
    }
    return role === 'admin' || role === 'supervisor';
  }

  function renderDualSelectorWidget(container) {
    if (!container) return;

    const allowCloseDataset = canCloseDataset();

    // Build Fraud options
    const fraudOptions = fraudDatasets.map(item => {
      const isSel = activeFraudDataset && activeFraudDataset.upload_id === item.upload_id ? 'selected' : '';
      const isDis = !item.selectable ? 'disabled' : '';
      const statusSuffix = item.selectable ? '' : ` (${item.processing_status})`;
      const badgeSuffix = item.is_latest ? ' [LATEST]' : item.is_new ? ' [NEW]' : '';
      return `<option value="${escapeHtml(item.upload_id)}" ${isSel} ${isDis}>${escapeHtml(item.dataset_name || item.upload_id)} · ${item.total_rows || 0} tx${statusSuffix}${badgeSuffix}</option>`;
    }).join('');

    // Build AML options
    const amlOptions = amlDatasets.map(item => {
      const isSel = activeAmlDataset && activeAmlDataset.upload_id === item.upload_id ? 'selected' : '';
      const isDis = !item.selectable ? 'disabled' : '';
      const statusSuffix = item.selectable ? '' : ` (${item.processing_status})`;
      const badgeSuffix = item.is_latest ? ' [LATEST]' : item.is_new ? ' [NEW]' : '';
      return `<option value="${escapeHtml(item.upload_id)}" ${isSel} ${isDis}>${escapeHtml(item.dataset_name || item.upload_id)} · ${item.total_rows || 0} tx${statusSuffix}${badgeSuffix}</option>`;
    }).join('');

    const hasFraud = fraudDatasets.length > 0 && activeFraudDataset;
    const hasAml = amlDatasets.length > 0 && activeAmlDataset;
    const canOpenOperations = window.FCIP_GLOBAL && typeof window.FCIP_GLOBAL.canAccessView === 'function'
      ? window.FCIP_GLOBAL.canAccessView('operations')
      : true;

    // Fraud Card HTML
    const fraudCardHtml = `
      <div class="dual-selector-card fraud-card">
        <div class="dual-card-header">
          <div class="dual-card-title-group">
            <span class="dual-card-icon">🛡️</span>
            <span class="dual-card-title">Fraud Dataset Selector</span>
          </div>
          <div class="dual-card-badge-row">
            ${hasFraud && activeFraudDataset.is_latest ? '<span class="badge badge-latest">LATEST</span>' : ''}
            ${hasFraud && activeFraudDataset.is_new ? '<span class="badge badge-new">NEW</span>' : ''}
            <span class="gds-status-pill ${hasFraud ? (activeFraudDataset.processing_status || 'completed').toLowerCase() : 'failed'}">
              ${hasFraud ? (activeFraudDataset.processing_status === 'COMPLETED' ? '● COMPLETED' : activeFraudDataset.processing_status) : 'EMPTY'}
            </span>
          </div>
        </div>

        ${hasFraud ? `
          <div>
            <div class="dual-select-label">
              <span>Pilih Fraud Dataset Aktif</span>
              <small style="color:var(--red);font-size:9px">Urutkan terbaru</small>
            </div>
            <select class="dual-select" id="fraudDatasetSelect">
              ${fraudOptions}
            </select>
          </div>

          <div class="dual-meta-grid">
            <div class="dual-meta-item">
              <span class="dual-meta-label">Upload ID</span>
              <span class="dual-meta-val code" title="${escapeHtml(activeFraudDataset.upload_id)}">${escapeHtml(activeFraudDataset.upload_id)}</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Tanggal Upload</span>
              <span class="dual-meta-val">${escapeHtml(activeFraudDataset.upload_date || activeFraudDataset.uploaded_at || '—')}</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Jumlah File</span>
              <span class="dual-meta-val">${activeFraudDataset.file_count || 5} file</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Total Transaksi</span>
              <span class="dual-meta-val">${new Intl.NumberFormat('id-ID').format(activeFraudDataset.total_rows || 0)} tx</span>
            </div>
          </div>
          ${allowCloseDataset ? `
          <div style="margin-top:8px;text-align:right">
            <button type="button" class="btn ghost small" data-roles="admin,supervisor" style="color:var(--red);border:1px solid var(--red-border);font-size:10px;padding:3px 8px" onclick="FCIP_DATASET.closeActiveDataset('FRAUD')">⎋ Tutup Dataset</button>
          </div>` : ''}
        ` : `
          <div class="dual-selector-empty">
            <span style="font-size:22px">📂</span>
            <div>Belum ada Fraud Dataset yang diproses untuk akun Anda.</div>
            ${canOpenOperations ? '<a href="/operations" class="btn secondary small">Unggah Fraud Dataset di Data Operations ↗</a>' : ''}
          </div>
        `}
      </div>
    `;

    // AML Card HTML
    const amlCardHtml = `
      <div class="dual-selector-card aml-card">
        <div class="dual-card-header">
          <div class="dual-card-title-group">
            <span class="dual-card-icon">⚖️</span>
            <span class="dual-card-title">AML Dataset Selector</span>
          </div>
          <div class="dual-card-badge-row">
            ${hasAml && activeAmlDataset.is_latest ? '<span class="badge badge-latest">LATEST</span>' : ''}
            ${hasAml && activeAmlDataset.is_new ? '<span class="badge badge-new">NEW</span>' : ''}
            <span class="gds-status-pill ${hasAml ? (activeAmlDataset.processing_status || 'completed').toLowerCase() : 'failed'}">
              ${hasAml ? (activeAmlDataset.processing_status === 'COMPLETED' ? '● COMPLETED' : activeAmlDataset.processing_status) : 'EMPTY'}
            </span>
          </div>
        </div>

        ${hasAml ? `
          <div>
            <div class="dual-select-label">
              <span>Pilih AML Dataset Aktif</span>
              <small style="color:var(--accent);font-size:9px">Urutkan terbaru</small>
            </div>
            <select class="dual-select" id="amlDatasetSelect">
              ${amlOptions}
            </select>
          </div>

          <div class="dual-meta-grid">
            <div class="dual-meta-item">
              <span class="dual-meta-label">Upload ID</span>
              <span class="dual-meta-val code" title="${escapeHtml(activeAmlDataset.upload_id)}">${escapeHtml(activeAmlDataset.upload_id)}</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Tanggal Upload</span>
              <span class="dual-meta-val">${escapeHtml(activeAmlDataset.upload_date || activeAmlDataset.uploaded_at || '—')}</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Jumlah File</span>
              <span class="dual-meta-val">${activeAmlDataset.file_count || 1} file</span>
            </div>
            <div class="dual-meta-item">
              <span class="dual-meta-label">Total Transaksi</span>
              <span class="dual-meta-val">${new Intl.NumberFormat('id-ID').format(activeAmlDataset.total_rows || 0)} tx</span>
            </div>
          </div>
          ${allowCloseDataset ? `
          <div style="margin-top:8px;text-align:right">
            <button type="button" class="btn ghost small" data-roles="admin,supervisor" style="color:var(--red);border:1px solid var(--red-border);font-size:10px;padding:3px 8px" onclick="FCIP_DATASET.closeActiveDataset('AML')">⎋ Tutup Dataset</button>
          </div>` : ''}
        ` : `
          <div class="dual-selector-empty">
            <span style="font-size:22px">📂</span>
            <div>Belum ada AML Dataset yang diproses untuk akun Anda.</div>
            ${canOpenOperations ? '<a href="/operations" class="btn secondary small">Unggah AML Dataset di Data Operations ↗</a>' : ''}
          </div>
        `}
      </div>
    `;

    container.innerHTML = `
      <div class="dual-dataset-selector-container">
        <div class="dual-dataset-selector-grid">
          ${fraudCardHtml}
          ${amlCardHtml}
        </div>
      </div>
    `;

    // Event listeners
    const fraudSel = container.querySelector('#fraudDatasetSelect');
    if (fraudSel) {
      fraudSel.onchange = (e) => {
        const targetId = e.target.value;
        const target = fraudDatasets.find(d => d.upload_id === targetId && d.selectable);
        if (target) {
          activeFraudDataset = target;
          saveStoredFraudId(target.upload_id);
          renderDualSelectorWidget(container);
          if (typeof toast === 'function') {
            toast(`Fraud Dataset aktif: ${target.dataset_name || target.upload_id}`, 'ok');
          }
          window.dispatchEvent(new CustomEvent('fcip:fraud-dataset-changed', { detail: target }));
          if (typeof onChangeCallback === 'function') {
            onChangeCallback({ category: 'FRAUD', dataset: target });
          }
        }
      };
    }

    const amlSel = container.querySelector('#amlDatasetSelect');
    if (amlSel) {
      amlSel.onchange = (e) => {
        const targetId = e.target.value;
        const target = amlDatasets.find(d => d.upload_id === targetId && d.selectable);
        if (target) {
          activeAmlDataset = target;
          saveStoredAmlId(target.upload_id);
          renderDualSelectorWidget(container);
          if (typeof toast === 'function') {
            toast(`AML Dataset aktif: ${target.dataset_name || target.upload_id}`, 'ok');
          }
          window.dispatchEvent(new CustomEvent('fcip:aml-dataset-changed', { detail: target }));
          if (typeof onChangeCallback === 'function') {
            onChangeCallback({ category: 'AML', dataset: target });
          }
        }
      };
    }
  }

  function parseAlertSelectorValue(val) {
    const raw = String(val || '').trim();
    if (!raw || raw === 'ALL') {
      return { upload_id: 'ALL', dataset_type: '' };
    }
    if (raw.includes('::')) {
      const idx = raw.indexOf('::');
      return {
        dataset_type: raw.slice(0, idx).toUpperCase(),
        upload_id: raw.slice(idx + 2)
      };
    }
    return { upload_id: raw, dataset_type: '' };
  }

  function renderSingleSelectorWidget(container, onSelect) {
    if (!container) return;

    // Show ALL active COMPLETED datasets (not truncated to 5)
    const completedFraud = fraudDatasets.filter(d => d.processing_status === 'COMPLETED');
    const completedAml = amlDatasets.filter(d => d.processing_status === 'COMPLETED');

    const urlParams = new URLSearchParams(window.location.search);
    const urlUploadId = (urlParams.get('upload_id') || '').trim();
    const urlType = (urlParams.get('type') || '').trim().toUpperCase();

    let initialSelectedId = 'ALL';
    let initialType = '';
    let initialRows = '—';
    let initialDate = '—';

    // Build Fraud options with composite value to avoid DUAL batch collision
    const fraudOptions = completedFraud.map(item => {
      let isSel = '';
      const shouldSelectFraud = urlUploadId && item.upload_id === urlUploadId && (urlType === 'FRAUD' || (!urlType && !completedAml.some(a => a.upload_id === urlUploadId)));
      if (shouldSelectFraud) {
        isSel = 'selected';
        initialSelectedId = item.upload_id;
        initialType = 'FRAUD';
        initialRows = item.total_rows || 0;
        initialDate = item.upload_date || '—';
      }
      const isLatest = item.is_latest ? ' [LATEST]' : '';
      const isNew = item.is_new ? ' [NEW]' : '';
      const optVal = `FRAUD::${item.upload_id}`;
      return `<option value="${escapeHtml(optVal)}" data-upload-id="${escapeHtml(item.upload_id)}" data-type="FRAUD" data-rows="${item.total_rows || 0}" data-date="${escapeHtml(item.upload_date || '')}" ${isSel}>${escapeHtml(item.dataset_name || item.upload_id)} · ${item.total_rows || 0} tx (${escapeHtml(item.upload_date || '')})${isLatest}${isNew}</option>`;
    }).join('');

    // Build AML options with composite value to avoid DUAL batch collision
    const amlOptions = completedAml.map(item => {
      let isSel = '';
      const shouldSelectAml = urlUploadId && item.upload_id === urlUploadId && (urlType === 'AML' || (!urlType && initialSelectedId === 'ALL'));
      if (shouldSelectAml) {
        isSel = 'selected';
        initialSelectedId = item.upload_id;
        initialType = 'AML';
        initialRows = item.total_rows || 0;
        initialDate = item.upload_date || '—';
      }
      const isLatest = item.is_latest ? ' [LATEST]' : '';
      const isNew = item.is_new ? ' [NEW]' : '';
      const optVal = `AML::${item.upload_id}`;
      return `<option value="${escapeHtml(optVal)}" data-upload-id="${escapeHtml(item.upload_id)}" data-type="AML" data-rows="${item.total_rows || 0}" data-date="${escapeHtml(item.upload_date || '')}" ${isSel}>${escapeHtml(item.dataset_name || item.upload_id)} · ${item.total_rows || 0} tx (${escapeHtml(item.upload_date || '')})${isLatest}${isNew}</option>`;
    }).join('');

    const isAllSelected = initialSelectedId === 'ALL' ? 'selected' : '';

    container.innerHTML = `
      <div class="single-dataset-selector-card">
        <div class="single-card-header">
          <div class="single-card-title-group">
            <span class="single-card-icon">📁</span>
            <div>
              <div class="single-card-title">Dataset Selector</div>
              <div class="single-card-subtitle">Pilih dataset Fraud atau AML secara spesifik, atau tampilkan seluruh dataset (All Datasets).</div>
            </div>
          </div>
          <div class="single-card-badge-row">
            <span class="gds-status-pill completed" id="singleSelectorStatusPill">
              ${initialSelectedId === 'ALL' ? 'ALL DATASETS' : ('● ' + initialType + ' SELECTED')}
            </span>
          </div>
        </div>

        <div class="single-select-body">
          <div class="single-select-control-row">
            <label for="alertDatasetSelector" class="single-select-label">Pilih Dataset Aktif:</label>
            <select class="single-dataset-select" id="alertDatasetSelector">
              <option value="ALL" data-upload-id="ALL" data-type="" ${isAllSelected}>🌐 All Datasets (Tampilkan Seluruh Dataset)</option>
              <optgroup label="🔴 Fraud Datasets (COMPLETED)">
                ${fraudOptions || '<option disabled>(Belum ada Fraud Dataset COMPLETED)</option>'}
              </optgroup>
              <optgroup label="⚖️ AML Datasets (COMPLETED)">
                ${amlOptions || '<option disabled>(Belum ada AML Dataset COMPLETED)</option>'}
              </optgroup>
            </select>
          </div>

          <div class="single-meta-grid" id="singleDatasetMetaGrid">
            <div class="single-meta-item">
              <span class="single-meta-label">Sumber Dataset</span>
              <span class="single-meta-val" id="singleMetaCategory">
                ${initialSelectedId === 'ALL' ? 'Semua Kategori (Fraud & AML)' : (initialType === 'FRAUD' ? '🔴 Fraud Dataset' : '⚖️ AML Dataset')}
              </span>
            </div>
            <div class="single-meta-item">
              <span class="single-meta-label">Upload ID Terpilih</span>
              <span class="single-meta-val code" id="singleMetaUploadId">
                ${initialSelectedId === 'ALL' ? 'ALL (Semua Batch)' : escapeHtml(initialSelectedId)}
              </span>
            </div>
            <div class="single-meta-item">
              <span class="single-meta-label">Total Transaksi Batch</span>
              <span class="single-meta-val" id="singleMetaRows">
                ${initialRows !== '—' ? (new Intl.NumberFormat('id-ID').format(initialRows) + ' tx') : '—'}
              </span>
            </div>
            <div class="single-meta-item">
              <span class="single-meta-label">Tanggal Upload</span>
              <span class="single-meta-val" id="singleMetaDate">${escapeHtml(initialDate)}</span>
            </div>
          </div>
        </div>
      </div>
    `;

    const sel = container.querySelector('#alertDatasetSelector');
    if (sel) {
      sel.onchange = (e) => {
        const val = e.target.value;
        const parsed = parseAlertSelectorValue(val);
        const opt = e.target.selectedOptions[0];
        const rawUploadId = (opt && opt.getAttribute('data-upload-id')) || parsed.upload_id;
        const dType = ((opt && opt.getAttribute('data-type')) || parsed.dataset_type || '').toUpperCase();
        const dRows = opt ? (opt.getAttribute('data-rows') || '—') : '—';
        const dDate = opt ? (opt.getAttribute('data-date') || '—') : '—';

        const catEl = container.querySelector('#singleMetaCategory');
        const idEl = container.querySelector('#singleMetaUploadId');
        const rowsEl = container.querySelector('#singleMetaRows');
        const dateEl = container.querySelector('#singleMetaDate');
        const pillEl = container.querySelector('#singleSelectorStatusPill');

        if (rawUploadId === 'ALL' || !rawUploadId) {
          if (catEl) catEl.textContent = 'Semua Kategori (Fraud & AML)';
          if (idEl) idEl.textContent = 'ALL (Semua Batch)';
          if (rowsEl) rowsEl.textContent = '—';
          if (dateEl) dateEl.textContent = '—';
          if (pillEl) { pillEl.textContent = 'ALL DATASETS'; pillEl.className = 'gds-status-pill completed'; }
        } else {
          if (catEl) catEl.textContent = dType === 'FRAUD' ? '🔴 Fraud Dataset' : '⚖️ AML Dataset';
          if (idEl) idEl.textContent = rawUploadId;
          if (rowsEl) rowsEl.textContent = dRows !== '—' ? `${new Intl.NumberFormat('id-ID').format(dRows)} tx` : '—';
          if (dateEl) dateEl.textContent = dDate;
          if (pillEl) { pillEl.textContent = `● ${dType} SELECTED`; pillEl.className = 'gds-status-pill completed'; }
        }

        window.dispatchEvent(new CustomEvent('fcip:alert-dataset-changed', {
          detail: { upload_id: rawUploadId, dataset_type: dType, value: val }
        }));
        if (typeof onSelect === 'function') {
          onSelect({ upload_id: rawUploadId, dataset_type: dType, value: val });
        }
      };
    }
  }

  function renderAppropriateWidget(container) {
    if (!container) return;
    const isDashboard = document.getElementById('view-dashboard') || 
                        document.getElementById('dashUnifiedOverviewGrid') ||
                        window.location.pathname === '/' || 
                        window.location.pathname.startsWith('/dashboard');

    if (isDashboard) {
      renderDualSelectorWidget(container);
    } else {
      renderSingleSelectorWidget(container);
    }
  }

  return {
    async init(callback) {
      onChangeCallback = callback;
      checkUserSessionChange();
      const res = await fetchRecentDatasets();

      const storedFraudId = getStoredFraudId();
      activeFraudDataset = resolveActive(fraudDatasets, storedFraudId, res.defaultFraudId);
      if (activeFraudDataset) saveStoredFraudId(activeFraudDataset.upload_id);

      const storedAmlId = getStoredAmlId();
      activeAmlDataset = resolveActive(amlDatasets, storedAmlId, res.defaultAmlId);
      if (activeAmlDataset) saveStoredAmlId(activeAmlDataset.upload_id);

      const container = document.getElementById('globalDatasetSelectorContainer');
      if (container) {
        renderAppropriateWidget(container);
      }

      return {
        fraudDataset: activeFraudDataset,
        amlDataset: activeAmlDataset
      };
    },

    renderDualSelectorWidget,
    renderSingleSelectorWidget,
    renderAppropriateWidget,
    parseAlertSelectorValue,

    getFraudDatasets() { return fraudDatasets; },
    getAmlDatasets() { return amlDatasets; },

    getActiveFraudDataset() { return activeFraudDataset; },
    getActiveAmlDataset() { return activeAmlDataset; },

    getActiveFraudUploadId() {
      return activeFraudDataset ? activeFraudDataset.upload_id : getStoredFraudId();
    },

    getActiveAmlUploadId() {
      return activeAmlDataset ? activeAmlDataset.upload_id : getStoredAmlId();
    },

    // Backward-compatible getter for Alert Queue or other callers
    getActiveUploadId(category) {
      if (category === 'FRAUD') return this.getActiveFraudUploadId();
      if (category === 'AML') return this.getActiveAmlUploadId();
      return this.getActiveFraudUploadId() || this.getActiveAmlUploadId();
    },

    getActiveDataset(category) {
      if (category === 'FRAUD') return activeFraudDataset;
      if (category === 'AML') return activeAmlDataset;
      return activeFraudDataset || activeAmlDataset;
    },

    setActiveFraudUploadId(uploadId, trigger = true) {
      const match = fraudDatasets.find(d => d.upload_id === uploadId && d.selectable);
      if (match) {
        activeFraudDataset = match;
        saveStoredFraudId(match.upload_id);
      } else {
        saveStoredFraudId(uploadId);
      }
      const container = document.getElementById('globalDatasetSelectorContainer');
      if (container) renderAppropriateWidget(container);
      if (trigger) {
        window.dispatchEvent(new CustomEvent('fcip:fraud-dataset-changed', { detail: match || { upload_id: uploadId } }));
        if (typeof onChangeCallback === 'function') onChangeCallback({ category: 'FRAUD', dataset: match });
      }
    },

    setActiveAmlUploadId(uploadId, trigger = true) {
      const match = amlDatasets.find(d => d.upload_id === uploadId && d.selectable);
      if (match) {
        activeAmlDataset = match;
        saveStoredAmlId(match.upload_id);
      } else {
        saveStoredAmlId(uploadId);
      }
      const container = document.getElementById('globalDatasetSelectorContainer');
      if (container) renderAppropriateWidget(container);
      if (trigger) {
        window.dispatchEvent(new CustomEvent('fcip:aml-dataset-changed', { detail: match || { upload_id: uploadId } }));
        if (typeof onChangeCallback === 'function') onChangeCallback({ category: 'AML', dataset: match });
      }
    },

    async closeActiveDataset(category) {
      if (!canCloseDataset()) {
        const msg = 'Akses ditolak: hanya Admin dan Supervisor yang dapat menutup dataset.';
        if (typeof toast === 'function') toast(msg, 'err');
        else alert(msg);
        return;
      }
      const ds = category === 'FRAUD' ? activeFraudDataset : activeAmlDataset;
      if (!ds || !ds.upload_id) return;
      if (!confirm(`Konfirmasi Penutupan Dataset:\n\nApakah Anda yakin ingin menutup dataset "${ds.dataset_name || ds.upload_id}"?\n\nDataset ini tidak akan muncul di daftar dataset aktif dan jumlah dataset aktif akan otomatis berkurang.\n\nRiwayat dataset, transaksi, dan alert tetap tersimpan aman di database.`)) {
        return;
      }
      try {
        const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const res = await fetch(`/api/datasets/${encodeURIComponent(ds.upload_id)}/close`, {
          method: 'POST',
          headers
        });
        const data = await res.json();
        if (data.ok) {
          if (typeof toast === 'function') toast('Dataset berhasil ditutup.', 'ok');
          else alert('Dataset berhasil ditutup.');
          if (category === 'FRAUD') {
            localStorage.removeItem(STORAGE_KEY_FRAUD_ID);
            sessionStorage.removeItem(STORAGE_KEY_FRAUD_ID);
          } else {
            localStorage.removeItem(STORAGE_KEY_AML_ID);
            sessionStorage.removeItem(STORAGE_KEY_AML_ID);
          }
          await FCIP_DATASET.refresh();
        } else {
          alert(data.error || 'Gagal menutup dataset.');
        }
      } catch(err) {
        alert('Gagal menghubungi server.');
      }
    },

    async refresh() {
      const res = await fetchRecentDatasets();
      const storedFraudId = getStoredFraudId();
      activeFraudDataset = resolveActive(fraudDatasets, storedFraudId, res.defaultFraudId);
      if (activeFraudDataset) saveStoredFraudId(activeFraudDataset.upload_id);

      const storedAmlId = getStoredAmlId();
      activeAmlDataset = resolveActive(amlDatasets, storedAmlId, res.defaultAmlId);
      if (activeAmlDataset) saveStoredAmlId(activeAmlDataset.upload_id);

      const container = document.getElementById('globalDatasetSelectorContainer');
      if (container) {
        renderAppropriateWidget(container);
      }

      if (typeof onChangeCallback === 'function') {
        onChangeCallback({ fraudDataset: activeFraudDataset, amlDataset: activeAmlDataset });
      }
    }
  };
})();

if (typeof window !== 'undefined') {
  window.FCIP_DATASET = FCIP_DATASET;
}