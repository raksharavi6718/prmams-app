/**
 * static/js/mitigations.js
 * ------------------------
 * Mitigation Management view.
 *
 * Consumes:
 *   GET  /api/mitigations          → list (supports search, status, project_id filters)
 *   GET  /api/analytics/mitigations → { total_mitigations, status_counts, avg_effectiveness_score, avg_reduction_pct, ... }
 *   GET  /api/analytics/heatmap     → used for before/after chart via analytics deep endpoint
 *   GET  /api/projects              → for project filter dropdown
 *   GET  /api/risks                 → for risk dropdown in create/edit modal
 *   POST /api/mitigations           → create
 *   PUT  /api/mitigations/{id}      → update
 *   DEL  /api/mitigations/{id}      → delete
 */

import { toast, openModal, closeModal, buildSkeleton, animateViewIn, severityBadge, countUp, apiFetch } from './ui.js';

// ─── Shared state ─────────────────────────────────────────────────────────

let _search    = '';
let _status    = '';
let _projectId = '';
let _searchTimer = null;

function _escape(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ─── Main render entry point ───────────────────────────────────────────────

export async function renderMitigations(container) {
  container.innerHTML = `
    <div class="view" id="mit-view">
      <!-- KPI strip -->
      <div class="kpi-grid" id="mit-kpi-grid" style="margin-bottom:16px">
        ${buildSkeleton('kpi', 6)}
      </div>

      <!-- Before-vs-After Chart -->
      <div class="card" style="margin-bottom:16px" id="mit-chart-card">
        <div class="card-header">
          <span class="card-title">Before vs After Risk Exposure</span>
          <span style="font-size:0.75rem;color:var(--text-muted)">Original vs Residual by Project</span>
        </div>
        <div class="card-body">
          <div class="skeleton skeleton-chart" id="mit-chart-skeleton"></div>
          <div id="mit-chart-wrap" style="display:none"><div id="mit-chart" style="width:100%;height:320px"></div></div>
        </div>
      </div>

      <!-- Toolbar -->
      <div class="view-toolbar" style="margin-bottom:12px">
        <div class="toolbar-left">
          <div class="search-wrap">
            <i class="search-icon" data-lucide="search" width="14" height="14"></i>
            <input class="search-input" id="mit-search" placeholder="Search mitigations…" value="" autocomplete="off" />
          </div>
          <select class="filter-select" id="mit-status-filter">
            <option value="">All Statuses</option>
            <option value="Pending">Pending</option>
            <option value="In Progress">In Progress</option>
            <option value="Completed">Completed</option>
            <option value="Overdue">Overdue</option>
          </select>
          <select class="filter-select" id="mit-project-filter">
            <option value="">All Projects</option>
          </select>
        </div>
        <div class="toolbar-right">
          <button class="btn btn-primary" id="mit-new-btn">
            <i data-lucide="plus" width="14" height="14"></i>
            New Mitigation
          </button>
        </div>
      </div>

      <!-- Table -->
      <div class="table-card" id="mit-table-card">
        <table class="data-table" id="mit-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Action</th>
              <th>Risk / Project</th>
              <th>Assigned To</th>
              <th>Deadline</th>
              <th>Progress</th>
              <th>Status</th>
              <th class="col-stats">Effectiveness</th>
              <th class="col-stats">Score</th>
              <th class="col-actions">Actions</th>
            </tr>
          </thead>
          <tbody id="mit-tbody">
            ${buildSkeleton('table-row', 6)}
          </tbody>
        </table>
      </div>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);

  // Load everything in parallel
  await Promise.all([
    _loadKPIs(container),
    _loadChart(container),
    _loadProjectsFilter(container),
    _loadTable(container),
  ]);

  _bindToolbar(container);
}

// ─── KPI strip ────────────────────────────────────────────────────────────

async function _loadKPIs(container) {
  const grid = container.querySelector('#mit-kpi-grid');
  try {
    const res = await apiFetch('/api/analytics/mitigations');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const d = await res.json();
    const sc = d.status_counts ?? {};

    grid.innerHTML = `
      ${_kpi('Pending',    sc.Pending    ?? 0, 'clock',         '#F59E0B', '#FEF3C7')}
      ${_kpi('In Progress',sc['In Progress'] ?? 0, 'loader-2', '#3B82F6', '#DBEAFE')}
      ${_kpi('Completed',  sc.Completed  ?? 0, 'check-circle',  '#10B981', '#D1FAE5')}
      ${_kpi('Overdue',    sc.Overdue    ?? 0, 'alert-triangle','#EF4444', '#FEE2E2', true)}
      ${_kpi('Avg Effectiveness', d.avg_effectiveness_score != null ? `${d.avg_effectiveness_score}%` : '—', 'target', '#8B5CF6', '#EDE9FE')}
      ${_kpi('Score Reduction', d.avg_reduction_pct != null ? `${d.avg_reduction_pct}%` : '—', 'trending-down', '#10B981', '#D1FAE5')}`;

    if (window.lucide) window.lucide.createIcons({ nodes: [grid] });

    // Animate numeric counters
    grid.querySelectorAll('[data-countup]').forEach(el => {
      const val = parseFloat(el.dataset.countup);
      if (!isNaN(val)) countUp(el, val, { decimals: el.dataset.decimals ? +el.dataset.decimals : 0, suffix: el.dataset.suffix ?? '' });
    });
  } catch (err) {
    grid.innerHTML = `<div class="empty-state"><p>Failed to load KPIs: ${_escape(err.message)}</p></div>`;
  }
}

function _kpi(label, value, icon, iconColor, iconBg, warn = false) {
  const isNumeric = typeof value === 'number';
  const displayVal = isNumeric
    ? `<span class="kpi-card-value tabnum" data-countup="${value}">${value}</span>`
    : `<span class="kpi-card-value">${_escape(String(value))}</span>`;
  return `
    <div class="kpi-card${warn && value > 0 ? ' kpi-warn' : ''}">
      <div class="kpi-card-icon" style="background:${iconBg};color:${iconColor}">
        <i data-lucide="${icon}" width="18" height="18"></i>
      </div>
      <div class="kpi-card-label">${_escape(label)}</div>
      ${displayVal}
    </div>`;
}

// ─── Before-vs-After chart (Plotly) ───────────────────────────────────────

async function _loadChart(container) {
  const skeleton = container.querySelector('#mit-chart-skeleton');
  const wrap     = container.querySelector('#mit-chart-wrap');
  const chartDiv = container.querySelector('#mit-chart');

  try {
    // Use deep analytics endpoint for residual by project
    const res = await apiFetch('/api/analytics/overview');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const d = await res.json();
    const data = d.residual_by_project ?? [];

    skeleton.style.display = 'none';
    wrap.style.display = '';

    if (!window.Plotly || data.length === 0) {
      wrap.innerHTML = '<div class="empty-state" style="padding:40px"><p>No before/after data available.</p></div>';
      return;
    }

    const labels = data.map(r => _escape(r.project_id));
    const original = data.map(r => r.original_exposure ?? 0);
    const residual = data.map(r => r.residual_exposure ?? r.original_exposure ?? 0);

    const traces = [
      { x: labels, y: original, type: 'bar', name: 'Original Exposure', marker: { color: '#F97316' } },
      { x: labels, y: residual, type: 'bar', name: 'Residual Exposure',  marker: { color: '#10B981' } },
    ];

    const layout = {
      barmode: 'group',
      paper_bgcolor: 'rgba(0,0,0,0)',
      plot_bgcolor:  'rgba(0,0,0,0)',
      margin: { t: 20, r: 20, b: 60, l: 50 },
      font: { family: '-apple-system, "Segoe UI", system-ui, sans-serif', size: 12 },
      legend: { orientation: 'h', y: -0.2 },
      xaxis: { tickangle: -30 },
      yaxis: { title: 'Risk Exposure' },
    };

    window.Plotly.newPlot(chartDiv, traces, layout, { responsive: true, displayModeBar: false });
  } catch (err) {
    if (skeleton) skeleton.style.display = 'none';
    if (wrap) { wrap.style.display = ''; wrap.innerHTML = `<div class="empty-state" style="padding:40px"><p>Chart unavailable: ${_escape(err.message)}</p></div>`; }
  }
}

// ─── Project filter population ────────────────────────────────────────────

async function _loadProjectsFilter(container) {
  const sel = container.querySelector('#mit-project-filter');
  try {
    const res = await apiFetch('/api/projects');
    if (!res.ok) return;
    const projects = await res.json();
    (projects.projects ?? projects).forEach(p => {
      const opt = document.createElement('option');
      opt.value       = p.project_id;
      opt.textContent = p.project_name ?? p.project_id;
      sel.appendChild(opt);
    });
  } catch { /* silently ignore */ }
}

// ─── Table ────────────────────────────────────────────────────────────────

async function _loadTable(container) {
  const tbody = container.querySelector('#mit-tbody');
  const params = new URLSearchParams();
  if (_search)    params.set('search',     _search);
  if (_status)    params.set('status',     _status);
  if (_projectId) params.set('project_id', _projectId);

  try {
    const res = await apiFetch(`/api/mitigations/?${params}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const rows = await res.json();

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="10"><div class="empty-state" style="padding:32px">No mitigations found.</div></td></tr>`;
      return;
    }

    const today = new Date().toISOString().split('T')[0];

    tbody.innerHTML = rows.map(m => {
      const isOverdue = m.status !== 'Completed' && m.deadline && m.deadline < today;
      const deadlineClass = isOverdue ? 'mit-overdue-date' : '';
      const progress = m.progress ?? 0;
      const eff = m.effectiveness_score ?? 0;
      const origScore = m.original_risk_score ?? '—';
      const residScore = m.residual_risk_score ?? '—';

      return `
        <tr class="table-row-hover">
          <td><span class="tabnum small-id">${_escape(m.mitigation_id)}</span></td>
          <td>
            <div style="font-weight:600;max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${_escape(m.action_title)}">${_escape(m.action_title)}</div>
          </td>
          <td>
            <div style="font-size:0.8rem;font-weight:600">${_escape(m.risk_title ?? m.risk_id)}</div>
            <span class="small-id">${_escape(m.project_name ?? m.project_id ?? '')}</span>
          </td>
          <td><span style="font-size:0.82rem">${_escape(m.assigned_to)}</span></td>
          <td><span class="tabnum ${deadlineClass}">${_escape(m.deadline ?? '—')}${isOverdue ? ' <span class="badge badge-critical" style="font-size:0.65rem;padding:1px 5px">Overdue</span>' : ''}</span></td>
          <td>
            <div class="mit-progress-wrap">
              <div class="mit-progress-bar">
                <div class="mit-progress-fill" style="width:${progress}%;background:${_progressColor(progress)}"></div>
              </div>
              <span class="tabnum" style="font-size:0.75rem;color:var(--text-muted)">${progress}%</span>
            </div>
          </td>
          <td>${_mitStatusBadge(m.status)}</td>
          <td class="col-stats"><span class="tabnum">${eff}%</span></td>
          <td class="col-stats">
            <span class="mit-score-chip">
              <span class="tabnum" style="color:#EF4444">${_escape(String(origScore))}</span>
              <span style="color:var(--text-muted)">→</span>
              <span class="tabnum" style="color:#10B981">${_escape(String(residScore))}</span>
            </span>
          </td>
          <td class="col-actions">
            <button class="btn-icon" title="Edit" data-mit-edit="${_escape(m.mitigation_id)}"><i data-lucide="pencil" width="14" height="14"></i></button>
            <button class="btn-icon btn-icon-danger" title="Delete" data-mit-del="${_escape(m.mitigation_id)}" data-mit-del-title="${_escape(m.action_title)}"><i data-lucide="trash-2" width="14" height="14"></i></button>
          </td>
        </tr>`;
    }).join('');

    if (window.lucide) window.lucide.createIcons({ nodes: [tbody] });

    // Wire edit / delete
    tbody.querySelectorAll('[data-mit-edit]').forEach(btn => {
      btn.addEventListener('click', () => _openEditModal(container, btn.dataset.mitEdit));
    });
    tbody.querySelectorAll('[data-mit-del]').forEach(btn => {
      btn.addEventListener('click', () => _confirmDelete(container, btn.dataset.mitDel, btn.dataset.mitDelTitle));
    });
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="10"><div class="empty-state" style="padding:32px">Failed to load mitigations: ${_escape(err.message)}</div></td></tr>`;
  }
}

function _progressColor(pct) {
  if (pct >= 80) return '#10B981';
  if (pct >= 40) return '#F59E0B';
  return '#F97316';
}

function _mitStatusBadge(status) {
  const cls = {
    'Pending':     'badge-medium',
    'In Progress': 'badge-info',
    'Completed':   'badge-low',
    'Overdue':     'badge-critical',
  }[status] ?? 'badge-medium';
  return `<span class="badge ${cls}">${_escape(status)}</span>`;
}

// ─── Toolbar bindings ─────────────────────────────────────────────────────

function _bindToolbar(container) {
  const searchEl = container.querySelector('#mit-search');
  const statusEl = container.querySelector('#mit-status-filter');
  const projEl   = container.querySelector('#mit-project-filter');
  const newBtn   = container.querySelector('#mit-new-btn');

  searchEl?.addEventListener('input', () => {
    clearTimeout(_searchTimer);
    _searchTimer = setTimeout(() => {
      _search = searchEl.value.trim();
      _loadTable(container);
    }, 350);
  });

  statusEl?.addEventListener('change', () => {
    _status = statusEl.value;
    _loadTable(container);
  });

  projEl?.addEventListener('change', () => {
    _projectId = projEl.value;
    _loadTable(container);
  });

  newBtn?.addEventListener('click', () => _openCreateModal(container));
}

// ─── Full refresh helper ───────────────────────────────────────────────────

async function _refresh(container) {
  await Promise.all([
    _loadKPIs(container),
    _loadChart(container),
    _loadTable(container),
  ]);
}

// ─── Create Mitigation Modal ───────────────────────────────────────────────

async function _openCreateModal(container) {
  const bodyHTML = _buildMitigationForm(null);
  openModal({
    title: 'New Mitigation',
    bodyHTML,
    buttons: [
      { label: 'Cancel', type: 'secondary', onClick: () => closeModal() },
      { label: 'Create',  type: 'primary',   onClick: () => _submitCreate(container) },
    ],
  });
  if (window.lucide) window.lucide.createIcons({ nodes: [document.querySelector('.modal')] });
  await _populateRiskDropdown(null);
  _wireResidualPreview();
}

// ─── Edit Mitigation Modal ─────────────────────────────────────────────────

async function _openEditModal(container, mitId) {
  openModal({
    title: `Edit Mitigation — ${mitId}`,
    bodyHTML: buildSkeleton('text', 6),
    buttons: [
      { label: 'Cancel', type: 'secondary', onClick: () => closeModal() },
      { label: 'Save',   type: 'primary',   onClick: () => _submitUpdate(container, mitId) },
    ],
  });

  try {
    const res = await apiFetch(`/api/mitigations/${encodeURIComponent(mitId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const m = await res.json();

    const modalBody = document.querySelector('.modal-body');
    if (!modalBody) return;
    modalBody.innerHTML = _buildMitigationForm(m);
    if (window.lucide) window.lucide.createIcons({ nodes: [modalBody] });
    await _populateRiskDropdown(m.risk_id);
    _wireResidualPreview(m.original_risk_score);
  } catch (err) {
    toast(`Failed to load mitigation: ${err.message}`, 'error');
  }
}

// ─── Form HTML ─────────────────────────────────────────────────────────────

function _buildMitigationForm(m) {
  const v = m ?? {};
  return `
    <div class="modal-form">
      <div class="form-row">
        <div class="form-group form-group-wide">
          <label class="form-label">Risk <span class="req">*</span></label>
          <select class="form-input" id="mf-risk-id" required>
            <option value="">Loading risks…</option>
          </select>
        </div>
      </div>
      <div class="form-row">
        <div class="form-group form-group-wide">
          <label class="form-label">Action Title <span class="req">*</span></label>
          <input class="form-input" id="mf-action-title" value="${_escape(v.action_title ?? '')}" placeholder="Describe the mitigation action…" required />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">Assigned To <span class="req">*</span></label>
          <input class="form-input" id="mf-assigned-to" value="${_escape(v.assigned_to ?? '')}" placeholder="Name or team" required />
        </div>
        <div class="form-group">
          <label class="form-label">Deadline <span class="req">*</span></label>
          <input class="form-input" id="mf-deadline" type="date" value="${_escape(v.deadline ?? '')}" required />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">Status <span class="req">*</span></label>
          <select class="form-input" id="mf-status">
            ${['Pending','In Progress','Completed','Overdue'].map(s =>
              `<option value="${s}"${v.status === s ? ' selected' : ''}>${s}</option>`).join('')}
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Progress (0–100)</label>
          <input class="form-input" id="mf-progress" type="number" min="0" max="100" value="${v.progress ?? 0}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">Effectiveness Score (0–100)</label>
          <input class="form-input" id="mf-eff" type="number" min="0" max="100" value="${v.effectiveness_score ?? 0}" />
        </div>
        <div class="form-group" style="display:flex;align-items:flex-end">
          <div class="risk-score-preview" id="mf-residual-preview" style="width:100%">
            <div class="risk-score-preview-label">Live Residual Estimate</div>
            <div class="risk-score-preview-body">
              <span id="mf-orig-label" class="risk-score-number" style="color:#EF4444">${v.original_risk_score ?? '?'}</span>
              <span class="risk-score-equals">→</span>
              <span id="mf-resid-label" class="risk-score-number" style="color:#10B981">?</span>
            </div>
          </div>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">Notes</label>
        <textarea class="form-input form-textarea" id="mf-notes">${_escape(v.notes ?? '')}</textarea>
      </div>
    </div>`;
}

// ─── Populate risk dropdown ─────────────────────────────────────────────────

async function _populateRiskDropdown(selectedRiskId) {
  const sel = document.getElementById('mf-risk-id');
  if (!sel) return;
  try {
    const res = await apiFetch('/api/risks?page_size=500');
    if (!res.ok) throw new Error();
    const data = await res.json();
    const risks = data.risks ?? data;
    sel.innerHTML = `<option value="">— Select a risk —</option>` +
      risks.map(r => `<option value="${_escape(r.risk_id)}"${r.risk_id === selectedRiskId ? ' selected' : ''} data-score="${r.risk_score ?? ''}">${_escape(r.risk_id)} — ${_escape(r.title ?? '')}</option>`).join('');
  } catch {
    sel.innerHTML = `<option value="">Failed to load risks</option>`;
  }
}

// ─── Live residual preview ─────────────────────────────────────────────────

function _wireResidualPreview(origScore) {
  const effInput  = document.getElementById('mf-eff');
  const riskSel   = document.getElementById('mf-risk-id');
  const origLabel = document.getElementById('mf-orig-label');
  const residLabel= document.getElementById('mf-resid-label');
  if (!effInput || !residLabel) return;

  function _update() {
    // Get original score from selected risk option or passed-in value
    let score = origScore;
    if (!score && riskSel) {
      const opt = riskSel.selectedOptions[0];
      score = opt ? parseFloat(opt.dataset.score) || null : null;
    }
    if (origLabel) origLabel.textContent = score != null ? String(score) : '?';
    if (score == null) { residLabel.textContent = '?'; return; }

    // Mirror backend: ceil(prob*(1-eff)) * ceil(impact*(1-eff)), min 1
    // Simpler FE approximation matching engine: residual ≈ score * (1 - eff/100)
    const eff = Math.min(100, Math.max(0, parseFloat(effInput.value) || 0));
    const residual = Math.max(1, Math.round(score * (1 - eff / 100)));
    residLabel.textContent = String(residual);
  }

  effInput.addEventListener('input', _update);
  riskSel?.addEventListener('change', _update);
  _update();
}

// ─── Submit Create ──────────────────────────────────────────────────────────

async function _submitCreate(container) {
  const body = _collectForm();
  if (!body) return;

  try {
    const res = await apiFetch('/api/mitigations/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `HTTP ${res.status}`);
    }
    closeModal();
    toast('Mitigation created successfully', 'success');
    await _refresh(container);
  } catch (err) {
    toast(`Create failed: ${err.message}`, 'error');
  }
}

// ─── Submit Update ──────────────────────────────────────────────────────────

async function _submitUpdate(container, mitId) {
  const body = _collectForm(true);
  if (!body) return;

  try {
    const res = await apiFetch(`/api/mitigations/${encodeURIComponent(mitId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `HTTP ${res.status}`);
    }
    closeModal();
    toast('Mitigation updated', 'success');
    await _refresh(container);
  } catch (err) {
    toast(`Update failed: ${err.message}`, 'error');
  }
}

function _collectForm(isUpdate = false) {
  const get = id => {
    const el = document.getElementById(id);
    return el ? el.value.trim() : '';
  };

  const riskId   = get('mf-risk-id');
  const title    = get('mf-action-title');
  const assignee = get('mf-assigned-to');
  const deadline = get('mf-deadline');

  if (!isUpdate && (!riskId || !title || !assignee || !deadline)) {
    toast('Please fill all required fields', 'warning');
    return null;
  }

  const body = {
    action_title:        title    || undefined,
    assigned_to:         assignee || undefined,
    deadline:            deadline || undefined,
    status:              get('mf-status')   || undefined,
    progress:            parseInt(get('mf-progress'), 10)   || 0,
    effectiveness_score: parseInt(get('mf-eff'), 10)        || 0,
    notes:               get('mf-notes') || undefined,
  };

  if (!isUpdate) {
    body.risk_id = riskId;
    if (!body.action_title || !body.assigned_to || !body.deadline) {
      toast('Please fill all required fields', 'warning');
      return null;
    }
  }

  return body;
}

// ─── Delete confirmation ───────────────────────────────────────────────────

function _confirmDelete(container, mitId, title) {
  openModal({
    title: 'Delete Mitigation',
    bodyHTML: `
      <div class="confirm-delete-body">
        <i data-lucide="trash-2" class="confirm-icon-danger" width="32" height="32"></i>
        <p class="confirm-subject">Delete <strong>${_escape(title)}</strong>?</p>
        <p class="confirm-warning">This action cannot be undone.</p>
      </div>`,
    buttons: [
      { label: 'Cancel', type: 'secondary', onClick: () => closeModal() },
      { label: 'Delete', type: 'danger',    onClick: () => _doDelete(container, mitId, title) },
    ],
  });
  if (window.lucide) window.lucide.createIcons({ nodes: [document.querySelector('.modal')] });
}

async function _doDelete(container, mitId, title) {
  try {
    const res = await apiFetch(`/api/mitigations/${encodeURIComponent(mitId)}`, { method: 'DELETE' });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `HTTP ${res.status}`);
    }
    closeModal();
    toast(`Mitigation "${title}" deleted`, 'success');
    await _refresh(container);
  } catch (err) {
    toast(`Delete failed: ${err.message}`, 'error');
  }
}
