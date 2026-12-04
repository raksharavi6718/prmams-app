/**
 * static/js/projects.js
 * ----------------------
 * Project Management View — full CRUD with search/filter/sort,
 * project details modal, and report download.
 */

import { toast, openModal, closeModal, buildSkeleton, animateViewIn, severityBadge, apiFetch, downloadBlob } from './ui.js';

// ============================================================
//  Constants
// ============================================================

const PROJECT_STATUSES  = ['Planning', 'Active', 'On Hold', 'Completed', 'At Risk'];
const PROJECT_PRIORITIES = ['Low', 'Medium', 'High', 'Critical'];

// ============================================================
//  State
// ============================================================

let _state = {
  search:     '',
  department: '',
  status:     '',
  priority:   '',
  sort_by:    'project_id',
  sort_dir:   'asc',
};
let _debounceTimer = null;

// ============================================================
//  Helpers
// ============================================================

function esc(str) {
  if (str == null) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function fmtBudget(val) {
  if (val == null) return '—';
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(val);
}

function fmtDate(d) {
  if (!d) return '—';
  return d.slice(0, 10);
}

function statusBadge(status) {
  const cls = {
    'Planning':   'badge-low',
    'Active':     'badge-medium',
    'On Hold':    'badge-info',
    'Completed':  'badge-success',
    'At Risk':    'badge-critical',
  }[status] || 'badge-medium';
  return `<span class="badge ${cls}">${esc(status)}</span>`;
}

function priorityBadge(priority) {
  const cls = {
    'Low':      'badge-low',
    'Medium':   'badge-medium',
    'High':     'badge-high',
    'Critical': 'badge-critical',
  }[priority] || 'badge-medium';
  return `<span class="badge ${cls}">${esc(priority)}</span>`;
}

async function extractError(res) {
  try {
    const data = await res.json();
    if (data.detail) {
      if (Array.isArray(data.detail)) return data.detail.map(e => e.msg).join('; ');
      return String(data.detail);
    }
    return `HTTP ${res.status}`;
  } catch {
    return `HTTP ${res.status}`;
  }
}

// ============================================================
//  Render entry point
// ============================================================

export async function renderProjects(container) {
  container.innerHTML = `
    <div class="view" id="projects-view">
      <div class="view-toolbar">
        <div class="toolbar-left">
          <div class="search-wrap">
            <i data-lucide="search" width="14" height="14" class="search-icon"></i>
            <input id="proj-search" class="search-input" type="search"
                   placeholder="Search projects…" value="${esc(_state.search)}" />
          </div>
          <select id="proj-dept" class="filter-select">
            <option value="">All Departments</option>
          </select>
          <select id="proj-status" class="filter-select">
            <option value="">All Statuses</option>
            ${PROJECT_STATUSES.map(s => `<option value="${s}" ${_state.status===s?'selected':''}>${s}</option>`).join('')}
          </select>
          <select id="proj-priority" class="filter-select">
            <option value="">All Priorities</option>
            ${PROJECT_PRIORITIES.map(p => `<option value="${p}" ${_state.priority===p?'selected':''}>${p}</option>`).join('')}
          </select>
        </div>
        <div class="toolbar-right">
          <button class="btn btn-primary" id="proj-new-btn">
            <i data-lucide="plus" width="14" height="14"></i> New Project
          </button>
        </div>
      </div>
      <div class="table-card">
        <table class="data-table" id="projects-table">
          <thead>
            <tr>
              <th data-col="project_id"   class="sortable">ID</th>
              <th data-col="project_name" class="sortable">Project Name</th>
              <th data-col="department"   class="sortable">Department</th>
              <th data-col="project_manager">Manager</th>
              <th data-col="budget"       class="sortable">Budget</th>
              <th data-col="status"       class="sortable">Status</th>
              <th data-col="priority"     class="sortable">Priority</th>
              <th class="col-stats">Risks</th>
              <th class="col-stats">Critical</th>
              <th class="col-stats">Avg Score</th>
              <th class="col-stats">Mit. Rate</th>
              <th class="col-actions">Actions</th>
            </tr>
          </thead>
          <tbody id="projects-tbody">
            ${buildSkeleton('table-row', 6)}
          </tbody>
        </table>
      </div>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);

  // Bind toolbar
  document.getElementById('proj-search').addEventListener('input', e => {
    clearTimeout(_debounceTimer);
    _debounceTimer = setTimeout(() => { _state.search = e.target.value; _loadProjects(); }, 320);
  });
  document.getElementById('proj-dept').addEventListener('change', e => { _state.department = e.target.value; _loadProjects(); });
  document.getElementById('proj-status').addEventListener('change', e => { _state.status = e.target.value; _loadProjects(); });
  document.getElementById('proj-priority').addEventListener('change', e => { _state.priority = e.target.value; _loadProjects(); });
  document.getElementById('proj-new-btn').addEventListener('click', () => _openProjectForm(null));

  // Bind sortable headers
  document.querySelectorAll('#projects-table th.sortable').forEach(th => {
    th.addEventListener('click', () => {
      const col = th.dataset.col;
      if (_state.sort_by === col) {
        _state.sort_dir = _state.sort_dir === 'asc' ? 'desc' : 'asc';
      } else {
        _state.sort_by = col;
        _state.sort_dir = 'asc';
      }
      _loadProjects();
    });
  });

  await _loadProjects();
  await _populateDeptFilter();
}

// ============================================================
//  Data loading
// ============================================================

async function _loadProjects() {
  const tbody = document.getElementById('projects-tbody');
  if (!tbody) return;
  tbody.innerHTML = buildSkeleton('table-row', 5);

  const params = new URLSearchParams();
  if (_state.search)     params.set('search',     _state.search);
  if (_state.department) params.set('department', _state.department);
  if (_state.status)     params.set('status',     _state.status);
  if (_state.priority)   params.set('priority',   _state.priority);
  params.set('sort_by',  _state.sort_by);
  params.set('sort_dir', _state.sort_dir);

  try {
    const res = await apiFetch(`/api/projects/?${params}`);
    if (!res.ok) throw new Error(await extractError(res));
    const projects = await res.json();
    _renderTable(projects);
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="12" class="empty-state">Failed to load projects: ${esc(err.message)}</td></tr>`;
    toast(`Failed to load projects: ${err.message}`, 'error');
  }
}

async function _populateDeptFilter() {
  try {
    const res = await apiFetch('/api/projects/?sort_by=department&sort_dir=asc');
    if (!res.ok) return;
    const projects = await res.json();
    const depts = [...new Set(projects.map(p => p.department).filter(Boolean))].sort();
    const sel = document.getElementById('proj-dept');
    if (!sel) return;
    depts.forEach(d => {
      const opt = document.createElement('option');
      opt.value = d;
      opt.textContent = d;
      if (d === _state.department) opt.selected = true;
      sel.appendChild(opt);
    });
  } catch { /* non-critical */ }
}

function _renderTable(projects) {
  const tbody = document.getElementById('projects-tbody');
  if (!tbody) return;

  // Update sort indicators
  document.querySelectorAll('#projects-table th.sortable').forEach(th => {
    const isActive = th.dataset.col === _state.sort_by;
    th.classList.toggle('sort-active', isActive);
    th.dataset.dir = isActive ? _state.sort_dir : '';
  });

  if (!projects.length) {
    tbody.innerHTML = `<tr><td colspan="12" class="empty-state">No projects found.</td></tr>`;
    return;
  }

  tbody.innerHTML = projects.map(p => `
    <tr class="table-row-hover" data-id="${esc(p.project_id)}">
      <td class="tabnum">${esc(p.project_id)}</td>
      <td class="col-name">
        <span class="link-text proj-detail-link" data-id="${esc(p.project_id)}">${esc(p.project_name)}</span>
      </td>
      <td>${esc(p.department)}</td>
      <td>${esc(p.project_manager)}</td>
      <td class="tabnum">${fmtBudget(p.budget)}</td>
      <td>${statusBadge(p.status)}</td>
      <td>${priorityBadge(p.priority)}</td>
      <td class="tabnum col-stats">${p.total_risks ?? 0}</td>
      <td class="tabnum col-stats">${p.critical_risks ?? 0}</td>
      <td class="tabnum col-stats">${p.avg_risk_score ?? 0}</td>
      <td class="tabnum col-stats">${p.mitigation_completion_rate ?? 0}%</td>
      <td class="col-actions">
        <button class="btn-icon proj-detail-link" data-id="${esc(p.project_id)}" title="View details">
          <i data-lucide="eye" width="14" height="14"></i>
        </button>
        <button class="btn-icon proj-edit-btn" data-id="${esc(p.project_id)}" title="Edit project">
          <i data-lucide="pencil" width="14" height="14"></i>
        </button>
        <button class="btn-icon btn-icon-danger proj-delete-btn" data-id="${esc(p.project_id)}" data-name="${esc(p.project_name)}" title="Delete project">
          <i data-lucide="trash-2" width="14" height="14"></i>
        </button>
      </td>
    </tr>`).join('');

  if (window.lucide) window.lucide.createIcons({ nodes: [tbody] });

  tbody.querySelectorAll('.proj-detail-link').forEach(el =>
    el.addEventListener('click', () => _openProjectDetail(el.dataset.id)));
  tbody.querySelectorAll('.proj-edit-btn').forEach(el =>
    el.addEventListener('click', () => _openProjectForm(el.dataset.id)));
  tbody.querySelectorAll('.proj-delete-btn').forEach(el =>
    el.addEventListener('click', () => _openDeleteConfirm(el.dataset.id, el.dataset.name)));
}

// ============================================================
//  Create / Edit Modal
// ============================================================

async function _openProjectForm(projectId) {
  let project = null;
  if (projectId) {
    try {
      const res = await apiFetch(`/api/projects/${projectId}`);
      if (!res.ok) throw new Error(await extractError(res));
      project = await res.json();
    } catch (err) {
      toast(`Could not load project: ${err.message}`, 'error');
      return;
    }
  }

  const isEdit = !!project;
  const v = project || {};

  const bodyHTML = `
    <form id="proj-form" class="modal-form" autocomplete="off" novalidate>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-proj-name">Project Name <span class="req">*</span></label>
          <input id="f-proj-name" name="project_name" class="form-input" type="text" required
                 value="${esc(v.project_name || '')}" placeholder="e.g. ERP Migration" />
        </div>
        <div class="form-group">
          <label class="form-label" for="f-proj-dept">Department <span class="req">*</span></label>
          <input id="f-proj-dept" name="department" class="form-input" type="text" required
                 value="${esc(v.department || '')}" placeholder="e.g. IT" />
        </div>
      </div>
      <div class="form-group">
        <label class="form-label" for="f-proj-desc">Description</label>
        <textarea id="f-proj-desc" name="description" class="form-input form-textarea" rows="2"
                  placeholder="Brief project description…">${esc(v.description || '')}</textarea>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-proj-mgr">Project Manager <span class="req">*</span></label>
          <input id="f-proj-mgr" name="project_manager" class="form-input" type="text" required
                 value="${esc(v.project_manager || '')}" placeholder="Full name" />
        </div>
        <div class="form-group">
          <label class="form-label" for="f-proj-budget">Budget (USD) <span class="req">*</span></label>
          <input id="f-proj-budget" name="budget" class="form-input" type="number" min="1" required
                 value="${esc(v.budget || '')}" placeholder="e.g. 500000" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-proj-start">Start Date <span class="req">*</span></label>
          <input id="f-proj-start" name="start_date" class="form-input" type="date" required
                 value="${esc(v.start_date || '')}" />
        </div>
        <div class="form-group">
          <label class="form-label" for="f-proj-end">Expected Completion <span class="req">*</span></label>
          <input id="f-proj-end" name="expected_completion_date" class="form-input" type="date" required
                 value="${esc(v.expected_completion_date || '')}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-proj-status">Status <span class="req">*</span></label>
          <select id="f-proj-status" name="status" class="form-input" required>
            ${PROJECT_STATUSES.map(s => `<option value="${s}" ${v.status===s?'selected':''}>${s}</option>`).join('')}
          </select>
        </div>
        <div class="form-group">
          <label class="form-label" for="f-proj-priority">Priority <span class="req">*</span></label>
          <select id="f-proj-priority" name="priority" class="form-input" required>
            ${PROJECT_PRIORITIES.map(p => `<option value="${p}" ${v.priority===p?'selected':''}>${p}</option>`).join('')}
          </select>
        </div>
      </div>
      <p id="proj-form-error" class="form-error" style="display:none;"></p>
    </form>`;

  openModal({
    title: isEdit ? `Edit Project — ${esc(v.project_id)}` : 'New Project',
    bodyHTML,
    buttons: [
      {
        label: isEdit ? 'Save Changes' : 'Create Project',
        type: 'primary',
        onClick: () => _submitProjectForm(isEdit, projectId),
      },
      { label: 'Cancel', type: 'secondary', onClick: closeModal },
    ],
  });
}

async function _submitProjectForm(isEdit, projectId) {
  const form  = document.getElementById('proj-form');
  const errEl = document.getElementById('proj-form-error');
  if (!form) return;

  const fd = new FormData(form);
  const body = {};
  for (const [k, v] of fd.entries()) {
    if (v !== '') body[k] = v;
  }

  // Coerce budget to number
  if (body.budget) body.budget = parseFloat(body.budget);

  // Basic client-side validation
  const required = ['project_name', 'department', 'project_manager', 'start_date', 'expected_completion_date', 'status', 'priority'];
  const missing = required.filter(f => !body[f]);
  if (missing.length) {
    errEl.textContent = `Please fill in: ${missing.join(', ')}`;
    errEl.style.display = '';
    return;
  }

  const url    = isEdit ? `/api/projects/${projectId}` : '/api/projects/';
  const method = isEdit ? 'PUT' : 'POST';

  try {
    const res = await apiFetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(await extractError(res));
    closeModal();
    toast(isEdit ? 'Project updated successfully' : 'Project created successfully', 'success');
    await _loadProjects();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = '';
  }
}

// ============================================================
//  Project Detail Modal
// ============================================================

async function _openProjectDetail(projectId) {
  openModal({
    title: `Project Details — ${esc(projectId)}`,
    bodyHTML: `<div id="proj-detail-body">${buildSkeleton('text', 4)}</div>`,
    buttons: [{ label: 'Close', type: 'secondary', onClick: closeModal }],
  });

  try {
    const res = await apiFetch(`/api/projects/${projectId}`);
    if (!res.ok) throw new Error(await extractError(res));
    const p = await res.json();
    const detailBody = document.getElementById('proj-detail-body');
    if (!detailBody) return;

    const riskRows = (p.risks || []).map(r => `
      <tr>
        <td class="tabnum">${esc(r.risk_id)}</td>
        <td>${esc(r.title)}</td>
        <td>${esc(r.category)}</td>
        <td class="tabnum">${r.risk_score}</td>
        <td>${severityBadge(r.severity)}</td>
        <td>${esc(r.status)}</td>
      </tr>`).join('') || `<tr><td colspan="6" class="empty-state">No risks linked.</td></tr>`;

    detailBody.innerHTML = `
      <div class="detail-meta-grid">
        <div class="detail-meta-item"><span class="detail-label">ID</span><span>${esc(p.project_id)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Status</span>${statusBadge(p.status)}</div>
        <div class="detail-meta-item"><span class="detail-label">Priority</span>${priorityBadge(p.priority)}</div>
        <div class="detail-meta-item"><span class="detail-label">Department</span><span>${esc(p.department)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Manager</span><span>${esc(p.project_manager)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Budget</span><span class="tabnum">${fmtBudget(p.budget)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Start</span><span>${fmtDate(p.start_date)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Due</span><span>${fmtDate(p.expected_completion_date)}</span></div>
      </div>
      ${p.description ? `<p class="detail-desc">${esc(p.description)}</p>` : ''}
      <div class="stats-row">
        <div class="stat-pill">Total Risks <strong>${p.total_risks}</strong></div>
        <div class="stat-pill stat-pill-critical">Critical <strong>${p.critical_risks}</strong></div>
        <div class="stat-pill">Avg Score <strong>${p.avg_risk_score}</strong></div>
        <div class="stat-pill stat-pill-green">Mit. Rate <strong>${p.mitigation_completion_rate}%</strong></div>
      </div>
      <h4 class="detail-section-title">Linked Risks</h4>
      <div class="table-card table-card-compact">
        <table class="data-table">
          <thead><tr>
            <th>ID</th><th>Title</th><th>Category</th><th>Score</th><th>Severity</th><th>Status</th>
          </tr></thead>
          <tbody>${riskRows}</tbody>
        </table>
      </div>
      <div style="margin-top:12px;">
        <button class="btn btn-secondary" id="proj-detail-dl-btn" data-pid="${esc(p.project_id)}">
          <i data-lucide="download" width="13" height="13"></i> Download Report
        </button>
      </div>`;

    if (window.lucide) window.lucide.createIcons({ nodes: [detailBody] });
    detailBody.querySelector('#proj-detail-dl-btn')?.addEventListener('click', async () => {
      const pid = p.project_id;
      await downloadBlob(`/api/data/export/project/${encodeURIComponent(pid)}`, `report_${pid}.csv`);
    });
  } catch (err) {
    const detailBody = document.getElementById('proj-detail-body');
    if (detailBody) detailBody.innerHTML = `<p class="form-error">${esc(err.message)}</p>`;
    toast(`Failed to load project details: ${err.message}`, 'error');
  }
}

// ============================================================
//  Delete Confirmation Modal
// ============================================================

function _openDeleteConfirm(projectId, projectName) {
  openModal({
    title: 'Delete Project',
    bodyHTML: `
      <div class="confirm-delete-body">
        <i data-lucide="alert-triangle" width="40" height="40" class="confirm-icon-danger"></i>
        <p>You are about to permanently delete:</p>
        <p class="confirm-subject">${esc(projectName)} <span class="muted">(${esc(projectId)})</span></p>
        <p class="confirm-warning">⚠ This will also delete all linked <strong>risks</strong>, <strong>mitigations</strong>, and <strong>history entries</strong>. This action cannot be undone.</p>
      </div>`,
    buttons: [
      {
        label: 'Delete Permanently',
        type: 'danger',
        onClick: () => _deleteProject(projectId, projectName),
      },
      { label: 'Cancel', type: 'secondary', onClick: closeModal },
    ],
  });
  if (window.lucide) window.lucide.createIcons();
}

async function _deleteProject(projectId, projectName) {
  try {
    const res = await apiFetch(`/api/projects/${projectId}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(await extractError(res));
    closeModal();
    toast(`Project "${projectName}" deleted`, 'success');
    await _loadProjects();
  } catch (err) {
    toast(`Delete failed: ${err.message}`, 'error');
  }
}
