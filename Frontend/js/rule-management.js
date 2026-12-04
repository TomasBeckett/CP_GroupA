/**
 * FCIP Rule Management & Threshold Tuning
 */
'use strict';

const rules = [
  {id:'RULE-TRX-007',name:'Rapid Sequential Transfers',desc:'Flag chained transfers that move funds quickly across linked accounts.',category:'Velocity',threshold:'≥ 5 transfers / 15 min',triggers:37,active:true},
  {id:'RULE-STR-014',name:'Structuring Pattern',desc:'Detect amounts and repeated deposits clustered near configured review thresholds.',category:'Structuring',threshold:'Pattern match > 0.78',triggers:29,active:true},
  {id:'RULE-GEO-021',name:'High-Risk Destination',desc:'Prioritize outbound transfer to a configured high-risk destination list.',category:'Geographic',threshold:'Country risk ≥ High',triggers:21,active:true},
  {id:'RULE-VEL-002',name:'Velocity Limit',desc:'Compare current transaction count against baseline period.',category:'Velocity',threshold:'> 8 tx / 60 min',triggers:58,active:true},
  {id:'RULE-DEV-031',name:'New Device Access',desc:'Review access from a new device or unusual device profile.',category:'Device',threshold:'First-seen device',triggers:18,active:false},
  {id:'RULE-SCR-009',name:'Sanctions Screening',desc:'Route possible name or entity screening matches for human validation.',category:'Screening',threshold:'Match score ≥ 0.82',triggers:9,active:true}
];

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
      <td><strong>${escapeHtml(r.triggers)}</strong></td>
      <td>
        <label class="switch">
          <input type="checkbox" ${r.active ? 'checked' : ''} onchange="toggleRule('${r.id}', this.checked)">
          <span class="slider"></span>
        </label>
      </td>
    </tr>
  `).join('');
}

window.toggleRule = function(ruleId, active) {
  if (FCIP_GLOBAL.getStoredAuth()?.user?.role === 'auditor') {
    toast('Akses dibatasi: Auditor berstatus Read-Only.', 'err');
    renderRules();
    return;
  }
  const r = rules.find(x => x.id === ruleId);
  if (r) {
    r.active = active;
    toast(`Aturan ${r.id} sekarang: ${active ? 'AKTIF' : 'NON-AKTIF'}.`, 'ok');
  }
};

document.addEventListener('DOMContentLoaded', () => {
  renderRules();
  $('#ruleSearch')?.addEventListener('input', renderRules);
  $('#ruleCategoryFilter')?.addEventListener('change', renderRules);
  $('#newRuleBtn')?.addEventListener('click', () => {
    if (FCIP_GLOBAL.getStoredAuth()?.user?.role === 'auditor') {
      return toast('Akses dibatasi: Auditor berstatus Read-Only.', 'err');
    }
    FCIP_GLOBAL.openModal({
      title: 'Buat Aturan Deteksi Baru',
      description: 'Konfigurasikan logika deteksi fraud atau AML baru ke pipeline engine.',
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
          triggers: 0,
          active: true
        });
        renderRules();
        toast(`Aturan ${data.id} berhasil ditambahkan!`, 'ok');
      }
    });
  });
});
