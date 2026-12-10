/**
 * Persisted FCIP monitoring rule management.
 */
'use strict';

let rules = [];

function ruleConditionLabel(rule) {
  const condition = rule.condition_json || rule.condition || {};
  const value = Array.isArray(condition.value)
    ? condition.value.join(' - ')
    : condition.value;
  return `${condition.field || ''} ${condition.operator || ''} ${value ?? ''}`.trim();
}

async function renderRules() {
  const tbody = $('#rulesTableBody');
  if (!tbody) return;

  try {
    const response = await API.getRules();
    rules = response.rules || [];
    if ($('#ruleTotal')) $('#ruleTotal').textContent = String(rules.length);
    if ($('#ruleActive')) {
      $('#ruleActive').textContent = String(rules.filter(rule => rule.active).length);
    }
  } catch (error) {
    tbody.innerHTML = `<tr><td colspan="6">${escapeHtml(error.error || 'Gagal memuat monitoring rules.')}</td></tr>`;
    if ($('#ruleTotal')) $('#ruleTotal').textContent = '—';
    if ($('#ruleActive')) $('#ruleActive').textContent = '—';
    return;
  }

  const q = ($('#ruleSearch')?.value || '').trim().toLowerCase();
  const cat = $('#ruleCategoryFilter')?.value || '';
  const filtered = rules.filter(rule => {
    const matchQ = !q || `${rule.rule_id} ${rule.name} ${rule.description || ''}`.toLowerCase().includes(q);
    return matchQ && (!cat || rule.category === cat);
  });

  tbody.innerHTML = filtered.map(rule => `
    <tr>
      <td><strong style="color:var(--cyan)">${escapeHtml(rule.rule_id)}</strong></td>
      <td><strong>${escapeHtml(rule.name)}</strong><br><small style="color:var(--text-muted)">${escapeHtml(rule.description || '')}</small></td>
      <td><span class="tag ${rule.category === 'AML' ? 'amber' : rule.category === 'Fraud' ? 'red' : 'blue'}">${escapeHtml(rule.category)}</span></td>
      <td><code>${escapeHtml(ruleConditionLabel(rule))}</code></td>
      <td><strong>${escapeHtml(rule.trigger_count || 0)}</strong></td>
      <td>
        <label class="switch">
          <input type="checkbox" ${rule.active ? 'checked' : ''} onchange="toggleRule('${escapeHtml(rule.rule_id)}', this.checked)">
          <span class="slider"></span>
        </label>
      </td>
    </tr>
  `).join('') || '<tr><td colspan="6">Belum ada monitoring rule.</td></tr>';
}

window.toggleRule = async function(ruleId, active) {
  if (FCIP_GLOBAL.getStoredAuth()?.user?.role === 'auditor') {
    toast('Akses dibatasi: Auditor berstatus Read-Only.', 'err');
    await renderRules();
    return;
  }
  try {
    await API.setRuleActive(ruleId, active);
    toast(`Aturan ${ruleId} sekarang: ${active ? 'AKTIF' : 'NON-AKTIF'}.`, 'ok');
  } catch (error) {
    toast(error.error || 'Gagal menyimpan status rule.', 'err');
  }
  await renderRules();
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
      description: 'Rule tersimpan di Supabase dan dievaluasi server-side; gunakan kondisi terstruktur.',
      fields: [
        { label: 'ID Aturan', name: 'rule_id', value: `RULE-${Math.floor(Math.random() * 900 + 100)}` },
        { label: 'Nama Aturan', name: 'name', value: '' },
        { label: 'Kategori', name: 'category', type: 'select', options: [
          { value: 'AML', label: 'AML' },
          { value: 'Fraud', label: 'Fraud' },
          { value: 'Behavior', label: 'Behavior' },
          { value: 'Screening', label: 'Screening' }
        ]},
        { label: 'Field', name: 'field', type: 'select', options: [
          { value: 'amount_idr', label: 'Nominal IDR' },
          { value: 'risk_score', label: 'Model risk score' },
          { value: 'transaction_hour', label: 'Jam transaksi' },
          { value: 'counterparty_country', label: 'Negara counterparty' },
          { value: 'transaction_type', label: 'Jenis transaksi' },
          { value: 'direction', label: 'Arah transaksi' }
        ]},
        { label: 'Operator', name: 'operator', type: 'select', options: [
          { value: 'gte', label: 'Lebih besar atau sama dengan' },
          { value: 'lte', label: 'Lebih kecil atau sama dengan' },
          { value: 'eq', label: 'Sama dengan' },
          { value: 'between', label: 'Di antara (isi: batas bawah,batas atas)' },
          { value: 'contains', label: 'Mengandung teks' }
        ]},
        { label: 'Nilai (rentang: angka1,angka2)', name: 'value', value: '' },
        { label: 'Deskripsi', name: 'description', type: 'textarea' }
      ],
      onConfirm: async (data) => {
        const numericField = ['amount_idr', 'risk_score', 'transaction_hour'].includes(data.field);
        const rawValue = data.operator === 'between'
          ? data.value.split(',').map(value => value.trim())
          : data.value;
        const value = numericField
          ? (Array.isArray(rawValue) ? rawValue.map(Number) : Number(rawValue))
          : rawValue;
        try {
          await API.createRule({
            rule_id: data.rule_id,
            name: data.name,
            category: data.category,
            description: data.description,
            condition: { field: data.field, operator: data.operator, value },
            active: true
          });
          toast(`Aturan ${data.rule_id} berhasil disimpan.`, 'ok');
          await renderRules();
        } catch (error) {
          toast(error.error || 'Gagal menyimpan rule ke Supabase.', 'err');
        }
      }
    });
  });
});
