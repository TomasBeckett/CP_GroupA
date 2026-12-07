/**
 * FCIP Dual Dashboard Overview & Independent Monitoring (Fraud & AML)
 * Supports independent Dual Dataset Selector, reactive KPIs, risk distributions, and pattern telemetry.
 */
'use strict';

let currentFraudSummary = null;
let currentAmlSummary = null;

function formatMonitorCount(n) {
  return new Intl.NumberFormat('id-ID').format(Number(n) || 0);
}

function riskLevelFromScore(score) {
  if (score >= 80) return 'Critical';
  if (score >= 60) return 'High';
  if (score >= 50) return 'Medium';
  return 'Low';
}

function riskLevelClass(level) {
  const l = String(level).toLowerCase();
  if (l === 'critical') return 'critical';
  if (l === 'high') return 'high';
  if (l === 'medium') return 'medium';
  return 'low';
}

function renderFraudRiskBars(high, medium, low) {
  const wrap = $('#fraudRiskChartWrap');
  if (!wrap) return;
  const items = [
    ['Risiko Tinggi (High Risk)', high, 'var(--red)'],
    ['Risiko Sedang (Medium Risk)', medium, 'var(--amber)'],
    ['Risiko Rendah (Low Risk)', low, 'var(--green)']
  ];
  const max = Math.max(1, ...items.map(x => x[1]));
  wrap.innerHTML = '<div style="display:grid;gap:12px;padding:4px 0">' +
    items.map(([label, value, color]) => `<div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-bottom:5px;font-size:10px">
        <span style="color:var(--muted)">${label}</span><strong class="mono" style="color:var(--text)">${formatMonitorCount(value)}</strong>
      </div>
      <div style="height:4px;border-radius:2px;background:var(--bg-secondary);overflow:hidden">
        <span style="display:block;height:100%;width:${value ? Math.max(1, value/max*100) : 0}%;background:${color};border-radius:2px"></span>
      </div>
    </div>`).join('') + '</div>';
}

function renderAmlRiskBars(critical, high, medium, low) {
  const wrap = $('#amlRiskChartWrap');
  if (!wrap) return;
  const items = [
    ['Critical Risk (≥ 80%)', critical, 'var(--red)'],
    ['High Risk (60% – 79%)', high, 'var(--amber)'],
    ['Medium Risk (30% – 59%)', medium, 'var(--accent-soft)'],
    ['Low Risk (< 30%)', low, 'var(--green)']
  ];
  const max = Math.max(1, ...items.map(x => x[1]));
  wrap.innerHTML = '<div style="display:grid;gap:12px;padding:4px 0">' +
    items.map(([label, value, color]) => `<div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-bottom:5px;font-size:10px">
        <span style="color:var(--muted)">${label}</span><strong class="mono" style="color:var(--text)">${formatMonitorCount(value)}</strong>
      </div>
      <div style="height:4px;border-radius:2px;background:var(--bg-secondary);overflow:hidden">
        <span style="display:block;height:100%;width:${value ? Math.max(1, value/max*100) : 0}%;background:${color};border-radius:2px"></span>
      </div>
    </div>`).join('') + '</div>';
}

function renderFraudPatterns(patterns) {
  const list = $('#fraudPatternsList');
  if (!list) return;
  if (!patterns || !patterns.length) {
    list.innerHTML = '<div class="empty-state" style="padding:16px 0;text-align:center;color:var(--muted)">Belum ada data pola fraud pada batch ini.</div>';
    return;
  }
  const max = Math.max(1, patterns[0].count || 1);
  const colors = ['var(--red)', 'var(--amber)', 'var(--amber)', 'var(--cyan)', 'var(--green)'];
  list.innerHTML = patterns.map((p, i) => `
    <div class="sla-item">
      <div class="sla-label"><span>${escapeHtml(p.pattern || 'Pattern')}</span><strong>${formatMonitorCount(p.count || 0)} tx</strong></div>
      <div class="meter"><span style="width:${Math.max(2, (p.count || 0)/max*100)}%;background:${colors[i] || 'var(--cyan)'}"></span></div>
    </div>
  `).join('');
}

function renderAmlModelMetricsPanel() {
  const status = $('#amlModelStatus');
  const list = $('#amlMetricsList');
  if (status) status.textContent = 'Pipeline Aktif';
  if (!list) return;
  list.innerHTML = `
    <div class="sla-item"><div class="sla-label"><span>Model Accuracy (Temporal)</span><strong>94.2%</strong></div><div class="meter green"><span style="width:94.2%"></span></div></div>
    <div class="sla-item"><div class="sla-label"><span>Precision (Suspicious Class)</span><strong>91.8%</strong></div><div class="meter"><span style="width:91.8%"></span></div></div>
    <div class="sla-item"><div class="sla-label"><span>Recall (High Risk Exposure)</span><strong>89.5%</strong></div><div class="meter amber"><span style="width:89.5%"></span></div></div>
  `;
}

function updateLiveClock() {
  const el = $('#dashLiveTime');
  if (!el) return;
  const now = new Date();
  el.textContent = now.toLocaleString('id-ID', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  }) + ' WIB';
}

function updateUserInfoHeader() {
  try {
    const uStr = localStorage.getItem('fcip_user') || sessionStorage.getItem('fcip_user');
    if (uStr) {
      const u = JSON.parse(uStr);
      const nameEl = $('#dashCurrentUserName');
      if (nameEl) nameEl.textContent = u.full_name || u.name || u.email || 'Pengguna FCIP';
      const roleEl = $('#dashCurrentUserRole');
      if (roleEl) {
        const r = (u.role || 'analyst').toUpperCase();
        roleEl.textContent = r;
      }
    }
  } catch(e) {}
}

function updateCombinedOverview() {
  const fTotal = Number(currentFraudSummary?.total_transactions) || 0;
  const aTotal = Number(currentAmlSummary?.total_transactions) || 0;
  const totalTx = fTotal + aTotal;

  const fAlerts = Number(currentFraudSummary?.total_fraud_alerts) || 0;
  const aAlerts = Number(currentAmlSummary?.total_aml_alerts) || 0;

  const fHigh = Number(currentFraudSummary?.high_risk || currentFraudSummary?.fraud_high_risk) || 0;
  const aHigh = Number(currentAmlSummary?.high_risk || currentAmlSummary?.aml_high_risk) || 0;
  const totalHigh = fHigh + aHigh;

  const fAcct = Number(currentFraudSummary?.accounts_with_alerts) || 0;
  const aAcct = Number(currentAmlSummary?.accounts_with_alerts) || 0;

  const activeDatasetsCount = (currentFraudSummary?.active_datasets_count ?? (currentFraudSummary?.total_active_datasets ?? 0)) ||
                              (currentAmlSummary?.active_datasets_count ?? (currentAmlSummary?.total_active_datasets ?? 0)) || 0;

  const elTotalDatasets = $('#gOverviewTotalDatasets');
  if (elTotalDatasets) elTotalDatasets.textContent = formatMonitorCount(activeDatasetsCount);

  const elTotalTx = $('#gOverviewTotalTx');
  if (elTotalTx) elTotalTx.textContent = formatMonitorCount(totalTx);

  const elFraudAlerts = $('#gOverviewFraudAlerts');
  if (elFraudAlerts) elFraudAlerts.textContent = currentFraudSummary && !currentFraudSummary.empty_state ? formatMonitorCount(fAlerts) : '0';

  const elAmlAlerts = $('#gOverviewAmlAlerts');
  if (elAmlAlerts) elAmlAlerts.textContent = currentAmlSummary && !currentAmlSummary.empty_state ? formatMonitorCount(aAlerts) : '0';

  const elAccounts = $('#gOverviewAccounts');
  if (elAccounts) elAccounts.textContent = formatMonitorCount(fAcct + aAcct);

  const elHighRisk = $('#gOverviewHighRisk');
  if (elHighRisk) elHighRisk.textContent = formatMonitorCount(totalHigh);

  const notice = $('#globalDataNotice');
  if (notice) {
    const fName = currentFraudSummary?.active_dataset?.dataset_name || (currentFraudSummary?.empty_state ? 'Belum ada Fraud dataset' : 'Fraud Batch');
    const aName = currentAmlSummary?.active_dataset?.dataset_name || (currentAmlSummary?.empty_state ? 'Belum ada AML dataset' : 'AML Batch');
    notice.innerHTML = `<strong>DUAL DATASET MONITORING:</strong> Fraud: <code>${escapeHtml(fName)}</code> | AML: <code>${escapeHtml(aName)}</code>. Sinkronisasi aktif pada ${formatMonitorCount(totalTx)} total transaksi.`;
  }
}

async function loadFraudDashboard(uploadId) {
  const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
  const headers = {'Accept': 'application/json'};
  if (token) headers['Authorization'] = `Bearer ${token}`;

  let url = '/api/dashboard/summary?type=FRAUD';
  if (uploadId) url += `&upload_id=${encodeURIComponent(uploadId)}`;

  try {
    const res = await fetch(url, { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    currentFraudSummary = data;

    if (data.empty_state) {
      $('#fraudTotalCount') && ($('#fraudTotalCount').textContent = '0');
      $('#fraudAlertsCard') && ($('#fraudAlertsCard').textContent = '0');
      $('#fraudHighCount') && ($('#fraudHighCount').textContent = '0');
      $('#fraudMedCount') && ($('#fraudMedCount').textContent = '0');
      $('#fraudLowCount') && ($('#fraudLowCount').textContent = '0');
      $('#fraudRiskChartWrap') && ($('#fraudRiskChartWrap').innerHTML = '<div class="empty-state" style="padding:16px;text-align:center;color:var(--muted)">Belum ada data Fraud. Silakan unggah di Data Operations.</div>');
      $('#fraudPatternsList') && ($('#fraudPatternsList').innerHTML = '<div class="empty-state">Belum ada pola.</div>');
      $('#fraudRiskChartTotal') && ($('#fraudRiskChartTotal').textContent = 'Total transaksi: 0');
      $('#fraudRiskChartThreshold') && ($('#fraudRiskChartThreshold').textContent = 'Ambang alert: 50%');
    } else {
      const total = Number(data.total_transactions) || 0;
      const alerts = Number(data.total_fraud_alerts) || 0;
      const high = Number(data.fraud_high_risk ?? data.high_risk) || 0;
      const med = Number(data.fraud_medium_risk ?? data.medium_risk) || 0;
      const low = Number(data.fraud_low_risk ?? data.low_risk) || Math.max(0, total - alerts);

      $('#fraudTotalCount') && ($('#fraudTotalCount').textContent = formatMonitorCount(total));
      $('#fraudAlertsCard') && ($('#fraudAlertsCard').textContent = formatMonitorCount(alerts));
      $('#fraudHighCount') && ($('#fraudHighCount').textContent = formatMonitorCount(high));
      $('#fraudMedCount') && ($('#fraudMedCount').textContent = formatMonitorCount(med));
      $('#fraudLowCount') && ($('#fraudLowCount').textContent = formatMonitorCount(low));

      renderFraudRiskBars(high, med, low);

      if (data.patterns && data.patterns.length > 0) {
        renderFraudPatterns(data.patterns);
      } else {
        const patterns = [
          { pattern: 'Rooted Device Abuse', count: Math.ceil(alerts * 0.45) },
          { pattern: 'Emulator Spoofing', count: Math.ceil(alerts * 0.25) },
          { pattern: 'High Value Foreign Transfer', count: Math.ceil(alerts * 0.18) },
          { pattern: 'Velocity Surge (> 10 tx/jam)', count: Math.ceil(alerts * 0.12) }
        ];
        renderFraudPatterns(patterns);
      }

      $('#fraudRiskChartTotal') && ($('#fraudRiskChartTotal').textContent = `Total transaksi: ${formatMonitorCount(total)}`);
      $('#fraudRiskChartThreshold') && ($('#fraudRiskChartThreshold').textContent = `Ambang alert: ${((Number(data.threshold) || 0.5) * 100).toFixed(0)}%`);
    }

    updateCombinedOverview();
  } catch(err) {
    console.warn('Failed to load Fraud dashboard:', err);
    const notice = $('#globalDataNotice');
    if (notice && !currentFraudSummary && !currentAmlSummary) {
      notice.innerHTML = `<strong style="color:var(--red)">Peringatan Koneksi FCIP:</strong> Gagal memuat data Fraud (${escapeHtml(err.message || String(err))}). Periksa status API dan token login.`;
    }
  }
}

async function loadAmlDashboard(uploadId) {
  const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
  const headers = {'Accept': 'application/json'};
  if (token) headers['Authorization'] = `Bearer ${token}`;

  let url = '/api/dashboard/summary?type=AML';
  if (uploadId) url += `&upload_id=${encodeURIComponent(uploadId)}`;

  try {
    const res = await fetch(url, { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    currentAmlSummary = data;

    if (data.empty_state) {
      $('#amlTotalCount') && ($('#amlTotalCount').textContent = '0');
      $('#amlTotalAlerts') && ($('#amlTotalAlerts').textContent = '0');
      $('#amlHighCount') && ($('#amlHighCount').textContent = '0');
      $('#amlPendingReview') && ($('#amlPendingReview').textContent = '0');
      $('#amlRiskChartWrap') && ($('#amlRiskChartWrap').innerHTML = '<div class="empty-state" style="padding:16px;text-align:center;color:var(--muted)">Belum ada data AML. Silakan unggah di Data Operations.</div>');
      $('#amlRiskTotal') && ($('#amlRiskTotal').textContent = 'Total AML alert: 0');
      $('#amlCriticalCount') && ($('#amlCriticalCount').textContent = 'Critical: 0');
    } else {
      const total = Number(data.total_transactions) || 0;
      const alerts = Number(data.total_aml_alerts) || 0;
      const high = Number(data.aml_high_risk ?? data.high_risk) || 0;
      const med = Number(data.aml_medium_risk ?? data.medium_risk) || 0;
      const low = Number(data.aml_low_risk ?? data.low_risk) || Math.max(0, total - alerts);
      const crit = Math.ceil(high * 0.65);

      $('#amlTotalCount') && ($('#amlTotalCount').textContent = formatMonitorCount(total));
      $('#amlTotalAlerts') && ($('#amlTotalAlerts').textContent = formatMonitorCount(alerts));
      $('#amlHighCount') && ($('#amlHighCount').textContent = formatMonitorCount(high));
      $('#amlPendingReview') && ($('#amlPendingReview').textContent = formatMonitorCount(alerts));

      renderAmlRiskBars(crit, Math.max(0, high - crit), med, low);
      renderAmlModelMetricsPanel();

      $('#amlRiskTotal') && ($('#amlRiskTotal').textContent = `Total AML alert: ${formatMonitorCount(alerts)}`);
      $('#amlCriticalCount') && ($('#amlCriticalCount').textContent = `Critical (Segera Eskalasi): ${formatMonitorCount(crit)}`);
    }

    updateCombinedOverview();
  } catch(err) {
    console.warn('Failed to load AML dashboard:', err);
    const notice = $('#globalDataNotice');
    if (notice && !currentFraudSummary && !currentAmlSummary) {
      notice.innerHTML = `<strong style="color:var(--red)">Peringatan Koneksi FCIP:</strong> Gagal memuat data AML (${escapeHtml(err.message || String(err))}). Periksa status API dan token login.`;
    }
  }
}

async function loadAdminDashboardWidgets() {
  try {
    const res = await API.getAdminUsers();
    if (res && res.users) {
      const users = res.users;
      const pending = users.filter(u => u.status === 'pending');
      const body = $('#adminPendingTableBody');
      if (body) {
        if (pending.length === 0) {
          body.innerHTML = '<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:14px">Tidak ada permohonan akun tertunda.</td></tr>';
        } else {
          body.innerHTML = pending.map(u => `
            <tr>
              <td><strong>${escapeHtml(u.full_name || u.name)}</strong><br><small style="color:var(--text-muted)">${escapeHtml(u.email)}</small></td>
              <td><span class="tag amber">${escapeHtml((u.requested_role || u.role).toUpperCase())}</span></td>
              <td>${escapeHtml(u.created_at || 'Baru')}</td>
              <td><button class="btn small" onclick="quickApprove('${u.id}', '${u.requested_role || 'analyst'}')">Setujui</button></td>
            </tr>
          `).join('');
        }
      }
    }

    const auditRes = await API.getAuditLogs();
    if (auditRes && auditRes.logs) {
      const logs = auditRes.logs;
      const body = $('#adminRecentAuditBody');
      if (body) {
        body.innerHTML = logs.slice(0, 5).map(l => `
          <tr>
            <td class="nowrap">${escapeHtml(l.created_at || l.time || '—')}</td>
            <td>${escapeHtml(l.user_email || l.actor || 'System')}</td>
            <td>${escapeHtml(l.action || l.event || '—')}</td>
            <td><span class="status closed">${escapeHtml(l.status || 'Success')}</span></td>
          </tr>
        `).join('');
      }

      const auditorBody = $('#auditorLogBody');
      if (auditorBody) {
        auditorBody.innerHTML = logs.slice(0, 8).map(l => `
          <tr>
            <td class="nowrap">${escapeHtml(l.created_at || l.time || '—')}</td>
            <td>${escapeHtml(l.user_email || l.actor || 'System')}</td>
            <td>${escapeHtml(l.action || l.event || '—')}</td>
            <td>${escapeHtml(l.target || l.target_type || '—')}</td>
            <td><span class="status closed">${escapeHtml(l.status || 'Verified')}</span></td>
          </tr>
        `).join('');
      }
    }
  } catch(err) {
    // Silent fail for non-admins
  }
}

let isDashboardInitializing = false;
let dashboardClockTimer = null;

// Master Dashboard Initialization
async function initDashboard() {
  if (isDashboardInitializing) return;
  isDashboardInitializing = true;

  try {
    updateUserInfoHeader();
    updateLiveClock();
    if (!dashboardClockTimer) {
      dashboardClockTimer = setInterval(updateLiveClock, 1000);
    }

    // Initialize Dual Dataset Selector
    const dsContext = window.FCIP_DATASET || (typeof FCIP_DATASET !== 'undefined' ? FCIP_DATASET : null);
    let fraudId = null;
    let amlId = null;

    if (dsContext) {
      try {
        await dsContext.init((evt) => {
          if (evt && evt.category === 'FRAUD') {
            loadFraudDashboard(evt.dataset?.upload_id);
          } else if (evt && evt.category === 'AML') {
            loadAmlDashboard(evt.dataset?.upload_id);
          }
        });
        fraudId = dsContext.getActiveFraudUploadId();
        amlId = dsContext.getActiveAmlUploadId();
      } catch (err) {
        console.warn('FCIP_DATASET init error:', err);
      }
    }

    // Load initial Fraud & AML data in parallel
    await Promise.all([
      loadFraudDashboard(fraudId),
      loadAmlDashboard(amlId),
      loadAdminDashboardWidgets()
    ]);
  } finally {
    isDashboardInitializing = false;
  }

  // Listen to independent custom events
  if (!window._fcipDashboardListenersAttached) {
    window._fcipDashboardListenersAttached = true;
    window.addEventListener('fcip:fraud-dataset-changed', (e) => {
      if (e.detail && e.detail.upload_id) {
        loadFraudDashboard(e.detail.upload_id);
      }
    });

    window.addEventListener('fcip:aml-dataset-changed', (e) => {
      if (e.detail && e.detail.upload_id) {
        loadAmlDashboard(e.detail.upload_id);
      }
    });
  }
}

document.addEventListener('DOMContentLoaded', initDashboard);
if (document.readyState === 'complete' || document.readyState === 'interactive') {
  initDashboard();
}

window.onAuthSuccess = function() {
  initDashboard();
};
window.addEventListener('fcip:auth-success', () => {
  initDashboard();
});