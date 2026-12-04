/**
 * static/js/ui.js
 * ---------------
 * PRMAMS Reusable UI & Animation Utilities
 *
 * Exports:
 *   apiFetch(url, opts)         — fetch with Bearer token + 401 redirect
 *   countUp(el, target, opts)   — animated KPI counter
 *   buildSkeleton(type, count)  — skeleton loader HTML
 *   toast(message, type)        — toast notification
 *   openModal(config)           — modal dialog
 *   closeModal()                — close open modal
 */

// Re-export apiFetch from auth so view modules only need to import from ui.js
export { apiFetch } from './auth.js';

// ============================================================
//  Authenticated Blob Download Helper
// ============================================================

/**
 * Fetch a URL with Bearer auth and trigger a file-save dialog.
 *
 * @param {string} url      - API endpoint that returns binary / text data.
 * @param {string} filename - Suggested filename for the saved file.
 */
export async function downloadBlob(url, filename) {
  try {
    const { apiFetch: _apiFetch } = await import('./auth.js'); // avoid circular import
    const res = await _apiFetch(url);
    if (!res.ok) {
      const msg = await res.text().catch(() => `HTTP ${res.status}`);
      throw new Error(msg);
    }
    const blob = await res.blob();
    const objectUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objectUrl;
    a.download = filename;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(objectUrl);
  } catch (err) {
    // Import toast lazily to avoid circular dependency issues
    console.error('downloadBlob failed:', err);
    // Surface error via toast if available
    const toastEl = document.getElementById('toast-container');
    if (toastEl) {
      const div = document.createElement('div');
      div.className = 'toast error';
      div.textContent = `Download failed: ${err.message}`;
      toastEl.appendChild(div);
      setTimeout(() => div.remove(), 4000);
    }
  }
}

// ============================================================
//  Animated KPI Counter
// ============================================================

/**
 * Animate a numeric value from 0 to `target` inside `el`.
 *
 * @param {HTMLElement} el      - Element whose textContent is updated.
 * @param {number}      target  - Destination number.
 * @param {object}      opts
 * @param {number}      opts.duration   - ms, default 900
 * @param {number}      opts.decimals   - decimal places, default 0
 * @param {string}      opts.suffix     - appended string e.g. '%'
 * @param {string}      opts.prefix     - prepended string e.g. '$'
 */
export function countUp(el, target, opts = {}) {
  if (!el) return;

  // Respect reduced-motion preference
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (prefersReduced) {
    const { decimals = 0, suffix = '', prefix = '' } = opts;
    el.textContent = prefix + target.toFixed(decimals) + suffix;
    return;
  }

  const { duration = 900, decimals = 0, suffix = '', prefix = '' } = opts;
  const start = performance.now();
  const from = 0;

  function step(now) {
    const elapsed = now - start;
    const progress = Math.min(elapsed / duration, 1);
    // Ease out cubic
    const ease = 1 - Math.pow(1 - progress, 3);
    const current = from + (target - from) * ease;
    el.textContent = prefix + current.toFixed(decimals) + suffix;
    if (progress < 1) requestAnimationFrame(step);
  }

  requestAnimationFrame(step);
}


// ============================================================
//  Skeleton Loader Builder
// ============================================================

/**
 * Return an HTML string of skeleton placeholder elements.
 *
 * @param {'kpi'|'chart'|'table-row'|'text'} type
 * @param {number} count - how many to generate
 * @returns {string} HTML string
 */
export function buildSkeleton(type, count = 1) {
  const items = [];

  for (let i = 0; i < count; i++) {
    switch (type) {
      case 'kpi':
        items.push(`
          <div class="card" style="padding:18px 20px;">
            <div class="skeleton skeleton-text" style="width:60%;margin-bottom:12px;"></div>
            <div class="skeleton skeleton-title" style="width:40%;"></div>
            <div class="skeleton skeleton-text" style="width:50%;margin-top:8px;"></div>
          </div>`);
        break;
      case 'chart':
        items.push(`<div class="skeleton skeleton-chart"></div>`);
        break;
      case 'table-row':
        items.push(`
          <tr>
            <td><div class="skeleton skeleton-text" style="width:80px;"></div></td>
            <td><div class="skeleton skeleton-text" style="width:150px;"></div></td>
            <td><div class="skeleton skeleton-text" style="width:60px;"></div></td>
            <td><div class="skeleton skeleton-text" style="width:40px;"></div></td>
            <td><div class="skeleton skeleton-text" style="width:60px;"></div></td>
          </tr>`);
        break;
      case 'text':
      default:
        items.push(`<div class="skeleton skeleton-text" style="width:${70 + Math.random() * 30}%;"></div>`);
    }
  }

  return items.join('');
}


// ============================================================
//  Toast Notifications
// ============================================================

let _toastContainer = null;

function getToastContainer() {
  if (!_toastContainer) {
    _toastContainer = document.getElementById('toast-container');
  }
  return _toastContainer;
}

/**
 * Show a toast notification.
 *
 * @param {string} message
 * @param {'success'|'error'|'info'|'warning'} type
 * @param {number} duration — ms before auto-dismiss, default 3800
 */
export function toast(message, type = 'info', duration = 3800) {
  const container = getToastContainer();
  if (!container) return;

  const iconMap = {
    success: 'check-circle',
    error:   'x-circle',
    info:    'info',
    warning: 'alert-triangle',
  };

  const colorMap = {
    success: '#10B981',
    error:   '#EF4444',
    info:    '#3B82F6',
    warning: '#F59E0B',
  };

  const toastEl = document.createElement('div');
  toastEl.className = `toast ${type}`;
  toastEl.setAttribute('role', 'alert');
  toastEl.innerHTML = `
    <span class="toast-icon" style="color:${colorMap[type]}">
      <i data-lucide="${iconMap[type]}" width="16" height="16"></i>
    </span>
    <span class="toast-msg">${message}</span>
    <span class="toast-close" aria-label="Dismiss notification">
      <i data-lucide="x" width="14" height="14"></i>
    </span>`;

  container.appendChild(toastEl);

  // Render Lucide icons inside this toast
  if (window.lucide) window.lucide.createIcons({ nodes: [toastEl] });

  const dismiss = () => {
    toastEl.classList.add('removing');
    toastEl.addEventListener('animationend', () => toastEl.remove(), { once: true });
  };

  toastEl.querySelector('.toast-close').addEventListener('click', dismiss);
  setTimeout(dismiss, duration);
}


// ============================================================
//  Modal Dialog Helper
// ============================================================

let _activeModal = null;

/**
 * Open a modal dialog.
 *
 * @param {object} config
 * @param {string} config.title
 * @param {string} config.bodyHTML
 * @param {Array}  config.buttons  — [{label, type, onClick}]
 * @param {Function} [config.onClose]
 */
export function openModal({ title, bodyHTML, buttons = [], onClose } = {}) {
  closeModal(); // close any existing

  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.id = '_prmams-modal-overlay';

  const btnsHTML = buttons.map(b => `
    <button class="btn btn-${b.type || 'secondary'}" data-action="${b.label}">${b.label}</button>
  `).join('');

  overlay.innerHTML = `
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="_modal-title">
      <div class="modal-header">
        <span class="modal-title" id="_modal-title">${title}</span>
        <span class="modal-close" role="button" aria-label="Close modal" tabindex="0">
          <i data-lucide="x" width="18" height="18"></i>
        </span>
      </div>
      <div class="modal-body">${bodyHTML}</div>
      ${btnsHTML ? `<div class="modal-footer">${btnsHTML}</div>` : ''}
    </div>`;

  document.body.appendChild(overlay);
  if (window.lucide) window.lucide.createIcons({ nodes: [overlay] });

  const close = () => { closeModal(); onClose?.(); };

  overlay.querySelector('.modal-close').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });

  buttons.forEach(btn => {
    overlay.querySelector(`[data-action="${btn.label}"]`)
      ?.addEventListener('click', () => { btn.onClick?.(); });
  });

  _activeModal = overlay;
}

/** Close the currently open modal. */
export function closeModal() {
  if (_activeModal) {
    _activeModal.remove();
    _activeModal = null;
  }
}


// ============================================================
//  View Fade-in helper
// ============================================================

/**
 * Apply view fade-in animation to a container element.
 * @param {HTMLElement} el
 */
export function animateViewIn(el) {
  if (!el) return;
  el.classList.remove('view');
  // Force reflow
  void el.offsetWidth;
  el.classList.add('view');
}


// ============================================================
//  Severity badge HTML helper
// ============================================================

/**
 * Return a styled badge HTML string for a severity level.
 * @param {'Low'|'Medium'|'High'|'Critical'} severity
 * @returns {string}
 */
export function severityBadge(severity) {
  const cls = {
    Low:      'badge-low',
    Medium:   'badge-medium',
    High:     'badge-high',
    Critical: 'badge-critical',
  }[severity] || 'badge-medium';
  return `<span class="badge ${cls}">${severity}</span>`;
}


// ============================================================
//  Severity dot color helper
// ============================================================

export function severityColor(severity) {
  return {
    Low:      '#10B981',
    Medium:   '#F59E0B',
    High:     '#F97316',
    Critical: '#EF4444',
  }[severity] || '#94A3B8';
}
