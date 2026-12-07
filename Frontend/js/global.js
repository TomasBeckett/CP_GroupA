/**
 * FCIP Global UI & Shell Script
 * Handles authentication state, role-based navigation, toasts, modals, and user UI.
 */
'use strict';

const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const idr = n => new Intl.NumberFormat('id-ID',{maximumFractionDigits:0}).format(Number(n)||0);
const rupiah = n => 'Rp ' + idr(n);
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const toast = (message, type='info') => {
  let region = $('#toastRegion');
  if (!region) {
    region = document.createElement('div');
    region.id = 'toastRegion';
    region.className = 'toast-region';
    document.body.appendChild(region);
  }
  const el = document.createElement('div');
  el.className = 'toast ' + (type==='ok'?'ok':type==='err'?'err':'');
  el.textContent = message;
  region.append(el);
  setTimeout(() => el.remove(), 4200);
};

const priorityClass = p => ({Critical:'critical',High:'high',Medium:'medium',Low:'low'}[p]||'medium');
const statusClass = s => ({
  'OPEN':'open','IN PROGRESS':'in-progress','ESCALATED':'escalated','CLOSED':'closed',
  'PENDING REVIEW':'pending','Draft':'pending','Under Review':'in-progress','Approved':'closed',
  'Submitted':'closed','active':'closed','pending':'pending','suspended':'escalated','rejected':'escalated'
}[s]||'open');

// Role configurations (Admin has access to ALL views)
const ROLE_CONFIG = {
  admin: {
    label: 'Administrator',
    badge: 'ROLE: ADMIN',
    badgeClass: 'cyan',
    allowedViews: ['dashboard', 'alerts', 'cases', 'rules', 'operations', 'reporting', 'governance'],
  },
  analyst: {
    label: 'Analyst',
    badge: 'ROLE: ANALYST',
    badgeClass: 'green',
    allowedViews: ['dashboard', 'alerts'],
  },
  investigator: {
    label: 'Investigator',
    badge: 'ROLE: INVESTIGATOR',
    badgeClass: 'blue',
    allowedViews: ['dashboard', 'alerts', 'cases', 'reporting'],
  },
  supervisor: {
    label: 'Supervisor',
    badge: 'ROLE: SUPERVISOR',
    badgeClass: 'amber',
    allowedViews: ['dashboard', 'alerts', 'cases', 'rules', 'operations', 'reporting'],
  },
  auditor: {
    label: 'Compliance Auditor',
    badge: 'ROLE: AUDITOR (READ-ONLY)',
    badgeClass: 'amber',
    allowedViews: ['dashboard', 'alerts', 'cases', 'rules', 'operations', 'reporting', 'governance'],
  },
};

let currentUser = null;
let authToken = null;
let lastWorkspaceBadges = { alert_accounts: 0, active_cases: 0, pending_users: 0 };

function applyWorkspaceBadges(data) {
  if (!data) return;
  const alertAccounts = Number(data.alert_accounts) || 0;
  const activeCases = Number(data.active_cases) || 0;
  const pendingUsers = Number(data.pending_users) || 0;
  lastWorkspaceBadges = {
    alert_accounts: alertAccounts,
    active_cases: activeCases,
    pending_users: pendingUsers
  };

  const fmt = (n) => new Intl.NumberFormat('id-ID').format(n);
  const navAlert = document.getElementById('navAlertCount');
  if (navAlert) navAlert.textContent = fmt(alertAccounts);

  const navCase = document.getElementById('navCaseCount');
  if (navCase) navCase.textContent = fmt(activeCases);

  const navPending = document.getElementById('navPendingCount');
  if (navPending) {
    const isAdmin = getCurrentRoleKey() === 'admin';
    navPending.style.display = (isAdmin && pendingUsers > 0) ? 'inline-block' : 'none';
    navPending.textContent = fmt(pendingUsers);
  }

  const notifyDot = document.querySelector('#notificationButton .notify-dot');
  if (notifyDot) {
    const hasActivity = alertAccounts > 0 || activeCases > 0 || (getCurrentRoleKey() === 'admin' && pendingUsers > 0);
    notifyDot.style.display = hasActivity ? 'block' : 'none';
  }
}

async function syncWorkspaceBadges() {
  const token = authToken || localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
  const isLoggedOut = localStorage.getItem('fcip_logged_out') === '1' || sessionStorage.getItem('fcip_logged_out') === '1';
  if (!token || isLoggedOut) return;

  try {
    const res = await fetch('/api/workspace/badges', {
      headers: {
        'Accept': 'application/json',
        'Authorization': `Bearer ${token}`
      }
    });
    if (!res.ok) return;
    const data = await res.json();
    if (data && data.ok) {
      applyWorkspaceBadges(data);
    }
  } catch (err) {
    // Ignore transient network errors for background badge sync
  }
}

function normalizeRoleKey(rawRole) {
  const role = String(rawRole || 'analyst').trim().toLowerCase();
  return ROLE_CONFIG[role] ? role : 'analyst';
}

function getCurrentRoleKey() {
  if (currentUser && currentUser.role) {
    return normalizeRoleKey(currentUser.role);
  }
  const attrRole = document.documentElement.getAttribute('data-fcip-role');
  return attrRole ? normalizeRoleKey(attrRole) : 'analyst';
}

function canAccessView(viewName, roleOverride = null) {
  const role = roleOverride ? normalizeRoleKey(roleOverride) : getCurrentRoleKey();
  if (role === 'admin') return true;
  const cfg = ROLE_CONFIG[role] || ROLE_CONFIG.analyst;
  return (cfg.allowedViews || []).includes(viewName);
}

function getViewForPath(pathname) {
  const path = String(pathname || window.location.pathname || '/').toLowerCase().replace(/\/+$/, '') || '/';
  if (path === '/' || path === '/dashboard') {
    return 'dashboard';
  }
  if (path === '/alerts' || path === '/alerts/detail') return 'alerts';
  if (path === '/cases') return 'cases';
  if (path === '/operations' || path === '/data-operations') return 'operations';
  if (path === '/reporting') return 'reporting';
  if (path === '/governance') return 'governance';
  if (path === '/rules') return 'rules';
  return null;
}

function enforceCurrentRouteAccess(roleOverride = null) {
  if (!currentUser) return true;
  const view = getViewForPath(window.location.pathname);
  if (view && !canAccessView(view, roleOverride)) {
    window.location.replace('/dashboard');
    return false;
  }
  return true;
}

function getStoredAuth() {
  const token = localStorage.getItem('fcip_token') || sessionStorage.getItem('fcip_token');
  const userJson = localStorage.getItem('fcip_user') || sessionStorage.getItem('fcip_user');
  if (token && userJson) {
    try {
      return { token, user: JSON.parse(userJson) };
    } catch {
      return null;
    }
  }
  return null;
}

function saveAuth(token, user, remember = true) {
  authToken = token;
  currentUser = user;
  document.documentElement.setAttribute('data-fcip-role', normalizeRoleKey(user?.role));
  try {
    localStorage.removeItem('fcip_logged_out');
    sessionStorage.removeItem('fcip_logged_out');
    localStorage.setItem('fcip_token', token);
    localStorage.setItem('fcip_user', JSON.stringify(user));
    sessionStorage.setItem('fcip_token', token);
    sessionStorage.setItem('fcip_user', JSON.stringify(user));
  } catch(e) {}
}

function clearAuth() {
  authToken = null;
  currentUser = null;
  document.documentElement.removeAttribute('data-fcip-role');
  localStorage.removeItem('fcip_token');
  localStorage.removeItem('fcip_user');
  sessionStorage.removeItem('fcip_token');
  sessionStorage.removeItem('fcip_user');
  localStorage.removeItem('fcip_active_fraud_upload_id');
  localStorage.removeItem('fcip_active_aml_upload_id');
  localStorage.removeItem('fcip_last_logged_in_user');
  localStorage.removeItem('fcip_active_upload_id');
  sessionStorage.removeItem('fcip_active_fraud_upload_id');
  sessionStorage.removeItem('fcip_active_aml_upload_id');
  sessionStorage.removeItem('fcip_active_upload_id');
}

function showAuthScreen(box = 'login') {
  document.documentElement.classList.remove('fcip-auth-ready');
  document.documentElement.classList.add('fcip-auth-guest');
  document.documentElement.removeAttribute('data-fcip-role');
  const authShell = $('#authShell');
  const appShell = $('#appShell');
  if (authShell) authShell.style.display = 'flex';
  if (appShell) appShell.style.display = 'none';
  const loginBox = $('#authLoginBox');
  const regBox = $('#authRegisterBox');
  const forgotBox = $('#authForgotBox');
  if (loginBox) loginBox.style.display = box === 'login' ? 'block' : 'none';
  if (regBox) regBox.style.display = box === 'register' ? 'block' : 'none';
  if (forgotBox) forgotBox.style.display = box === 'forgot' ? 'block' : 'none';
}

function hideAuthScreen() {
  document.documentElement.classList.remove('fcip-auth-guest');
  document.documentElement.classList.add('fcip-auth-ready');
  if (currentUser) {
    document.documentElement.setAttribute('data-fcip-role', normalizeRoleKey(currentUser.role));
  }
  const authShell = $('#authShell');
  const appShell = $('#appShell');
  if (authShell) authShell.style.display = 'none';
  if (appShell) appShell.style.display = 'grid';
}

function showAppScreen() {
  hideAuthScreen();
  updateUserUI();
}

function setAuthAlert(msg, type = 'error') {
  const alertEl = $('#authAlert');
  if (!alertEl) return;
  if (!msg) {
    alertEl.style.display = 'none';
    alertEl.textContent = '';
    return;
  }
  alertEl.className = 'auth-alert ' + type;
  alertEl.textContent = msg;
  alertEl.style.display = 'block';
}

function setRegisterAlert(msg, type = 'error') {
  const alertEl = $('#registerAlert');
  if (!alertEl) return;
  if (!msg) {
    alertEl.style.display = 'none';
    alertEl.textContent = '';
    return;
  }
  alertEl.className = 'auth-alert ' + type;
  alertEl.textContent = msg;
  alertEl.style.display = 'block';
}

function updateUserUI() {
  if (!currentUser) return;
  const role = normalizeRoleKey(currentUser.role);
  const cfg = ROLE_CONFIG[role] || ROLE_CONFIG.analyst;
  document.documentElement.setAttribute('data-fcip-role', role);

  if (!enforceCurrentRouteAccess(role)) {
    return;
  }

  // Sidebar profile
  const userNameEl = $('#sidebarUserName');
  const userRoleEl = $('#sidebarUserRole');
  const avatarEl = $('#sidebarAvatar');
  if (userNameEl) userNameEl.textContent = currentUser.full_name || currentUser.name || cfg.label;
  if (userRoleEl) userRoleEl.textContent = `Role: ${cfg.label}`;
  if (avatarEl) {
    const initials = (currentUser.full_name || currentUser.name || 'FC')
      .split(' ')
      .map(w => w[0])
      .slice(0, 2)
      .join('')
      .toUpperCase();
    avatarEl.textContent = initials;
  }

  // Topbar role badge
  const topRoleBadge = $('#topRoleBadge');
  if (topRoleBadge) {
    topRoleBadge.className = `tag ${cfg.badgeClass}`;
    topRoleBadge.textContent = cfg.badge;
  }

  // Filter sidebar navigation & role-gated controls
  const allowed = cfg.allowedViews || [];
  $$('.nav-item').forEach(item => {
    const viewName = item.dataset.view;
    if (viewName) {
      if (allowed.includes(viewName) || role === 'admin') {
        item.style.display = 'flex';
      } else {
        item.style.display = 'none';
      }
    }
  });

  $$('[data-roles]:not(.nav-item)').forEach(el => {
    const rolesList = String(el.getAttribute('data-roles') || '')
      .split(',')
      .map(r => r.trim().toLowerCase())
      .filter(Boolean);
    if (role === 'admin' || rolesList.includes(role)) {
      el.style.removeProperty('display');
    } else {
      el.style.display = 'none';
    }
  });

  // Auditor Banner
  const auditorBanner = $('#auditorBanner');
  if (auditorBanner) {
    auditorBanner.style.display = role === 'auditor' ? 'block' : 'none';
  }

  // Role dashboard view switching if on dashboard
  if (typeof window.syncRoleDashboardViews === 'function') {
    window.syncRoleDashboardViews(role);
  }
}

// Modal helper
function openModal({ title, description, fields = [], onConfirm }) {
  const backdrop = $('#modalBackdrop');
  if (!backdrop) return;
  const titleEl = $('#modalTitle');
  const descEl = $('#modalDescription');
  const fieldsEl = $('#modalFields');
  const formEl = $('#modalForm');
  if (titleEl) titleEl.textContent = title;
  if (descEl) descEl.textContent = description || '';
  if (fieldsEl) {
    fieldsEl.innerHTML = fields.map(f => `
      <label class="field-label" style="display:block;margin-bottom:12px;font-size:12px">
        <span style="display:block;margin-bottom:4px;color:var(--text-muted)">${escapeHtml(f.label)}</span>
        ${f.type === 'select' ? `
          <select class="field-select" name="${escapeHtml(f.name)}" style="width:100%;padding:8px;background:var(--bg-card);border:1px solid var(--border);border-radius:6px;color:var(--text)">
            ${(f.options || []).map(opt => `<option value="${escapeHtml(opt.value)}">${escapeHtml(opt.label)}</option>`).join('')}
          </select>
        ` : f.type === 'textarea' ? `
          <textarea class="field-input" name="${escapeHtml(f.name)}" rows="3" style="width:100%;padding:8px;background:var(--bg-card);border:1px solid var(--border);border-radius:6px;color:var(--text)">${escapeHtml(f.value || '')}</textarea>
        ` : `
          <input type="${escapeHtml(f.type || 'text')}" class="field-input" name="${escapeHtml(f.name)}" value="${escapeHtml(f.value || '')}" style="width:100%;padding:8px;background:var(--bg-card);border:1px solid var(--border);border-radius:6px;color:var(--text)">
        `}
      </label>
    `).join('');
  }

  backdrop.style.display = 'flex';
  const cancelBtn = $('#cancelModal');
  if (cancelBtn) {
    cancelBtn.onclick = closeModal;
  }
  if (formEl) {
    formEl.onsubmit = (e) => {
      e.preventDefault();
      const formData = new FormData(formEl);
      const data = Object.fromEntries(formData.entries());
      if (typeof onConfirm === 'function') {
        onConfirm(data);
      }
      closeModal();
    };
  }
}

function closeModal() {
  const backdrop = $('#modalBackdrop');
  if (backdrop) backdrop.style.display = 'none';
}

function syncInitialSessionUI() {
  const isLoggedOut = localStorage.getItem('fcip_logged_out') === '1' || sessionStorage.getItem('fcip_logged_out') === '1';
  const auth = getStoredAuth();
  if (auth && !isLoggedOut) {
    currentUser = auth.user;
    authToken = auth.token;
    hideAuthScreen();
    updateUserUI();
    return true;
  }
  clearAuth();
  showAuthScreen('login');
  return false;
}

if ($('#appShell') || $('#authShell')) {
  syncInitialSessionUI();
}

// Global initialization
document.addEventListener('DOMContentLoaded', () => {
  // Mobile menu toggle
  const mobileBtn = $('#mobileMenu');
  const sidebar = $('#sidebar');
  if (mobileBtn && sidebar) {
    mobileBtn.addEventListener('click', () => sidebar.classList.toggle('open'));
  }

  // Logout buttons
  const logoutAction = () => {
    localStorage.setItem('fcip_logged_out', '1');
    sessionStorage.setItem('fcip_logged_out', '1');
    clearAuth();
    toast('Anda telah keluar dari platform.', 'ok');
    showAuthScreen('login');
    if (window.location.pathname !== '/' && window.location.pathname !== '/dashboard') {
      setTimeout(() => {
        window.location.href = '/';
      }, 350);
    }
  };

  const topLogout = $('#topLogoutBtn');
  const sideLogout = $('#sidebarLogoutBtn');
  if (topLogout) topLogout.addEventListener('click', logoutAction);
  if (sideLogout) sideLogout.addEventListener('click', logoutAction);

  // Wire navigation buttons with data-go attribute
  $$('[data-go]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const target = btn.dataset.go;
      const requiredView = target === 'alert-detail' ? 'alerts' : target;
      if (currentUser && !canAccessView(requiredView)) {
        toast('Akses ditolak untuk peran sesi Anda saat ini.', 'err');
        return;
      }
      if (target === 'alert-detail') window.location.href = '/alerts';
      else if (target === 'alerts') window.location.href = '/alerts';
      else if (target === 'cases') window.location.href = '/cases';
      else if (target === 'operations') window.location.href = '/operations';
      else if (target === 'reporting') window.location.href = '/reporting';
      else if (target === 'governance') window.location.href = '/governance';
      else if (target === 'dashboard') window.location.href = '/dashboard';
      else window.location.href = '/' + target;
    });
  });

  // Modal backdrop click & cancel
  const backdrop = $('#modalBackdrop');
  if (backdrop) {
    backdrop.addEventListener('click', e => {
      if (e.target === backdrop) closeModal();
    });
  }
  const cancelModalBtn = $('#cancelModal');
  if (cancelModalBtn) cancelModalBtn.addEventListener('click', closeModal);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeModal();
  });

  // Check stored session
  if (syncInitialSessionUI()) {
    syncWorkspaceBadges();
  }

  $('#notificationButton')?.addEventListener('click', async () => {
    await syncWorkspaceBadges();
    const { alert_accounts, active_cases, pending_users } = lastWorkspaceBadges;
    const parts = [
      `${alert_accounts} akun alert kritis`,
      `${active_cases} kasus aktif`,
    ];
    if (getCurrentRoleKey() === 'admin') {
      parts.push(`${pending_users} registrasi menunggu`);
    }
    toast(`Notifikasi Workspace: ${parts.join(' · ')}`, 'info');
  });

  // Auth login form
  const loginForm = $('#loginForm');
  if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      setAuthAlert('');
      const email = $('#loginEmail')?.value.trim();
      const password = $('#loginPassword')?.value;
      const remember = $('#rememberMe')?.checked ?? true;

      try {
        const res = await API.login(email, password);
        if (res.ok && res.token) {
          saveAuth(res.token, res.user, remember);
          hideAuthScreen();
          updateUserUI();
          syncWorkspaceBadges();
          toast(`Selamat datang, ${res.user.full_name || res.user.role}!`, 'ok');
          if (typeof window.onAuthSuccess === 'function') {
            window.onAuthSuccess();
          }
          window.dispatchEvent(new CustomEvent('fcip:auth-success', { detail: res.user }));
        } else {
          setAuthAlert(res.error || 'Autentikasi gagal.');
        }
      } catch (err) {
        setAuthAlert(err.error || 'Gagal tersambung ke server.');
      }
    });
  }

  // Auth box toggles
  const wireClick = (selectors, action) => {
    selectors.forEach(sel => $(sel)?.addEventListener('click', action));
  };
  wireClick(['#toRegisterBtn', '#toRegisterLink'], () => showAuthScreen('register'));
  wireClick(['#toForgotBtn', '#toForgotLink'], () => showAuthScreen('forgot'));
  wireClick(['#toLoginFromReg', '#backToLoginFromReg'], () => showAuthScreen('login'));
  wireClick(['#toLoginFromForgot', '#backToLoginFromForgot'], () => showAuthScreen('login'));

  // Password visibility toggles
  $('#toggleLoginPassword')?.addEventListener('click', () => {
    const inp = $('#loginPassword');
    if (inp) inp.type = inp.type === 'password' ? 'text' : 'password';
  });
  $('#toggleRegPassword')?.addEventListener('click', () => {
    const inp = $('#regPassword');
    if (inp) inp.type = inp.type === 'password' ? 'text' : 'password';
  });

  // Registration Form & real-time duplicate name/email check
  const regForm = $('#registerForm');
  if (regForm) {
    const regNameEl = $('#regFullName');
    const regEmailEl = $('#regEmail');
    const regSubmitBtn = $('#registerSubmitBtn');
    const regAvailState = {
      nameExists: false,
      emailExists: false,
      lastCheckedName: '',
      lastCheckedEmail: '',
      seq: 0
    };
    let regAvailTimer = null;

    const setRegFieldError = (inputEl, errorSel, msg) => {
      const errEl = $(errorSel);
      if (inputEl) inputEl.classList.toggle('field-invalid', Boolean(msg));
      if (errEl) {
        if (msg) {
          errEl.textContent = msg;
          errEl.style.display = 'block';
        } else {
          errEl.textContent = '';
          errEl.style.display = 'none';
        }
      }
    };

    const syncRegSubmitDisabled = () => {
      if (regSubmitBtn) {
        regSubmitBtn.disabled = Boolean(regAvailState.nameExists || regAvailState.emailExists);
      }
    };

    const applyAvailabilityResult = (nameVal, emailVal, nameExists, emailExists) => {
      const curName = (regNameEl?.value || '').trim().toLowerCase();
      const curEmail = (regEmailEl?.value || '').trim().toLowerCase();
      if (curName === nameVal.toLowerCase()) {
        regAvailState.nameExists = Boolean(nameExists);
        regAvailState.lastCheckedName = curName;
        setRegFieldError(
          regNameEl,
          '#regFullNameError',
          nameExists ? 'Nama lengkap sudah terdaftar. Gunakan nama lain.' : ''
        );
      }
      if (curEmail === emailVal.toLowerCase()) {
        regAvailState.emailExists = Boolean(emailExists);
        regAvailState.lastCheckedEmail = curEmail;
        setRegFieldError(
          regEmailEl,
          '#regEmailError',
          emailExists ? 'Email institusi sudah terdaftar. Gunakan email lain.' : ''
        );
      }
      syncRegSubmitDisabled();
    };

    const runAvailabilityCheck = async () => {
      const nameVal = (regNameEl?.value || '').trim();
      const emailVal = (regEmailEl?.value || '').trim().toLowerCase();

      if (!nameVal) {
        regAvailState.nameExists = false;
        regAvailState.lastCheckedName = '';
        setRegFieldError(regNameEl, '#regFullNameError', '');
      }
      if (!emailVal) {
        regAvailState.emailExists = false;
        regAvailState.lastCheckedEmail = '';
        setRegFieldError(regEmailEl, '#regEmailError', '');
      }
      syncRegSubmitDisabled();
      if (!nameVal && !emailVal) return;

      const reqSeq = ++regAvailState.seq;
      try {
        const res = await API.checkRegisterAvailability(nameVal, emailVal);
        if (reqSeq !== regAvailState.seq) return;
        if (res && res.ok) {
          applyAvailabilityResult(nameVal, emailVal, res.name_exists, res.email_exists);
        }
      } catch (err) {
        // Ignore transient network errors during live check; server will validate on submit
      }
    };

    const scheduleAvailabilityCheck = () => {
      clearTimeout(regAvailTimer);
      regAvailTimer = setTimeout(runAvailabilityCheck, 250);
    };

    regNameEl?.addEventListener('input', () => {
      regAvailState.nameExists = false;
      setRegFieldError(regNameEl, '#regFullNameError', '');
      syncRegSubmitDisabled();
      scheduleAvailabilityCheck();
    });
    regNameEl?.addEventListener('blur', runAvailabilityCheck);

    regEmailEl?.addEventListener('input', () => {
      regAvailState.emailExists = false;
      setRegFieldError(regEmailEl, '#regEmailError', '');
      syncRegSubmitDisabled();
      scheduleAvailabilityCheck();
    });
    regEmailEl?.addEventListener('blur', runAvailabilityCheck);

    regForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      setRegisterAlert('');

      const fullName = (regNameEl?.value || '').trim();
      const email = (regEmailEl?.value || '').trim().toLowerCase();
      const password = $('#regPassword')?.value || '';
      const confirmPassword = $('#regConfirmPassword')?.value || '';

      if (password !== confirmPassword) {
        setRegisterAlert('Konfirmasi kata sandi tidak cocok dengan kata sandi.');
        return;
      }

      if (
        fullName.toLowerCase() !== regAvailState.lastCheckedName ||
        email !== regAvailState.lastCheckedEmail
      ) {
        await runAvailabilityCheck();
      }
      if (regAvailState.nameExists || regAvailState.emailExists) {
        setRegisterAlert('Pendaftaran tidak dapat dilanjutkan karena nama atau email sudah terdaftar.');
        return;
      }

      const payload = {
        full_name: fullName,
        email,
        password,
        requested_role: $('#regRole')?.value
      };
      try {
        const res = await API.register(payload);
        if (res.ok) {
          regForm.reset();
          regAvailState.nameExists = false;
          regAvailState.emailExists = false;
          regAvailState.lastCheckedName = '';
          regAvailState.lastCheckedEmail = '';
          setRegFieldError(regNameEl, '#regFullNameError', '');
          setRegFieldError(regEmailEl, '#regEmailError', '');
          syncRegSubmitDisabled();
          setRegisterAlert('');
          toast('Pendaftaran berhasil! Akun menunggu persetujuan Administrator.', 'ok');
          showAuthScreen('login');
        } else {
          if (res.name_exists || res.email_exists) {
            applyAvailabilityResult(fullName, email, res.name_exists, res.email_exists);
          }
          setRegisterAlert(res.error || 'Pendaftaran gagal.');
        }
      } catch (err) {
        if (err && (err.name_exists || err.email_exists)) {
          applyAvailabilityResult(fullName, email, err.name_exists, err.email_exists);
        }
        setRegisterAlert((err && err.error) || 'Gagal tersambung ke server.');
      }
    });
  }
});

window.FCIP_GLOBAL = {
  getStoredAuth,
  saveAuth,
  clearAuth,
  updateUserUI,
  normalizeRoleKey,
  getCurrentRoleKey,
  canAccessView,
  enforceCurrentRouteAccess,
  showAuthScreen,
  hideAuthScreen,
  openModal,
  closeModal,
  toast,
  syncWorkspaceBadges,
  rupiah,
  idr,
  escapeHtml
};
