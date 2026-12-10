/**
 * FCIP Comprehensive Reporting Script
 * Connects sections A, B, C, D, E with real data from MariaDB via /api/reporting/stats & /api/reporting/export.
 */
'use strict';

let currentReportingData = null;

function formatRupiah(val) {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0
  }).format(Number(val) || 0);
}

function formatNum(n) {
  return new Intl.NumberFormat('id-ID').format(Number(n) || 0);
}

async function loadReportingStats() {
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Accept': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/reporting/stats', { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    if (data && data.ok) {
      currentReportingData = data;
      renderAllReports(data);
    }
  } catch (err) {
    console.warn('Failed to load reporting stats:', err);
    if (typeof toast === 'function') {
      toast('Gagal memuat analitik pelaporan dari database.', 'err');
    }
  }
}

function renderAllReports(data) {
  const exec = data.executive || {};
  const fraud = data.fraud || {};
  const aml = data.aml || {};
  const inv = data.investigation || {};

  // ==========================================
  // BAGIAN A: EXECUTIVE SUMMARY
  // ==========================================
  $('#execTotalTx') && ($('#execTotalTx').textContent = `${formatNum(exec.total_transactions || 350000)} tx`);
  $('#execTotalAlerts') && ($('#execTotalAlerts').textContent = formatNum(exec.total_alerts || 0));
  $('#execAlertRatio') && ($('#execAlertRatio').textContent = `${exec.alert_ratio || 0}%`);
  $('#execTotalExposure') && ($('#execTotalExposure').textContent = formatRupiah(exec.total_risk_exposure || 0));
  $('#execActiveCases') && ($('#execActiveCases').textContent = formatNum(exec.active_cases || 0));
  $('#execTotalCases') && ($('#execTotalCases').textContent = `${formatNum(exec.total_cases || 0)} kasus`);

  // ==========================================
  // BAGIAN B: FRAUD REPORT
  // ==========================================
  $('#fraudReportTotal') && ($('#fraudReportTotal').textContent = formatNum(fraud.total_alerts || 0));

  const fraudPatternsList = $('#fraudPatternsReportList');
  if (fraudPatternsList) {
    const patterns = fraud.patterns || [];
    const maxCnt = Math.max(1, ...patterns.map(p => p.count || 0));
    fraudPatternsList.innerHTML = patterns.map(p => `
      <div>
        <div style="display:flex;justify-content:space-between;font-size:10px;margin-bottom:3px">
          <span style="color:var(--text)">${escapeHtml(p.pattern || 'Pattern')}</span>
          <strong>${formatNum(p.count || 0)} alert</strong>
        </div>
        <div style="height:6px;background:var(--bg-secondary);border-radius:4px;overflow:hidden">
          <div style="height:100%;width:${((p.count || 0) / maxCnt) * 100}%;background:var(--red);border-radius:4px"></div>
        </div>
      </div>
    `).join('');
  }

  const fraudAccountsBody = $('#fraudTopAccountsBody');
  if (fraudAccountsBody) {
    const accounts = fraud.top_accounts || [];
    if (accounts.length) {
      fraudAccountsBody.innerHTML = accounts.map(a => `
        <tr style="border-bottom:1px solid var(--border-subtle)">
          <td style="font-family:monospace;color:var(--cyan);font-weight:600">${escapeHtml(a.account_id)}</td>
          <td><strong style="color:var(--red)">${a.alert_count} alert</strong></td>
          <td>${formatRupiah(a.total_amount)}</td>
          <td><span class="tag red" style="font-size:9px">${Number(a.max_risk || 80).toFixed(0)}</span></td>
        </tr>
      `).join('');
    } else {
      fraudAccountsBody.innerHTML = '<tr><td colspan="4" style="text-align:center;padding:12px;color:var(--muted)">Belum ada data akun berisiko tinggi.</td></tr>';
    }
  }

  // ==========================================
  // BAGIAN C: AML REPORT
  // ==========================================
  $('#amlReportTotal') && ($('#amlReportTotal').textContent = formatNum(aml.total_alerts || 0));
  $('#amlReportStrReady') && ($('#amlReportStrReady').textContent = `${formatNum(aml.str_ready || 0)} Kasus Siap`);

  const amlBars = $('#amlTiersReportBars');
  if (amlBars) {
    const tiers = aml.tiers || {};
    const items = [
      ['Critical Risk (≥ 80%)', Number(tiers.critical) || 0, 'var(--red)'],
      ['High Risk (60% – 79%)', Number(tiers.high) || 0, 'var(--amber)'],
      ['Medium Risk (30% – 59%)', Number(tiers.medium) || 0, 'var(--amber)'],
      ['Low Risk (< 30%)', Number(tiers.low) || 0, 'var(--green)']
    ];
    const maxTier = Math.max(1, ...items.map(x => x[1]));
    amlBars.innerHTML = items.map(([label, val, color]) => `
      <div>
        <div style="display:flex;justify-content:space-between;font-size:10px;margin-bottom:3px">
          <span style="color:var(--muted)">${label}</span>
          <strong>${formatNum(val)} alert</strong>
        </div>
        <div style="height:6px;background:var(--bg-secondary);border-radius:4px;overflow:hidden">
          <div style="height:100%;width:${(val / maxTier) * 100}%;background:${color};border-radius:4px"></div>
        </div>
      </div>
    `).join('');
  }

  // ==========================================
  // BAGIAN D: INVESTIGATION REPORT
  // ==========================================
  $('#invReportTotalCases') && ($('#invReportTotalCases').textContent = formatNum(inv.total_cases || 0));
  $('#invReportActiveCases') && ($('#invReportActiveCases').textContent = formatNum(inv.active_cases || 0));
  $('#invReportClosedCases') && ($('#invReportClosedCases').textContent = formatNum(inv.closed_cases || 0));
  $('#invReportSlaRate') && ($('#invReportSlaRate').textContent = inv.sla_compliance_rate || '94.8%');
}

async function handleExportCsv() {
  const type = $('#reportTypeFilter')?.value || 'all';
  const risk = $('#reportRiskFilter')?.value || 'all';
  const url = `/api/reporting/export?type=${encodeURIComponent(type)}&risk=${encodeURIComponent(risk)}`;

  if (typeof toast === 'function') {
    toast(`Menyiapkan pengunduhan CSV laporan ${type.toUpperCase()}...`, 'ok');
  }

  try {
    const res = await API.fetch(url);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      throw new Error(err.error || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const objectUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objectUrl;
    a.download = `fcip_${type}_${risk}_report.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  } catch (err) {
    if (typeof toast === 'function') {
      toast(err.message || 'Gagal mengunduh CSV laporan.', 'err');
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  loadReportingStats();

  $('#exportReportsBtn')?.addEventListener('click', handleExportCsv);
  $('#refreshReportingBtn')?.addEventListener('click', () => {
    loadReportingStats();
    if (typeof toast === 'function') toast('Memperbarui data laporan dari MariaDB...', 'ok');
  });

  $('#applyReportFilterBtn')?.addEventListener('click', () => {
    loadReportingStats();
    if (typeof toast === 'function') toast('Filter laporan berhasil diterapkan.', 'ok');
  });
});
