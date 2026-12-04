/**
 * static/js/auth.js
 * -----------------
 * PRMAMS Authentication Gate
 *
 * - Checks localStorage for a valid token on load
 * - If none, renders the Login / Sign-Up card and blocks the app-shell
 * - After login success, shows the app-shell and stores credentials
 * - Provides: initAuth(), getToken(), getUser(), logout(), apiFetch()
 */

// ============================================================
//  Storage keys
// ============================================================

const TOKEN_KEY = 'prmams_token';
const USER_KEY  = 'prmams_user';

// ============================================================
//  Public accessors
// ============================================================

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function getUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
  } catch {
    return null;
  }
}

export function isAdmin() {
  return getUser()?.role === 'admin';
}

export function logout() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  _showAuth();
}

// ============================================================
//  apiFetch – auto-attaches Bearer token, handles 401
// ============================================================

/**
 * Drop-in replacement for fetch() that automatically attaches the
 * Authorization header and redirects to the login screen on 401.
 *
 * @param {string} url
 * @param {RequestInit} [options]
 * @returns {Promise<Response>}
 */
export async function apiFetch(url, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    logout();
    throw new Error('Session expired — please log in again.');
  }
  return res;
}

// ============================================================
//  Initialise Auth Gate
// ============================================================

export function initAuth() {
  const token = getToken();
  const user  = getUser();

  if (token && user) {
    // Silently verify token is not expired by decoding payload
    if (_tokenExpired(token)) {
      logout();
      return;
    }
    _showApp(user);
  } else {
    _showAuth();
  }
}

function _tokenExpired(token) {
  try {
    const b64 = token.split('.')[0];
    const pad = b64.length % 4 === 0 ? '' : '='.repeat(4 - b64.length % 4);
    const json = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + pad);
    const payload = JSON.parse(json);
    return (payload.exp || 0) < (Date.now() / 1000);
  } catch {
    return true;
  }
}

// ============================================================
//  Show / hide layers
// ============================================================

function _showAuth() {
  document.getElementById('app-shell')?.classList.add('hidden');
  _renderAuthCard();
}

function _showApp(user) {
  document.getElementById('auth-overlay')?.remove();
  const shell = document.getElementById('app-shell');
  if (shell) shell.classList.remove('hidden');
  _applyRoleUI(user);
  // Dispatch a custom event so app.js can init
  document.dispatchEvent(new CustomEvent('prmams:authed', { detail: user }));
}

// ============================================================
//  Role-based UI enforcement
// ============================================================

function _applyRoleUI(user) {
  // Inject user info into sidebar footer
  const footerEl = document.querySelector('.sidebar-footer');
  if (footerEl) {
    const roleCls  = user.role === 'admin' ? 'role-badge-admin' : 'role-badge-user';
    const roleText = user.role === 'admin' ? 'Admin' : 'Analyst';
    footerEl.innerHTML = `
      <div class="sidebar-user">
        <div class="sidebar-user-name">${_esc(user.full_name)}</div>
        <div class="sidebar-user-meta">
          <span class="role-badge ${roleCls}">${roleText}</span>
          ${user.role === 'admin'
            ? `<button class="btn-link manage-users-btn" id="manage-users-btn">Manage Users</button>`
            : ''}
        </div>
        <button class="sidebar-logout-btn" id="sidebar-logout-btn">
          <span class="nav-icon" data-lucide="log-out" style="width:14px;height:14px"></span>
          Logout
        </button>
      </div>
      <div class="sidebar-version">v2.0.0 · PRMAMS</div>`;
    if (window.lucide) window.lucide.createIcons({ nodes: [footerEl] });
    document.getElementById('sidebar-logout-btn')?.addEventListener('click', logout);
    document.getElementById('manage-users-btn')?.addEventListener('click', _showManageUsersModal);
  }

  // Hide admin-only action buttons for non-admin users
  if (user.role !== 'admin') {
    document.querySelectorAll('[data-admin-only]').forEach(el => {
      el.style.display = 'none';
    });
  }
}

// ============================================================
//  Manage Users modal (Admin only)
// ============================================================

async function _showManageUsersModal() {
  // Lazy import to avoid circular dep
  const { openModal } = await import('./ui.js');
  openModal({
    title: 'Manage Users',
    bodyHTML: `<div id="users-modal-body" style="min-height:80px;">
      <div style="color:#94A3B8;font-size:0.85rem;">Loading…</div></div>`,
  });
  try {
    const res  = await apiFetch('/api/auth/users');
    const users = await res.json();
    const rows = users.map(u => `
      <tr>
        <td>${_esc(u.username)}</td>
        <td>${_esc(u.full_name)}</td>
        <td>${_esc(u.email)}</td>
        <td><span class="role-badge ${u.role === 'admin' ? 'role-badge-admin' : 'role-badge-user'}">${u.role}</span></td>
        <td style="color:#94A3B8;font-size:0.78rem;">${_esc(u.created_at || '')}</td>
      </tr>`).join('');
    document.getElementById('users-modal-body').innerHTML = `
      <table style="width:100%;border-collapse:collapse;font-size:0.82rem;">
        <thead><tr style="border-bottom:1px solid #e5e7eb;color:#94A3B8;">
          <th style="text-align:left;padding:4px 8px">Username</th>
          <th style="text-align:left;padding:4px 8px">Full Name</th>
          <th style="text-align:left;padding:4px 8px">Email</th>
          <th style="text-align:left;padding:4px 8px">Role</th>
          <th style="text-align:left;padding:4px 8px">Created</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  } catch (e) {
    document.getElementById('users-modal-body').innerHTML =
      `<div style="color:#EF4444">Failed to load users: ${_esc(e.message)}</div>`;
  }
}

// ============================================================
//  Auth card rendering
// ============================================================

function _renderAuthCard() {
  // Remove any existing overlay
  document.getElementById('auth-overlay')?.remove();

  const overlay = document.createElement('div');
  overlay.id = 'auth-overlay';
  overlay.className = 'auth-overlay';

  overlay.innerHTML = `
    <div class="auth-card">
      <!-- Logo -->
      <div class="auth-logo">
        <div class="auth-logo-icon">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2L2 7l10 5 10-5-10-5z"/>
            <path d="M2 17l10 5 10-5"/>
            <path d="M2 12l10 5 10-5"/>
          </svg>
        </div>
        <div>
          <div class="auth-logo-text">PRMAMS</div>
          <div class="auth-logo-sub">Risk Management Platform</div>
        </div>
      </div>

      <!-- Tabs -->
      <div class="auth-tabs" role="tablist">
        <button class="auth-tab active" id="tab-login" role="tab" aria-selected="true" aria-controls="panel-login">Sign In</button>
        <button class="auth-tab" id="tab-register" role="tab" aria-selected="false" aria-controls="panel-register">Create Account</button>
      </div>

      <!-- Login panel -->
      <div id="panel-login" class="auth-panel" role="tabpanel">
        <div class="demo-buttons">
          <span class="demo-label">Quick fill:</span>
          <button class="demo-btn" id="demo-admin-btn">Demo Admin</button>
          <button class="demo-btn" id="demo-analyst-btn">Demo Analyst</button>
        </div>
        <form id="login-form" novalidate>
          <div class="auth-field">
            <label for="login-username">Username</label>
            <input id="login-username" type="text" autocomplete="username" placeholder="admin" required />
          </div>
          <div class="auth-field">
            <label for="login-password">Password</label>
            <input id="login-password" type="password" autocomplete="current-password" placeholder="••••••••" required />
          </div>
          <div class="auth-error" id="login-error" aria-live="polite"></div>
          <button class="auth-submit-btn" type="submit" id="login-btn">Sign In</button>
        </form>
      </div>

      <!-- Register panel (hidden initially) -->
      <div id="panel-register" class="auth-panel hidden" role="tabpanel">
        <form id="register-form" novalidate>
          <div class="auth-field">
            <label for="reg-username">Username</label>
            <input id="reg-username" type="text" autocomplete="username" placeholder="jsmith" required />
          </div>
          <div class="auth-field">
            <label for="reg-fullname">Full Name</label>
            <input id="reg-fullname" type="text" autocomplete="name" placeholder="Jane Smith" required />
          </div>
          <div class="auth-field">
            <label for="reg-email">Email</label>
            <input id="reg-email" type="email" autocomplete="email" placeholder="jane@company.com" required />
          </div>
          <div class="auth-field">
            <label for="reg-password">Password <span style="color:#94A3B8;font-size:0.78rem;">(min 6 chars)</span></label>
            <input id="reg-password" type="password" autocomplete="new-password" placeholder="••••••••" required />
          </div>
          <div class="auth-error" id="register-error" aria-live="polite"></div>
          <div class="auth-success" id="register-success" aria-live="polite"></div>
          <button class="auth-submit-btn" type="submit" id="register-btn">Create Account</button>
          <p class="auth-note">New accounts are created with <strong>Analyst</strong> role.</p>
        </form>
      </div>
    </div>`;

  document.body.appendChild(overlay);
  _bindAuthCard(overlay);
}


function _bindAuthCard(overlay) {
  // Tab switching
  const tabLogin    = overlay.querySelector('#tab-login');
  const tabRegister = overlay.querySelector('#tab-register');
  const panelLogin  = overlay.querySelector('#panel-login');
  const panelReg    = overlay.querySelector('#panel-register');

  function _activateTab(which) {
    const isLogin = which === 'login';
    tabLogin.classList.toggle('active', isLogin);
    tabRegister.classList.toggle('active', !isLogin);
    tabLogin.setAttribute('aria-selected', String(isLogin));
    tabRegister.setAttribute('aria-selected', String(!isLogin));
    panelLogin.classList.toggle('hidden', !isLogin);
    panelReg.classList.toggle('hidden', isLogin);
  }

  tabLogin.addEventListener('click', () => _activateTab('login'));
  tabRegister.addEventListener('click', () => _activateTab('register'));

  // Demo fill buttons
  overlay.querySelector('#demo-admin-btn').addEventListener('click', () => {
    overlay.querySelector('#login-username').value = 'admin';
    overlay.querySelector('#login-password').value = 'Admin@123';
  });
  overlay.querySelector('#demo-analyst-btn').addEventListener('click', () => {
    overlay.querySelector('#login-username').value = 'analyst';
    overlay.querySelector('#login-password').value = 'User@123';
  });

  // Login form
  overlay.querySelector('#login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn      = overlay.querySelector('#login-btn');
    const errorEl  = overlay.querySelector('#login-error');
    const username = overlay.querySelector('#login-username').value.trim();
    const password = overlay.querySelector('#login-password').value;
    errorEl.textContent = '';

    if (!username || !password) {
      errorEl.textContent = 'Please enter your username and password.';
      return;
    }

    btn.disabled = true;
    btn.textContent = 'Signing in…';

    try {
      const res  = await fetch('/api/auth/login', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ username, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        errorEl.textContent = data.detail || 'Login failed. Check your credentials.';
        return;
      }
      localStorage.setItem(TOKEN_KEY, data.access_token);
      localStorage.setItem(USER_KEY,  JSON.stringify(data.user));
      _showApp(data.user);
    } catch (err) {
      errorEl.textContent = 'Network error. Please try again.';
    } finally {
      btn.disabled = false;
      btn.textContent = 'Sign In';
    }
  });

  // Register form
  overlay.querySelector('#register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn       = overlay.querySelector('#register-btn');
    const errorEl   = overlay.querySelector('#register-error');
    const successEl = overlay.querySelector('#register-success');
    errorEl.textContent   = '';
    successEl.textContent = '';

    const username  = overlay.querySelector('#reg-username').value.trim();
    const full_name = overlay.querySelector('#reg-fullname').value.trim();
    const email     = overlay.querySelector('#reg-email').value.trim();
    const password  = overlay.querySelector('#reg-password').value;

    if (!username || !full_name || !email || !password) {
      errorEl.textContent = 'All fields are required.';
      return;
    }
    if (password.length < 6) {
      errorEl.textContent = 'Password must be at least 6 characters.';
      return;
    }

    btn.disabled    = true;
    btn.textContent = 'Creating account…';

    try {
      const res  = await fetch('/api/auth/register', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ username, full_name, email, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        errorEl.textContent = data.detail || 'Registration failed.';
        return;
      }
      successEl.textContent = `Account '${username}' created! You can now sign in.`;
      overlay.querySelector('#reg-username').value  = '';
      overlay.querySelector('#reg-fullname').value  = '';
      overlay.querySelector('#reg-email').value     = '';
      overlay.querySelector('#reg-password').value  = '';
      // Switch to login tab after short delay
      setTimeout(() => {
        overlay.querySelector('#tab-login').click();
        overlay.querySelector('#login-username').value = username;
      }, 1200);
    } catch (err) {
      errorEl.textContent = 'Network error. Please try again.';
    } finally {
      btn.disabled    = false;
      btn.textContent = 'Create Account';
    }
  });
}

// ============================================================
//  Utility
// ============================================================

function _esc(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
