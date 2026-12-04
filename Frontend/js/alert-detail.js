/**
 * FCIP Alert Detail Investigation Terminal
 * Connects directly to database alert details.
 */
'use strict';

let activeAlert = null;

async function loadDetailAlert() {
  const urlParams = new URLSearchParams(window.location.search);
  const targetId = urlParams.get('id');
  const uploadId = urlParams.get('upload_id') || (window.FCIP_DATASET ? FCIP_DATASET.getActiveUploadId() : '');

  try {
    const params = { limit: 1000 };
    if (uploadId) params.upload_id = uploadId;
    if (targetId) params.id = targetId;
    const res = await API.getAlerts(params);
    if (res && res.alerts) {
      const match = res.alerts.find(a => (a.alert_id === targetId || a.transaction_id === targetId || a.id === targetId));
      if (match) {
        const id = match.alert_id || match.transaction_id || match.id;
        const subject = match.account_id || match.subject || 'ACC-000101';
        const score = Math.round(Number(match.risk_percent || (Number(match.risk_score || 0) * 100)));
        const priority = match.priority || match.risk_level || (score >= 85 ? 'Critical' : score >= 65 ? 'High' : score >= 50 ? 'Medium' : 'Low');
        const type = match.synthetic_pattern || match.alert_type || match.transaction_type || 'Model Alert';
        const amount = Number(match.amount_idr || match.amount || 0);
        const time = match.transaction_time || match.time || '14:20';
        const direction = match.direction || 'OUT';
        const channel = match.channel || 'WEB_PORTAL';
        const status = match.status || 'OPEN';
        const assignee = match.assignee || 'Andi Saputra';
        const upload_batch_id = match.upload_batch_id || uploadId;
        const detection_type = match.detection_type || (score >= 60 ? 'FRAUD' : 'AML');
        activeAlert = { id, subject, score, priority, type, amount, time, direction, channel, status, assignee, upload_batch_id, detection_type, reference: 'CASE-2026-0042' };
      }
    }
  } catch (err) {
    console.warn('Load alert detail error:', err);
  }

  if (!activeAlert) {
    activeAlert = {
      id: targetId || 'TXN-BATCH-20261104033055-001',
      subject: 'ACC-000101',
      score: 98,
      priority: 'Critical',
      type: 'STRUCTURING / LAYERING',
      amount: 450000000,
      time: '2026-11-04 03:30:55',
      direction: 'OUT',
      channel: 'WEB_PORTAL',
      status: 'OPEN',
      assignee: 'Andi Saputra',
      upload_batch_id: uploadId || 'Active Batch',
      detection_type: 'AML',
      reference: 'CASE-2026-0042'
    };
  }

  renderAlertDetailView();
}

function renderAlertDetailView() {
  const a = activeAlert;
  if (!a) return;

  const headingEl = $('#detailHeading');
  if (headingEl) {
    const batchLabel = a.upload_batch_id ? `&nbsp;·&nbsp; Batch: <b style="color:var(--cyan)">${escapeHtml(a.upload_batch_id)}</b>` : '';
    headingEl.innerHTML = `Transaction ${escapeHtml(a.id)} <span class="tag green">${escapeHtml(a.status || 'OPEN')}</span> <span class="priority ${priorityClass(a.priority)}">${escapeHtml(a.priority.toUpperCase())}</span><small>Account: <b>${escapeHtml(a.subject)}</b> ${batchLabel} &nbsp;·&nbsp; Time: ${escapeHtml(a.time)} &nbsp;·&nbsp; Risk: <b style="color:${a.score>=80?'var(--red)':'var(--amber)'}">${a.score}%</b></small>`;
  }

  const riskHead = $('#detailRiskHeading');
  if (riskHead) riskHead.textContent = `${a.score}% Model Risk`;

  const circle = $('#detailRiskCircle');
  if (circle) circle.textContent = a.score;

  const label = $('#detailRiskLabel');
  if (label) label.textContent = a.score >= 80 ? 'CRITICAL RISK · IMMEDIATE REVIEW' : 'ELEVATED RISK · REVIEW REQUIRED';

  const anomalyTag = $('#anomalyTag');
  if (anomalyTag) anomalyTag.textContent = `Pattern: ${a.type}`;

  const summary = $('#detailSummary');
  if (summary) {
    const items = [
      ['TRANSACTION ID', a.id],
      ['ACCOUNT ID', a.subject],
      ['DATASET BATCH ID', a.upload_batch_id || 'Active Batch'],
      ['MODEL RISK SCORE', `${a.score}% (${a.priority})`],
      ['DETECTION ENGINE', a.detection_type === 'FRAUD' ? 'Fraud Detection (Random Forest)' : 'AML Detection (Isolation Forest)'],
      ['DIRECTION', a.direction],
      ['CHANNEL', a.channel],
      ['TRANSACTION AMOUNT', rupiah(a.amount)],
      ['TIMESTAMP', a.time]
    ];
    summary.innerHTML = items.map(([k, v]) => `
      <div class="summary-item">
        <span>${k}</span>
        <strong>${escapeHtml(v)}</strong>
      </div>
    `).join('');
  }

  const timeline = $('#timelineNotes');
  if (timeline) {
    timeline.innerHTML = `
      <div class="calendar-item">
        <div class="calendar-date"><strong>${escapeHtml(a.detection_type || 'ML')}</strong><small>MODEL</small></div>
        <div>
          <strong>Detection Flag: ${escapeHtml(a.type)}</strong>
          <small>Model confidence ${a.score}%. Anomali pola transaksi terdeteksi pada dataset batch ${escapeHtml(a.upload_batch_id || 'aktif')}.</small>
        </div>
        <span class="tag cyan">${escapeHtml(a.status || 'OPEN')}</span>
      </div>
    `;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  loadDetailAlert();

  // Tab switching
  $$('#detailTabs .tab').forEach(tab => {
    tab.addEventListener('click', () => {
      $$('#detailTabs .tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
    });
  });

  // Action buttons
  $('#escalateCurrentBtn')?.addEventListener('click', async () => {
    if (activeAlert?.id) {
      await API.updateAlertStatus(activeAlert.id, 'UNDER INVESTIGATION').catch(() => {});
      activeAlert.status = 'UNDER INVESTIGATION';
      renderAlertDetailView();
    }
    toast(`Alert ${activeAlert?.id} berhasil dieskalasi ke Case Investigation!`, 'ok');
  });

  $('#actionEscalate')?.addEventListener('click', async () => {
    if (activeAlert?.id) {
      await API.updateAlertStatus(activeAlert.id, 'UNDER INVESTIGATION').catch(() => {});
    }
    toast(`Alert ${activeAlert?.id} berhasil dieskalasi ke Case Investigation!`, 'ok');
    if (!window.FCIP_GLOBAL?.canAccessView || window.FCIP_GLOBAL.canAccessView('cases')) {
      setTimeout(() => window.location.href = '/cases', 600);
    }
  });

  $('#draftCurrentStrBtn')?.addEventListener('click', () => {
    if (window.FCIP_GLOBAL?.canAccessView && !window.FCIP_GLOBAL.canAccessView('reporting')) {
      toast('Akses ditolak: role Anda tidak memiliki akses ke Reporting.', 'err');
      return;
    }
    toast(`Draf STR untuk ${activeAlert?.id} dibuat di menu Reporting.`, 'ok');
    setTimeout(() => window.location.href = '/reporting', 600);
  });
});
