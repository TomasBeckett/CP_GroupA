/**
 * FCIP Rule Management & Threshold Tuning
 */
'use strict';

let rules = [];
let screeningEntries = [];

function canManageRules() {
  return ['admin', 'supervisor'].includes(
    String(FCIP_GLOBAL.getStoredAuth()?.user?.role || '').toLowerCase()
  );
}

function renderScreeningEntities() {
  const body = $('#screeningEntitiesBody');
  if (!body) return;
  const canManage = canManageRules();
  if (!screeningEntries.length) {
    body.innerHTML = '<tr><td colspan="5">Watchlist kosong. Tambahkan entri dari sumber resmi.</td></tr>';
    return;
  }
  body.innerHTML = screeningEntries.map(entity => `
    <tr>
      <td>${escapeHtml(entity.name)}</td>
      <td>${escapeHtml(entity.category)}</td>
      <td>${escapeHtml((entity.aliases || []).join(', '))}</td>
      <td>${escapeHtml(entity.source || '—')}</td>
      <td>${canManage ? `
        <button class="btn secondary small" type="button" data-screening-action="edit" data-screening-id="${escapeHtml(entity.entity_id)}">Edit</button>
        <button class="btn secondary small" type="button" data-screening-action="delete" data-screening-id="${escapeHtml(entity.entity_id)}">Hapus</button>
      ` : 'Read-only'}</td>
    </tr>
  `).join('');
}

function configureScreeningPermissions() {
  const canManage = canManageRules();
  const form = $('#screeningEntityForm');
  if (form) form.querySelectorAll('input, select, button').forEach(control => {
    control.disabled = !canManage;
  });
  const hint = $('#screeningManageHint');
  if (hint) hint.textContent = canManage
    ? 'Perubahan watchlist dicatat di audit log.'
    : 'Role Anda hanya dapat membaca daftar dan menjalankan pemeriksaan.';
}

async function loadMonitoringRules() {
  const body = $('#rulesTableBody');
  try {
    const data = await API.getMonitoringRules();
    rules = (data.rules || []).map(rule => ({
      id: rule.rule_id,
      name: rule.rule_name,
      desc: rule.description,
      category: rule.category,
      condition: rule.condition_type,
      thresholdValue: rule.threshold_value === null ? null : Number(rule.threshold_value),
      parametersJson: rule.parameters_json || '{}',
      active: Boolean(Number(rule.enabled))
    }));
    renderRules();
  } catch (error) {
    const message = error.error || 'Gagal memuat aturan monitoring.';
    if (body) body.innerHTML = `<tr><td colspan="5">${escapeHtml(message)}</td></tr>`;
    toast(message, 'err');
  }
}

async function loadScreeningEntities() {
  const body = $('#screeningEntitiesBody');
  try {
    const data = await API.getScreeningEntities();
    screeningEntries = data.entities || [];
    renderScreeningEntities();
  } catch (error) {
    const message = error.error && !error.error.startsWith('HTTP ')
      ? error.error
      : 'Gagal memuat watchlist. Periksa koneksi database dan migrasi 002.';
    if (body) body.innerHTML = `<tr><td colspan="5">${escapeHtml(message)}</td></tr>`;
    toast(message, 'err');
  }
}

function clearScreeningForm() {
  $('#screeningEntityId').value = '';
  $('#screeningEntityForm').reset();
  $('#saveScreeningEntity').textContent = 'Tambah entitas';
  $('#cancelScreeningEdit').hidden = true;
}

function displayMatches(target, matches, emptyMessage) {
  target.innerHTML = matches.length
    ? `<ul>${matches.map(match => `<li><strong>${escapeHtml(match.name || match.entity_id || 'Entitas')}</strong> · ${escapeHtml(match.category || 'Kandidat')} · skor ${Number(match.score).toFixed(2)} · tinjauan manual</li>`).join('')}</ul>`
    : `<p>${escapeHtml(emptyMessage)}</p>`;
}

function renderTransactionGraph(graph) {
  const target = $('#transactionGraphResult');
  const shownNodes = graph.nodes.slice(0, 40);
  const shownIds = new Set(shownNodes.map(node => node.id));
  const shownEdges = graph.edges.filter(edge => shownIds.has(edge.source) && shownIds.has(edge.target));
  const width = 720;
  const height = 440;
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = Math.min(width, height) * 0.38;
  const positions = new Map(shownNodes.map((node, index) => {
    const angle = (2 * Math.PI * index / Math.max(shownNodes.length, 1)) - Math.PI / 2;
    return [node.id, { x: centerX + radius * Math.cos(angle), y: centerY + radius * Math.sin(angle) }];
  }));
  const lines = shownEdges.map(edge => {
    const from = positions.get(edge.source);
    const to = positions.get(edge.target);
    return `<line x1="${from.x}" y1="${from.y}" x2="${to.x}" y2="${to.y}" stroke="#78909c" stroke-opacity=".55" />`;
  }).join('');
  const circles = shownNodes.map(node => {
    const point = positions.get(node.id);
    return `<g><title>${escapeHtml(node.type)}: ${escapeHtml(node.label)}</title><circle cx="${point.x}" cy="${point.y}" r="8" fill="${node.type === 'device' ? '#b97927' : node.type === 'counterparty' ? '#397b61' : '#315f76'}"></circle><text x="${point.x + 10}" y="${point.y + 4}" font-size="11">${escapeHtml(node.label.slice(0, 20))}</text></g>`;
  }).join('');
  const truncation = graph.truncated
    ? ` Hanya ${graph.transaction_count} dari ${graph.source_transaction_count} transaksi pertama yang dipakai.`
    : '';
  target.innerHTML = `<p>${graph.transaction_count} transaksi · ${graph.nodes.length} node · ${graph.edges.length} relasi. Visual menampilkan maksimal 40 node.${truncation}</p><div style="overflow:auto"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Grafik hubungan transaksi" style="width:100%;min-width:520px">${lines}${circles}</svg></div>`;
}

function renderRules() {
  const tbody = $('#rulesTableBody');
  if (!tbody) return;

  const q = ($('#ruleSearch')?.value || '').trim().toLowerCase();
  const cat = $('#ruleCategoryFilter')?.value || '';

  const filtered = rules.filter(r => {
    const matchQ = !q || (r.id + ' ' + r.name + ' ' + r.desc).toLowerCase().includes(q);
    const matchCat = !cat || r.category === cat;
    return matchQ && matchCat;
  });

  const canManage = canManageRules();
  tbody.innerHTML = filtered.map(r => `
    <tr>
      <td><strong style="color:var(--cyan)">${escapeHtml(r.id)}</strong></td>
      <td><strong>${escapeHtml(r.name)}</strong><br><small style="color:var(--text-muted)">${escapeHtml(r.desc)}</small></td>
      <td><span class="tag ${r.category === 'Velocity' ? 'cyan' : r.category === 'Device' ? 'amber' : 'blue'}">${escapeHtml(r.category)}</span></td>
      <td>${r.condition === 'COUNTRY_IN'
        ? `<input class="field" type="text" value="${escapeHtml(r.parametersJson)}" data-rule-parameters="${escapeHtml(r.id)}" aria-label="Parameters ${escapeHtml(r.name)}" ${canManage ? '' : 'disabled'}>`
        : r.thresholdValue === null
          ? `<code>${escapeHtml(r.condition)}</code>`
        : `<input class="field" type="number" min="0" step="any" value="${escapeHtml(String(r.thresholdValue))}" data-rule-threshold="${escapeHtml(r.id)}" aria-label="Threshold ${escapeHtml(r.name)}" ${canManage ? '' : 'disabled'}>`}</td>
      <td>
        <label class="switch">
          <input type="checkbox" data-rule-enabled="${escapeHtml(r.id)}" ${r.active ? 'checked' : ''} ${canManage ? '' : 'disabled'}>
          <span class="slider"></span>
        </label>
      </td>
    </tr>
  `).join('');
  const activeCount = rules.filter(rule => rule.active).length;
  $('#ruleTotal').textContent = String(rules.length);
  $('#ruleActive').textContent = String(activeCount);
}

async function loadEntityRisk() {
  const body = $('#entityRiskBody');
  if (!body) return;
  body.innerHTML = '<tr><td colspan="6">Memuat ringkasan risiko...</td></tr>';
  try {
    const data = await API.getEntityRisk($('#entityRiskType').value);
    const entities = data.entities || [];
    if (!entities.length) {
      body.innerHTML = '<tr><td colspan="6">Belum ada data prediksi untuk jenis entitas ini.</td></tr>';
      return;
    }
    const idr = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 });
    body.innerHTML = entities.map(entity => `
      <tr>
        <td><strong>${escapeHtml(entity.entity_name || entity.entity_id)}</strong><br><small>${escapeHtml(entity.entity_id)}</small></td>
        <td>${Number(entity.transaction_count).toLocaleString('id-ID')}</td>
        <td>${Number(entity.suspicious_count).toLocaleString('id-ID')}</td>
        <td>${idr.format(Number(entity.total_amount_idr) || 0)}</td>
        <td>${(Number(entity.average_risk_score) * 100).toFixed(1)}%</td>
        <td>${(Number(entity.maximum_risk_score) * 100).toFixed(1)}%</td>
      </tr>
    `).join('');
  } catch (error) {
    body.innerHTML = `<tr><td colspan="6">${escapeHtml(error.error || 'Gagal memuat ringkasan risiko.')}</td></tr>`;
    toast(error.error || 'Gagal memuat ringkasan risiko.', 'err');
  }
}

async function loadMonitoringStatus() {
  const summary = $('#modelMonitoringSummary');
  const body = $('#monitoringBatchesBody');
  if (!summary || !body) return;
  summary.textContent = 'Memuat status model dan batch...';
  try {
    const [status, amlMetrics, fraudMetrics] = await Promise.all([
      API.getMonitoringStatus(),
      API.getAmlModelMetrics(),
      API.getFraudModelMetrics()
    ]);
    const amlReady = Boolean(amlMetrics.ok && amlMetrics.metrics);
    const fraudReady = Boolean(fraudMetrics.ok && fraudMetrics.metrics);
    const amlRoc = Number(amlMetrics.metrics?.test_roc_auc || amlMetrics.metrics?.roc_auc);
    const fraudRoc = Number(fraudMetrics.metrics?.roc_auc_benchmark);
    const fraudRecall = Number(fraudMetrics.metrics?.recall_suspicious);
    const formatMetric = value => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : 'n/a';
    const fraudSource = fraudMetrics.metrics?.dataset_is_synthetic ? 'sintetis' : 'benchmark';
    summary.textContent = `Rules aktif ${status.rules.active}/${status.rules.total} · AML ROC-AUC ${amlReady ? formatMetric(amlRoc) : 'tidak tersedia'} · Fraud ROC-AUC ${fraudReady ? formatMetric(fraudRoc) : 'tidak tersedia'}, recall suspicious ${formatMetric(fraudRecall)} (${fraudSource}). Angka training/holdout bukan jaminan performa fraud nyata.`;
    const batches = status.recent_batches || [];
    body.innerHTML = batches.length ? batches.map(batch => `
      <tr>
        <td><strong>${escapeHtml(batch.dataset_name || batch.batch_id)}</strong><br><small>${escapeHtml(batch.batch_id)}</small></td>
        <td>${Number(batch.total_rows).toLocaleString('id-ID')}</td>
        <td>${escapeHtml(batch.aml_status || '—')}</td>
        <td>${escapeHtml(batch.fraud_status || '—')}</td>
        <td>${escapeHtml(batch.created_at || '—')}</td>
      </tr>
    `).join('') : '<tr><td colspan="5">Belum ada batch di database.</td></tr>';
  } catch (error) {
    summary.textContent = error.error || 'Gagal memuat status monitoring.';
    body.innerHTML = '<tr><td colspan="5">Status batch tidak tersedia.</td></tr>';
    toast(summary.textContent, 'err');
  }
}

async function persistRuleChange(ruleId, changes, control) {
  if (!canManageRules()) return;
  if (control) control.disabled = true;
  try {
    await API.updateMonitoringRule(ruleId, changes);
    await loadMonitoringRules();
    toast('Konfigurasi aturan tersimpan untuk scoring berikutnya.', 'ok');
  } catch (error) {
    toast(error.error || 'Gagal menyimpan konfigurasi aturan.', 'err');
    await loadMonitoringRules();
  }
}

document.addEventListener('DOMContentLoaded', () => {
  loadMonitoringRules();
  $('#ruleSearch')?.addEventListener('input', renderRules);
  $('#ruleCategoryFilter')?.addEventListener('change', renderRules);
  $('#rulesTableBody')?.addEventListener('change', event => {
    const enabled = event.target.closest('[data-rule-enabled]');
    if (enabled) {
      persistRuleChange(enabled.dataset.ruleEnabled, { enabled: enabled.checked }, enabled);
      return;
    }
    const threshold = event.target.closest('[data-rule-threshold]');
    if (threshold) {
      persistRuleChange(threshold.dataset.ruleThreshold, { threshold_value: threshold.value }, threshold);
      return;
    }
    const parameters = event.target.closest('[data-rule-parameters]');
    if (parameters) {
      persistRuleChange(parameters.dataset.ruleParameters, { parameters_json: parameters.value }, parameters);
    }
  });
  $('#loadEntityRisk')?.addEventListener('click', loadEntityRisk);
  $('#refreshMonitoringStatus')?.addEventListener('click', loadMonitoringStatus);

  const screeningForm = $('#screeningEntityForm');
  screeningForm?.addEventListener('submit', async event => {
    event.preventDefault();
    const entityId = $('#screeningEntityId').value;
    const entity = {
      name: $('#screeningName').value.trim(),
      category: $('#screeningCategory').value,
      aliases: $('#screeningAliases').value.split(',').map(alias => alias.trim()).filter(Boolean),
      source: $('#screeningSource').value.trim(),
      reference_url: $('#screeningReference').value.trim()
    };
    try {
      if (entityId) await API.updateScreeningEntity(entityId, entity);
      else await API.addScreeningEntity(entity);
      clearScreeningForm();
      await loadScreeningEntities();
      toast('Watchlist berhasil disimpan.', 'ok');
    } catch (error) {
      toast(error.error || 'Gagal menyimpan watchlist.', 'err');
    }
  });

  $('#cancelScreeningEdit')?.addEventListener('click', clearScreeningForm);
  $('#screeningEntitiesBody')?.addEventListener('click', async event => {
    const button = event.target.closest('button[data-screening-action]');
    if (!button) return;
    const entity = screeningEntries.find(item => item.entity_id === button.dataset.screeningId);
    if (!entity) return;
    if (button.dataset.screeningAction === 'edit') {
      $('#screeningEntityId').value = entity.entity_id;
      $('#screeningName').value = entity.name || '';
      $('#screeningCategory').value = entity.category || 'SANCTIONS';
      $('#screeningAliases').value = (entity.aliases || []).join(', ');
      $('#screeningSource').value = entity.source || '';
      $('#screeningReference').value = entity.reference_url || '';
      $('#saveScreeningEntity').textContent = 'Simpan perubahan';
      $('#cancelScreeningEdit').hidden = false;
      $('#screeningName').focus();
      return;
    }
    if (!window.confirm(`Hapus entitas ${entity.name} dari watchlist?`)) return;
    try {
      await API.deleteScreeningEntity(entity.entity_id);
      await loadScreeningEntities();
      toast('Entitas screening dihapus.', 'ok');
    } catch (error) {
      toast(error.error || 'Gagal menghapus entitas screening.', 'err');
    }
  });

  $('#screeningCheckForm')?.addEventListener('submit', async event => {
    event.preventDefault();
    const result = $('#screeningCheckResult');
    try {
      const data = await API.checkScreening($('#screeningCheckName').value.trim());
      displayMatches(result, data.matches || [], 'Tidak ada kandidat pada watchlist saat ini.');
    } catch (error) {
      result.textContent = error.error || 'Pemeriksaan screening gagal.';
      toast(result.textContent, 'err');
    }
  });

  $('#entityResolutionForm')?.addEventListener('submit', async event => {
    event.preventDefault();
    const result = $('#entityResolutionResult');
    try {
      const candidates = JSON.parse($('#entityCandidates').value);
      if (!Array.isArray(candidates)) throw new Error('Kandidat harus berupa JSON array.');
      const data = await API.resolveEntities({ name: $('#incomingEntityName').value.trim() }, candidates);
      displayMatches(result, data.matches || [], 'Tidak ditemukan kandidat di atas ambang batas.');
    } catch (error) {
      result.textContent = error.error || error.message || 'Entity resolution gagal.';
      toast(result.textContent, 'err');
    }
  });

  $('#transactionGraphForm')?.addEventListener('submit', async event => {
    event.preventDefault();
    const result = $('#transactionGraphResult');
    try {
      const transactions = JSON.parse($('#graphTransactions').value);
      if (!Array.isArray(transactions)) throw new Error('Transaksi harus berupa JSON array.');
      const data = await API.getTransactionGraph(transactions);
      renderTransactionGraph(data.graph);
    } catch (error) {
      result.textContent = error.error || error.message || 'Graph gagal dibuat.';
      toast(result.textContent, 'err');
    }
  });
  $('#graphLatestButton')?.addEventListener('click', async () => {
    const result = $('#transactionGraphResult');
    try {
      const data = await API.getLatestTransactionGraph();
      renderTransactionGraph(data.graph);
    } catch (error) {
      result.textContent = error.error || 'Graph dataset terbaru gagal dibuat.';
      toast(result.textContent, 'err');
    }
  });

  configureScreeningPermissions();
  loadScreeningEntities();
  loadMonitoringStatus();
});
