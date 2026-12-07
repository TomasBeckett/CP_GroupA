/**
 * FCIP Governance, User Approvals & Audit Trail
 * Connects directly with MariaDB `users` and `audit_logs` tables.
 */
'use strict';

let govUsers = [];
let govAuditLogs = [];

async function loadGovernanceData() {
  const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
  const headers = { 'Accept': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  try {
    const res = await fetch('/api/admin/users', { headers });
    if (res.ok) {
      const data = await res.json();
      if (data && data.users) {
        govUsers = data.users;
        renderGovernanceUsers();
        renderPendingUsers();
      }
    }
  } catch (err) {
    console.warn('Load admin users failed:', err);
  }

  try {
    const auditRes = await fetch('/api/audit-logs', { headers });
    if (auditRes.ok) {
      const data = await auditRes.json();
      if (data && data.logs) {
        govAuditLogs = data.logs;
        renderAuditLogs();
      }
    }
  } catch (err) {
    console.warn('Load audit logs failed:', err);
  }

  renderRbacMatrix();
}

function renderGovernanceUsers() {
  const tbody = document.getElementById('usersBody') || document.getElementById('govUsersTableBody');
  if (!tbody) return;

  const q = (document.getElementById('userSearch')?.value || '').trim().toLowerCase();
  const activeUsers = govUsers.filter(u => {
    const isPending = (u.status || '').toLowerCase() === 'pending';
    const matchQ = !q || `${u.full_name || ''} ${u.email || ''} ${u.role || ''}`.toLowerCase().includes(q);
    return !isPending && matchQ;
  });

  if (!activeUsers.length) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;padding:16px;color:var(--text-muted)">Tidak ada akun pengguna yang sesuai filter.</td></tr>';
    return;
  }

  tbody.innerHTML = activeUsers.map(u => {
    const role = (u.role || 'analyst').toLowerCase();
    const roleBadge = role === 'admin' ? 'cyan' : role === 'investigator' ? 'blue' : role === 'supervisor' ? 'amber' : role === 'auditor' ? 'gray' : 'green';
    const status = (u.status || 'Active').toLowerCase();
    const isSuspended = status === 'suspended' || status === 'inactive';

    return `
      <tr>
        <td>
          <strong style="color:var(--cyan);font-family:monospace">${escapeHtml(u.id || '')}</strong><br>
          <small style="color:var(--muted)">${escapeHtml(u.email || '—')}</small>
        </td>
        <td><strong>${escapeHtml(u.full_name || u.name || 'Pengguna FCIP')}</strong></td>
        <td><span class="tag ${roleBadge}">${escapeHtml(role.toUpperCase())}</span></td>
        <td><span class="status ${isSuspended ? 'rejected' : 'closed'}">${escapeHtml((u.status || 'Active').toUpperCase())}</span></td>
        <td><small style="color:var(--muted)">${escapeHtml(u.last_login || u.created_at || 'Baru ini')}</small></td>
        <td>
          <select class="field-select" style="font-size:10px;padding:2px 6px;width:auto" onchange="changeUserRole('${u.id}', this.value)">
            <option value="admin" ${role==='admin'?'selected':''}>Admin</option>
            <option value="investigator" ${role==='investigator'?'selected':''}>Investigator</option>
            <option value="analyst" ${role==='analyst'?'selected':''}>Analyst</option>
            <option value="supervisor" ${role==='supervisor'?'selected':''}>Supervisor</option>
            <option value="auditor" ${role==='auditor'?'selected':''}>Auditor</option>
          </select>
          <button class="btn ghost small" style="margin-left:4px;font-size:10px;padding:2px 6px" onclick="toggleUserStatus('${u.id}', '${u.status}')">
            ${isSuspended ? 'Aktifkan' : 'Tangguhkan'}
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function renderPendingUsers() {
  const tbody = document.getElementById('govPendingUsersBody');
  if (!tbody) return;

  const pending = govUsers.filter(u => (u.status || '').toLowerCase() === 'pending');
  const countBadge = document.getElementById('govPendingBadge');
  const navCount = document.getElementById('navPendingCount');

  if (countBadge) countBadge.textContent = `${pending.length} Menunggu`;
  if (navCount) {
    navCount.style.display = pending.length ? 'inline-block' : 'none';
    navCount.textContent = pending.length;
  }

  if (pending.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5"><div class="empty-state" style="padding:16px;text-align:center;color:var(--muted)">Tidak ada permohonan registrasi yang menunggu persetujuan.</div></td></tr>';
    return;
  }

  tbody.innerHTML = pending.map(u => `
    <tr>
      <td><strong>${escapeHtml(u.full_name || u.name || 'Pendaftar')}</strong></td>
      <td>${escapeHtml(u.email || '—')}</td>
      <td><span class="tag amber">${escapeHtml((u.requested_role || u.role || 'analyst').toUpperCase())}</span></td>
      <td><small style="color:var(--muted)">${escapeHtml(u.created_at || 'Baru ini')}</small></td>
      <td>
        <button class="btn small" style="font-size:10px;padding:3px 10px" onclick="approveCandidate('${u.id}', '${u.requested_role || u.role || 'analyst'}')">✓ Setujui</button>
        <button class="btn danger small" style="font-size:10px;padding:3px 8px;margin-left:4px" onclick="rejectCandidate('${u.id}')">✕ Tolak</button>
      </td>
    </tr>
  `).join('');
}

function renderAuditLogs() {
  const tbody = document.getElementById('auditBody') || document.getElementById('govAuditLogsTableBody');
  if (!tbody) return;

  if (!govAuditLogs.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;padding:16px;color:var(--muted)">Belum ada log audit kepatuhan tercatat.</td></tr>';
    return;
  }

  tbody.innerHTML = govAuditLogs.slice(0, 50).map(l => `
    <tr style="border-bottom:1px solid var(--border-subtle)">
      <td class="nowrap" style="color:var(--muted);font-size:10px">${escapeHtml(l.event_time || l.created_at || '—')}</td>
      <td><strong style="color:var(--cyan)">${escapeHtml(l.actor || 'System')}</strong></td>
      <td><strong>${escapeHtml(l.event_type || l.action || '—')}</strong></td>
      <td><span style="font-family:monospace;font-size:10px;color:var(--text)">${escapeHtml(l.target || '—')}</span></td>
      <td><span class="status ${String(l.result || '').toLowerCase() === 'success' ? 'closed' : 'escalated'}">${escapeHtml(l.result || 'Success')}</span></td>
    </tr>
  `).join('');
}

function renderRbacMatrix() {
  const tbody = document.getElementById('rbacBody');
  if (!tbody) return;

  const matrix = [
    { role: 'Administrator', code: 'admin', badge: 'cyan', dashboardAlerts: true, caseMgmt: true, escalateAssign: true, dataOps: true, reporting: true, userAdmin: true, govAuditRead: true },
    { role: 'Supervisor', code: 'supervisor', badge: 'amber', dashboardAlerts: true, caseMgmt: true, escalateAssign: true, dataOps: true, reporting: true, userAdmin: false, govAuditRead: false },
    { role: 'Investigator', code: 'investigator', badge: 'blue', dashboardAlerts: true, caseMgmt: true, escalateAssign: false, dataOps: false, reporting: true, userAdmin: false, govAuditRead: false },
    { role: 'Analyst', code: 'analyst', badge: 'green', dashboardAlerts: true, caseMgmt: false, escalateAssign: false, dataOps: false, reporting: false, userAdmin: false, govAuditRead: false },
    { role: 'Compliance Auditor', code: 'auditor', badge: 'gray', dashboardAlerts: 'ro', caseMgmt: 'ro', escalateAssign: false, dataOps: 'ro', reporting: 'ro', userAdmin: false, govAuditRead: 'ro' }
  ];

  const cell = (val) => {
    if (val === 'ro') {
      return '<span style="color:var(--amber);font-weight:600">✓ <small style="font-size:9px">(Read-Only)</small></span>';
    }
    return val
      ? '<span style="color:var(--green);font-weight:700">✓</span>'
      : '<span style="color:var(--muted)">—</span>';
  };

  tbody.innerHTML = matrix.map(m => `
    <tr>
      <td><strong>${m.role}</strong> <span class="tag ${m.badge}" style="font-size:9px">${m.code.toUpperCase()}</span></td>
      <td>${cell(m.dashboardAlerts)}</td>
      <td>${cell(m.caseMgmt)}</td>
      <td>${cell(m.escalateAssign)}</td>
      <td>${cell(m.dataOps)}</td>
      <td>${cell(m.reporting)}</td>
      <td>${cell(m.userAdmin)}</td>
      <td>${cell(m.govAuditRead)}</td>
    </tr>
  `).join('');
}

window.approveCandidate = async function(userId, role) {
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/admin/users/${encodeURIComponent(userId)}/approve`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ role })
    });
    const data = await res.json();
    if (data.ok) {
      if (typeof toast === 'function') toast('Permohonan pendaftaran berhasil disetujui!', 'ok');
      await loadGovernanceData();
    } else {
      alert(data.error || 'Gagal menyetujui akun.');
    }
  } catch (err) {
    alert('Gagal tersambung ke server.');
  }
};

window.rejectCandidate = async function(userId) {
  if (!confirm('Apakah Anda yakin ingin menolak permohonan registrasi ini?')) return;
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/admin/users/${encodeURIComponent(userId)}/status`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ status: 'Rejected' })
    });
    const data = await res.json();
    if (data.ok) {
      if (typeof toast === 'function') toast('Permohonan registrasi ditolak.', 'ok');
      await loadGovernanceData();
    }
  } catch(e) {}
};

window.changeUserRole = async function(userId, newRole) {
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/admin/users/${encodeURIComponent(userId)}/role`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ role: newRole })
    });
    const data = await res.json();
    if (data.ok) {
      if (typeof toast === 'function') toast(`Peran pengguna berhasil diubah ke ${newRole.toUpperCase()} di MariaDB.`, 'ok');
      await loadGovernanceData();
    } else {
      alert(data.error || 'Gagal mengubah peran pengguna.');
    }
  } catch(err) {
    alert('Gagal tersambung ke server.');
  }
};

window.toggleUserStatus = async function(userId, currentStatus) {
  const newStatus = (currentStatus || '').toLowerCase() === 'active' ? 'Suspended' : 'Active';
  try {
    const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`/api/admin/users/${encodeURIComponent(userId)}/status`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ status: newStatus })
    });
    const data = await res.json();
    if (data.ok) {
      if (typeof toast === 'function') toast(`Status akun diubah menjadi ${newStatus.toUpperCase()} di MariaDB.`, 'ok');
      await loadGovernanceData();
    } else {
      alert(data.error || 'Gagal mengubah status pengguna.');
    }
  } catch(err) {
    alert('Gagal tersambung ke server.');
  }
};

document.addEventListener('DOMContentLoaded', () => {
  loadGovernanceData();

  // Add User Modal wiring
  const addUserBackdrop = document.getElementById('addUserModalBackdrop');
  const addUserForm = document.getElementById('addUserForm');
  const addUserError = document.getElementById('addUserError');
  const submitAddUserBtn = document.getElementById('submitAddUserBtn');

  function openAddUserModal() {
    if (!addUserBackdrop) return;
    if (addUserForm) addUserForm.reset();
    if (addUserError) {
      addUserError.style.display = 'none';
      addUserError.textContent = '';
    }
    addUserBackdrop.style.display = 'flex';
    document.getElementById('addUserFullName')?.focus();
  }

  function closeAddUserModal() {
    if (addUserBackdrop) addUserBackdrop.style.display = 'none';
  }

  document.getElementById('addUserBtn')?.addEventListener('click', openAddUserModal);
  document.getElementById('cancelAddUserBtn')?.addEventListener('click', closeAddUserModal);
  addUserBackdrop?.addEventListener('click', (e) => {
    if (e.target === addUserBackdrop) closeAddUserModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && addUserBackdrop && addUserBackdrop.style.display === 'flex') {
      closeAddUserModal();
    }
  });

  addUserForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (addUserError) {
      addUserError.style.display = 'none';
      addUserError.textContent = '';
    }

    const fullName = (document.getElementById('addUserFullName')?.value || '').trim();
    const email = (document.getElementById('addUserEmail')?.value || '').trim();
    const password = document.getElementById('addUserPassword')?.value || '';
    const role = document.getElementById('addUserRole')?.value || 'analyst';
    const status = document.getElementById('addUserStatus')?.value || 'Active';

    const origLabel = submitAddUserBtn ? submitAddUserBtn.textContent : 'Simpan Akun';
    if (submitAddUserBtn) {
      submitAddUserBtn.disabled = true;
      submitAddUserBtn.textContent = 'Menyimpan...';
    }

    try {
      const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch('/api/admin/users', {
        method: 'POST',
        headers,
        body: JSON.stringify({ full_name: fullName, email, password, role, status })
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data || !data.ok) {
        const msg = (data && data.error) ? data.error : `Gagal membuat akun (HTTP ${res.status}).`;
        if (addUserError) {
          addUserError.textContent = msg;
          addUserError.style.display = 'block';
        } else {
          alert(msg);
        }
        return;
      }

      closeAddUserModal();
      if (typeof toast === 'function') toast(data.message || 'Akun pengguna berhasil ditambahkan.', 'ok');
      await loadGovernanceData();
    } catch (err) {
      const msg = 'Gagal tersambung ke server.';
      if (addUserError) {
        addUserError.textContent = msg;
        addUserError.style.display = 'block';
      } else {
        alert(msg);
      }
    } finally {
      if (submitAddUserBtn) {
        submitAddUserBtn.disabled = false;
        submitAddUserBtn.textContent = origLabel;
      }
    }
  });

  // Search filter
  document.getElementById('userSearch')?.addEventListener('input', renderGovernanceUsers);

  // Tab switching
  const tabs = document.querySelectorAll('#governanceTabs .tab');
  tabs.forEach(tab => {
    tab.addEventListener('click', () => {
      tabs.forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const targetKey = tab.dataset.govTab;
      
      const panes = document.querySelectorAll('.gov-pane');
      panes.forEach(p => {
        p.style.display = p.id === `gov-${targetKey}` ? 'block' : 'none';
        p.hidden = p.id !== `gov-${targetKey}`;
      });
    });
  });

  // Export Audit Log
  document.getElementById('exportAuditBtn')?.addEventListener('click', () => {
    if (!govAuditLogs.length) return alert('Tidak ada log audit untuk diekspor.');
    const headers = ['Log ID', 'Timestamp', 'Actor', 'Event Type', 'Target', 'Result'];
    const rows = govAuditLogs.map(l => [l.log_id, l.event_time, l.actor, l.event_type, l.target, l.result]);
    let csv = headers.join(',') + '\n';
    rows.forEach(r => csv += r.map(v => `"${String(v||'').replace(/"/g, '""')}"`).join(',') + '\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `FCIP_Audit_Logs_${new Date().toISOString().slice(0,10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    if (typeof toast === 'function') toast('Log audit kepatuhan berhasil diekspor.', 'ok');
  });
});
