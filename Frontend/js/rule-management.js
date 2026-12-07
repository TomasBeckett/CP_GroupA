/**
 * FCIP Rule Management & Threshold Tuning
 */
'use strict';

const rules = [
  {id:'RULE-TRX-007',name:'Rapid Sequential Transfers',desc:'Flag chained transfers that move funds quickly across linked accounts.',category:'Velocity',threshold:'≥ 5 transfers / 15 min',active:true},
  {id:'RULE-STR-014',name:'Structuring Pattern',desc:'Detect amounts and repeated deposits clustered near configured review thresholds.',category:'Structuring',threshold:'Pattern match > 0.78',active:true},
  {id:'RULE-GEO-021',name:'High-Risk Destination',desc:'Prioritize outbound transfer to a configured high-risk destination list.',category:'Geographic',threshold:'Country risk ≥ High',active:true},
  {id:'RULE-VEL-002',name:'Velocity Limit',desc:'Compare current transaction count against baseline period.',category:'Velocity',threshold:'> 8 tx / 60 min',active:true},
  {id:'RULE-DEV-031',name:'New Device Access',desc:'Review access from a new device or unusual device profile.',category:'Device',threshold:'First-seen device',active:false},
  {id:'RULE-SCR-009',name:'Sanctions Screening',desc:'Route possible name or entity screening matches for human validation.',category:'Screening',threshold:'Match score ≥ 0.82',active:true}
];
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
  const addRuleButton = $('#addRuleBtn');
  if (addRuleButton) addRuleButton.hidden = !canManage;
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

  tbody.innerHTML = filtered.map(r => `
    <tr>
      <td><strong style="color:var(--cyan)">${escapeHtml(r.id)}</strong></td>
      <td><strong>${escapeHtml(r.name)}</strong><br><small style="color:var(--text-muted)">${escapeHtml(r.desc)}</small></td>
      <td><span class="tag ${r.category === 'Velocity' ? 'cyan' : r.category === 'Structuring' ? 'amber' : 'blue'}">${escapeHtml(r.category)}</span></td>
      <td><code>${escapeHtml(r.threshold)}</code></td>
      <td>
        <label class="switch">
          <input type="checkbox" ${r.active ? 'checked' : ''} onchange="toggleRule('${r.id}', this.checked)">
          <span class="slider"></span>
        </label>
      </td>
    </tr>
  `).join('');
  const activeCount = rules.filter(rule => rule.active).length;
  $('#ruleTotal').textContent = String(rules.length);
  $('#ruleActive').textContent = String(activeCount);
}

window.toggleRule = function(ruleId, active) {
  if (!canManageRules()) {
    toast('Role Anda hanya dapat membaca template aturan.', 'err');
    renderRules();
    return;
  }
  const r = rules.find(x => x.id === ruleId);
  if (r) {
    r.active = active;
    renderRules();
    toast(`Status sesi untuk ${r.id}: ${active ? 'AKTIF' : 'NON-AKTIF'} (belum tersimpan).`, 'ok');
  }
};

document.addEventListener('DOMContentLoaded', () => {
  renderRules();
  $('#ruleSearch')?.addEventListener('input', renderRules);
  $('#ruleCategoryFilter')?.addEventListener('change', renderRules);
  $('#addRuleBtn')?.addEventListener('click', () => {
    if (!canManageRules()) return toast('Role Anda hanya dapat membaca template aturan.', 'err');
    FCIP_GLOBAL.openModal({
      title: 'Buat Aturan Deteksi Baru',
      description: 'Tambahkan template aturan untuk sesi UI ini. Template belum mengubah pipeline scoring.',
      fields: [
        { label: 'ID Aturan (e.g. RULE-AML-099)', name: 'id', value: `RULE-NEW-${Math.floor(Math.random()*900+100)}` },
        { label: 'Nama Aturan', name: 'name', value: '' },
        { label: 'Kategori', name: 'category', type: 'select', options: [
          { value: 'Velocity', label: 'Velocity' },
          { value: 'Structuring', label: 'Structuring' },
          { value: 'Geographic', label: 'Geographic' },
          { value: 'Device', label: 'Device' },
          { value: 'Screening', label: 'Screening' }
        ]},
        { label: 'Kondisi Ambang Batas (Threshold)', name: 'threshold', value: 'Amount > 500000000' },
        { label: 'Deskripsi Logika', name: 'desc', type: 'textarea' }
      ],
      onConfirm: (data) => {
        rules.unshift({
          id: data.id,
          name: data.name || 'Aturan Kustom Baru',
          desc: data.desc || 'Deskripsi kustom.',
          category: data.category || 'Velocity',
          threshold: data.threshold || 'Default',
          active: true
        });
        renderRules();
        toast(`Template ${data.id} ditambahkan untuk sesi ini; belum tersimpan.`, 'ok');
      }
    });
  });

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
  if (!canManageRules()) {
    $('#rulesTableBody')?.querySelectorAll('input[type="checkbox"]').forEach(control => {
      control.disabled = true;
    });
  }
  loadScreeningEntities();
});
