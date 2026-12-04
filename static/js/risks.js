/**
 * static/js/risks.js
 * -------------------
 * Risk Register View — full CRUD with search/filter/sort,
 * live probability×impact preview, risk detail modal.
 */

import { toast, openModal, closeModal, buildSkeleton, animateViewIn, severityBadge, apiFetch } from './ui.js';

// ============================================================
//  Constants
// ============================================================

const RISK_CATEGORIES = [
  'Compliance', 'Environmental', 'Financial', 'Operational',
  'Resource', 'Schedule', 'Security', 'Technical',
];
const RISK_STATUSES   = ['Closed', 'Escalated', 'Mitigated', 'Monitoring', 'Open'];
const SEVERITY_LEVELS = ['Low', 'Medium', 'High', 'Critical'];

// ============================================================
//  State
// ============================================================

let _state = {
  search:     '',
  project_id: '',
  category:   '',
  severity:   '',
  status:     '',
  sort_by:    'risk_id',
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

function fmtDate(d) {
  if (!d) return '—';
  return d.slice(0, 10);
}

function statusBadge(status) {
  const cls = {
    'Open':       'badge-high',
    'Monitoring': 'badge-medium',
    'Mitigated':  'badge-low',
    'Closed':     'badge-success',
    'Escalated':  'badge-critical',
  }[status] || 'badge-medium';
  return `<span class="badge ${cls}">${esc(status)}</span>`;
}

/** Compute severity from score (mirrors backend logic). */
function computeSeverity(score) {
  if (score >= 17) return 'Critical';
  if (score >= 10) return 'High';
  if (score >= 5)  return 'Medium';
  return 'Low';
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

export async function renderRisks(container) {
  container.innerHTML = `
    <div class="view" id="risks-view">
      <div class="view-toolbar">
        <div class="toolbar-left">
          <div class="search-wrap">
            <i data-lucide="search" width="14" height="14" class="search-icon"></i>
            <input id="risk-search" class="search-input" type="search"
                   placeholder="Search risks…" value="${esc(_state.search)}" />
          </div>
          <select id="risk-proj" class="filter-select">
            <option value="">All Projects</option>
          </select>
          <select id="risk-cat" class="filter-select">
            <option value="">All Categories</option>
            ${RISK_CATEGORIES.map(c => `<option value="${c}" ${_state.category===c?'selected':''}>${c}</option>`).join('')}
          </select>
          <select id="risk-sev" class="filter-select">
            <option value="">All Severities</option>
            ${SEVERITY_LEVELS.map(s => `<option value="${s}" ${_state.severity===s?'selected':''}>${s}</option>`).join('')}
          </select>
          <select id="risk-status" class="filter-select">
            <option value="">All Statuses</option>
            ${RISK_STATUSES.map(s => `<option value="${s}" ${_state.status===s?'selected':''}>${s}</option>`).join('')}
          </select>
          <select id="risk-sort" class="filter-select">
            <option value="risk_id"                   ${_state.sort_by==='risk_id'?'selected':''}>Sort: ID</option>
            <option value="risk_score"                ${_state.sort_by==='risk_score'?'selected':''}>Sort: Risk Score</option>
            <option value="severity"                  ${_state.sort_by==='severity'?'selected':''}>Sort: Severity</option>
            <option value="identification_date"       ${_state.sort_by==='identification_date'?'selected':''}>Sort: Identified</option>
            <option value="expected_occurrence_date"  ${_state.sort_by==='expected_occurrence_date'?'selected':''}>Sort: Expected Date</option>
          </select>
          <button id="risk-dir-btn" class="btn btn-secondary btn-sm" title="Toggle sort direction">
            <i data-lucide="${_state.sort_dir==='asc'?'arrow-up':'arrow-down'}" width="13" height="13"></i>
          </button>
        </div>
        <div class="toolbar-right">
          <button class="btn btn-primary" id="risk-new-btn">
            <i data-lucide="plus" width="14" height="14"></i> Add Risk
          </button>
        </div>
      </div>
      <div class="table-card">
        <table class="data-table" id="risks-table">
          <thead>
            <tr>
              <th>Risk ID</th>
              <th>Title</th>
              <th>Project</th>
              <th>Category</th>
              <th class="tabnum">Prob</th>
              <th class="tabnum">Impact</th>
              <th class="tabnum">Score</th>
              <th>Severity</th>
              <th>Owner</th>
              <th>Exp. Date</th>
              <th>Status</th>
              <th class="col-actions">Actions</th>
            </tr>
          </thead>
          <tbody id="risks-tbody">
            ${buildSkeleton('table-row', 6)}
          </tbody>
        </table>
      </div>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);

  // Bind toolbar
  document.getElementById('risk-search').addEventListener('input', e => {
    clearTimeout(_debounceTimer);
    _debounceTimer = setTimeout(() => { _state.search = e.target.value; _loadRisks(); }, 320);
  });
  document.getElementById('risk-proj').addEventListener('change',   e => { _state.project_id = e.target.value; _loadRisks(); });
  document.getElementById('risk-cat').addEventListener('change',    e => { _state.category   = e.target.value; _loadRisks(); });
  document.getElementById('risk-sev').addEventListener('change',    e => { _state.severity   = e.target.value; _loadRisks(); });
  document.getElementById('risk-status').addEventListener('change', e => { _state.status     = e.target.value; _loadRisks(); });
  document.getElementById('risk-sort').addEventListener('change',   e => { _state.sort_by    = e.target.value; _loadRisks(); });
  document.getElementById('risk-dir-btn').addEventListener('click', () => {
    _state.sort_dir = _state.sort_dir === 'asc' ? 'desc' : 'asc';
    const icon = document.querySelector('#risk-dir-btn i');
    if (icon) icon.setAttribute('data-lucide', _state.sort_dir === 'asc' ? 'arrow-up' : 'arrow-down');
    if (window.lucide) window.lucide.createIcons({ nodes: [document.getElementById('risk-dir-btn')] });
    _loadRisks();
  });
  document.getElementById('risk-new-btn').addEventListener('click', () => _openRiskForm(null));

  await _populateProjectFilter();
  await _loadRisks();
}

// ============================================================
//  Data loading
// ============================================================

async function _loadRisks() {
  const tbody = document.getElementById('risks-tbody');
  if (!tbody) return;
  tbody.innerHTML = buildSkeleton('table-row', 5);

  const params = new URLSearchParams();
  if (_state.search)     params.set('search',     _state.search);
  if (_state.project_id) params.set('project_id', _state.project_id);
  if (_state.category)   params.set('category',   _state.category);
  if (_state.severity)   params.set('severity',   _state.severity);
  if (_state.status)     params.set('status',     _state.status);
  params.set('sort_by',  _state.sort_by);
  params.set('sort_dir', _state.sort_dir);

  try {
    const res = await apiFetch(`/api/risks/?${params}`);
    if (!res.ok) throw new Error(await extractError(res));
    const risks = await res.json();
    _renderTable(risks);
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="12" class="empty-state">Failed to load risks: ${esc(err.message)}</td></tr>`;
    toast(`Failed to load risks: ${err.message}`, 'error');
  }
}

async function _populateProjectFilter() {
  try {
    const res = await apiFetch('/api/projects/?sort_by=project_name&sort_dir=asc');
    if (!res.ok) return;
    const projects = await res.json();
    const sel = document.getElementById('risk-proj');
    if (!sel) return;
    projects.forEach(p => {
      const opt = document.createElement('option');
      opt.value = p.project_id;
      opt.textContent = `${p.project_id} — ${p.project_name}`;
      if (p.project_id === _state.project_id) opt.selected = true;
      sel.appendChild(opt);
    });
  } catch { /* non-critical */ }
}

function _renderTable(risks) {
  const tbody = document.getElementById('risks-tbody');
  if (!tbody) return;

  if (!risks.length) {
    tbody.innerHTML = `<tr><td colspan="12" class="empty-state">No risks found.</td></tr>`;
    return;
  }

  tbody.innerHTML = risks.map(r => `
    <tr class="table-row-hover" data-id="${esc(r.risk_id)}">
      <td class="tabnum">${esc(r.risk_id)}</td>
      <td class="col-name">
        <span class="link-text risk-detail-link" data-id="${esc(r.risk_id)}">${esc(r.title)}</span>
      </td>
      <td>
        <span class="tabnum small-id">${esc(r.project_id)}</span>
        <span class="muted-name">${esc(r.project_name || '')}</span>
      </td>
      <td>${esc(r.category)}</td>
      <td class="tabnum">${r.probability}</td>
      <td class="tabnum">${r.impact}</td>
      <td class="tabnum score-cell">${r.risk_score}</td>
      <td>${severityBadge(r.severity)}</td>
      <td>${esc(r.risk_owner)}</td>
      <td class="tabnum">${fmtDate(r.expected_occurrence_date)}</td>
      <td>${statusBadge(r.status)}</td>
      <td class="col-actions">
        <button class="btn-icon risk-detail-link" data-id="${esc(r.risk_id)}" title="View details">
          <i data-lucide="eye" width="14" height="14"></i>
        </button>
        <button class="btn-icon risk-edit-btn" data-id="${esc(r.risk_id)}" title="Edit risk">
          <i data-lucide="pencil" width="14" height="14"></i>
        </button>
        <button class="btn-icon btn-icon-danger risk-delete-btn" data-id="${esc(r.risk_id)}" data-title="${esc(r.title)}" title="Delete risk">
          <i data-lucide="trash-2" width="14" height="14"></i>
        </button>
      </td>
    </tr>`).join('');

  if (window.lucide) window.lucide.createIcons({ nodes: [tbody] });

  tbody.querySelectorAll('.risk-detail-link').forEach(el =>
    el.addEventListener('click', () => _openRiskDetail(el.dataset.id)));
  tbody.querySelectorAll('.risk-edit-btn').forEach(el =>
    el.addEventListener('click', () => _openRiskForm(el.dataset.id)));
  tbody.querySelectorAll('.risk-delete-btn').forEach(el =>
    el.addEventListener('click', () => _openDeleteConfirm(el.dataset.id, el.dataset.title)));
}

// ============================================================
//  Add / Edit Risk Modal
// ============================================================

async function _openRiskForm(riskId) {
  // Load projects fresh every time the modal opens
  let projects = [];
  try {
    const res = await apiFetch('/api/projects/?sort_by=project_name&sort_dir=asc');
    if (res.ok) projects = await res.json();
  } catch { /* proceed without */ }

  let risk = null;
  if (riskId) {
    try {
      const res = await apiFetch(`/api/risks/${riskId}`);
      if (!res.ok) throw new Error(await extractError(res));
      risk = await res.json();
    } catch (err) {
      toast(`Could not load risk: ${err.message}`, 'error');
      return;
    }
  }

  const isEdit = !!risk;
  const v = risk || {};
  const defaultProb   = v.probability   || 1;
  const defaultImpact = v.impact        || 1;
  const previewScore  = defaultProb * defaultImpact;
  const previewSev    = computeSeverity(previewScore);
  const sevCls        = { Low:'badge-low', Medium:'badge-medium', High:'badge-high', Critical:'badge-critical' }[previewSev] || 'badge-medium';

  const projOptions = projects.map(p =>
    `<option value="${esc(p.project_id)}" ${v.project_id===p.project_id?'selected':''}>${esc(p.project_id)} — ${esc(p.project_name)}</option>`
  ).join('');

  const bodyHTML = `
    <form id="risk-form" class="modal-form" autocomplete="off" novalidate>
      <div class="form-row">
        <div class="form-group form-group-wide">
          <label class="form-label" for="f-risk-proj">Project <span class="req">*</span></label>
          <select id="f-risk-proj" name="project_id" class="form-input" required ${isEdit?'disabled':''}>
            <option value="">Select project…</option>
            ${projOptions}
          </select>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label" for="f-risk-title">Title <span class="req">*</span></label>
        <input id="f-risk-title" name="title" class="form-input" type="text" required
               value="${esc(v.title || '')}" placeholder="Short risk title" />
      </div>
      <div class="form-group">
        <label class="form-label" for="f-risk-desc">Description</label>
        <textarea id="f-risk-desc" name="description" class="form-input form-textarea" rows="2"
                  placeholder="Detailed description…">${esc(v.description || '')}</textarea>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-risk-cat">Category <span class="req">*</span></label>
          <select id="f-risk-cat" name="category" class="form-input" required>
            ${RISK_CATEGORIES.map(c => `<option value="${c}" ${v.category===c?'selected':''}>${c}</option>`).join('')}
          </select>
        </div>
        <div class="form-group">
          <label class="form-label" for="f-risk-status">Status <span class="req">*</span></label>
          <select id="f-risk-status" name="status" class="form-input" required>
            ${RISK_STATUSES.map(s => `<option value="${s}" ${v.status===s?'selected':''}>${s}</option>`).join('')}
          </select>
        </div>
      </div>

      <!-- Live Risk Score Assessment Preview -->
      <div class="risk-score-preview" id="risk-score-preview">
        <div class="risk-score-preview-label">Live Risk Assessment</div>
        <div class="risk-score-preview-body">
          <div class="form-group form-group-sm">
            <label class="form-label" for="f-risk-prob">Probability (1–5) <span class="req">*</span></label>
            <input id="f-risk-prob" name="probability" class="form-input" type="number"
                   min="1" max="5" required value="${defaultProb}" />
          </div>
          <div class="risk-score-times">×</div>
          <div class="form-group form-group-sm">
            <label class="form-label" for="f-risk-impact">Impact (1–5) <span class="req">*</span></label>
            <input id="f-risk-impact" name="impact" class="form-input" type="number"
                   min="1" max="5" required value="${defaultImpact}" />
          </div>
          <div class="risk-score-equals">=</div>
          <div class="risk-score-result">
            <div class="risk-score-number" id="preview-score">${previewScore}</div>
            <div id="preview-severity-badge"><span class="badge ${sevCls}">${previewSev}</span></div>
            <div class="risk-score-hint">Score = P × I</div>
          </div>
        </div>
      </div>

      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-risk-owner">Risk Owner <span class="req">*</span></label>
          <input id="f-risk-owner" name="risk_owner" class="form-input" type="text" required
                 value="${esc(v.risk_owner || '')}" placeholder="Full name" />
        </div>
        <div class="form-group">
          <label class="form-label" for="f-risk-iddate">Identification Date <span class="req">*</span></label>
          <input id="f-risk-iddate" name="identification_date" class="form-input" type="date" required
                 value="${esc(v.identification_date || '')}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label" for="f-risk-occdate">Expected Occurrence Date</label>
          <input id="f-risk-occdate" name="expected_occurrence_date" class="form-input" type="date"
                 value="${esc(v.expected_occurrence_date || '')}" />
        </div>
        <div class="form-group">
          <!-- spacer -->
        </div>
      </div>
      <div class="form-group">
        <label class="form-label" for="f-risk-mit">Mitigation Strategy</label>
        <textarea id="f-risk-mit" name="mitigation_strategy" class="form-input form-textarea" rows="2"
                  placeholder="Planned mitigation approach…">${esc(v.mitigation_strategy || '')}</textarea>
      </div>
      <p id="risk-form-error" class="form-error" style="display:none;"></p>
    </form>`;

  openModal({
    title: isEdit ? `Edit Risk — ${esc(v.risk_id)}` : 'Add Risk',
    bodyHTML,
    buttons: [
      {
        label: isEdit ? 'Save Changes' : 'Create Risk',
        type: 'primary',
        onClick: () => _submitRiskForm(isEdit, riskId),
      },
      { label: 'Cancel', type: 'secondary', onClick: closeModal },
    ],
  });

  // Wire live preview
  ['f-risk-prob', 'f-risk-impact'].forEach(id => {
    document.getElementById(id)?.addEventListener('input', _updateLivePreview);
  });
}

function _updateLivePreview() {
  const probVal   = parseInt(document.getElementById('f-risk-prob')?.value,   10) || 1;
  const impactVal = parseInt(document.getElementById('f-risk-impact')?.value, 10) || 1;
  const prob   = Math.min(5, Math.max(1, probVal));
  const impact = Math.min(5, Math.max(1, impactVal));
  const score  = prob * impact;
  const sev    = computeSeverity(score);
  const sevCls = { Low:'badge-low', Medium:'badge-medium', High:'badge-high', Critical:'badge-critical' }[sev] || 'badge-medium';

  const scoreEl = document.getElementById('preview-score');
  const sevEl   = document.getElementById('preview-severity-badge');
  if (scoreEl) scoreEl.textContent = score;
  if (sevEl)   sevEl.innerHTML     = `<span class="badge ${sevCls}">${sev}</span>`;
}

async function _submitRiskForm(isEdit, riskId) {
  const form  = document.getElementById('risk-form');
  const errEl = document.getElementById('risk-form-error');
  if (!form) return;

  const fd = new FormData(form);
  const body = {};
  for (const [k, v] of fd.entries()) {
    if (v !== '') body[k] = v;
  }

  // Coerce numeric fields
  if (body.probability) body.probability = parseInt(body.probability, 10);
  if (body.impact)      body.impact      = parseInt(body.impact,      10);

  // For edit: project_id field is disabled so not in FormData — keep existing
  if (isEdit && !body.project_id) {
    // project_id is not sent on edit (backend RiskUpdate has no project_id field)
    delete body.project_id;
  }

  const required = isEdit
    ? ['title', 'category', 'probability', 'impact', 'risk_owner', 'identification_date', 'status']
    : ['project_id', 'title', 'category', 'probability', 'impact', 'risk_owner', 'identification_date', 'status'];

  const missing = required.filter(f => body[f] == null || body[f] === '');
  if (missing.length) {
    errEl.textContent = `Please fill in: ${missing.join(', ')}`;
    errEl.style.display = '';
    return;
  }

  const url    = isEdit ? `/api/risks/${riskId}` : '/api/risks/';
  const method = isEdit ? 'PUT' : 'POST';

  // For create we must include project_id; for edit it must be excluded from body
  if (isEdit) delete body.project_id;

  try {
    const res = await apiFetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(await extractError(res));
    closeModal();
    toast(isEdit ? 'Risk updated successfully' : 'Risk created successfully', 'success');
    await _loadRisks();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = '';
  }
}

// ============================================================
//  Risk Detail Modal
// ============================================================

async function _openRiskDetail(riskId) {
  openModal({
    title: `Risk Details — ${esc(riskId)}`,
    bodyHTML: `<div id="risk-detail-body">${buildSkeleton('text', 4)}</div>`,
    buttons: [{ label: 'Close', type: 'secondary', onClick: closeModal }],
  });

  try {
    const res = await apiFetch(`/api/risks/${riskId}`);
    if (!res.ok) throw new Error(await extractError(res));
    const r = await res.json();
    const detailBody = document.getElementById('risk-detail-body');
    if (!detailBody) return;

    const mitRows = (r.mitigations || []).map(m => `
      <tr>
        <td>${esc(m.action_title)}</td>
        <td>${esc(m.assigned_to)}</td>
        <td class="tabnum">${fmtDate(m.deadline)}</td>
        <td class="tabnum">${m.progress ?? 0}%</td>
        <td>${esc(m.status)}</td>
      </tr>`).join('') || `<tr><td colspan="5" class="empty-state">No mitigations linked.</td></tr>`;

    const histRows = (r.history || []).map(h => `
      <tr>
        <td class="tabnum">${fmtDate(h.recorded_date)}</td>
        <td class="tabnum">${h.probability}</td>
        <td class="tabnum">${h.impact}</td>
        <td class="tabnum">${h.risk_score}</td>
        <td>${severityBadge(h.severity)}</td>
        <td>${esc(h.status)}</td>
        <td class="muted">${esc(h.change_note || '')}</td>
      </tr>`).join('') || `<tr><td colspan="7" class="empty-state">No history entries.</td></tr>`;

    detailBody.innerHTML = `
      <div class="detail-meta-grid">
        <div class="detail-meta-item"><span class="detail-label">Risk ID</span><span>${esc(r.risk_id)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Project</span><span>${esc(r.project_id)} — ${esc(r.project_name)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Category</span><span>${esc(r.category)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Owner</span><span>${esc(r.risk_owner)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Identified</span><span>${fmtDate(r.identification_date)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Exp. Date</span><span>${fmtDate(r.expected_occurrence_date)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Status</span><span>${esc(r.status)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Score</span><span class="tabnum">${r.risk_score} ${severityBadge(r.severity)}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Probability</span><span class="tabnum">${r.probability}</span></div>
        <div class="detail-meta-item"><span class="detail-label">Impact</span><span class="tabnum">${r.impact}</span></div>
      </div>
      ${r.description ? `<p class="detail-desc">${esc(r.description)}</p>` : ''}
      ${r.mitigation_strategy ? `
        <h4 class="detail-section-title">Mitigation Strategy</h4>
        <p class="detail-desc">${esc(r.mitigation_strategy)}</p>` : ''}
      <h4 class="detail-section-title">Linked Mitigations</h4>
      <div class="table-card table-card-compact">
        <table class="data-table">
          <thead><tr>
            <th>Action</th><th>Assigned To</th><th>Deadline</th><th>Progress</th><th>Status</th>
          </tr></thead>
          <tbody>${mitRows}</tbody>
        </table>
      </div>
      <h4 class="detail-section-title">Risk History</h4>
      <div class="table-card table-card-compact">
        <table class="data-table">
          <thead><tr>
            <th>Date</th><th>P</th><th>I</th><th>Score</th><th>Severity</th><th>Status</th><th>Note</th>
          </tr></thead>
          <tbody>${histRows}</tbody>
        </table>
      </div>`;

    if (window.lucide) window.lucide.createIcons({ nodes: [detailBody] });
  } catch (err) {
    const detailBody = document.getElementById('risk-detail-body');
    if (detailBody) detailBody.innerHTML = `<p class="form-error">${esc(err.message)}</p>`;
    toast(`Failed to load risk details: ${err.message}`, 'error');
  }
}

// ============================================================
//  Delete Confirmation Modal
// ============================================================

function _openDeleteConfirm(riskId, riskTitle) {
  openModal({
    title: 'Delete Risk',
    bodyHTML: `
      <div class="confirm-delete-body">
        <i data-lucide="alert-triangle" width="40" height="40" class="confirm-icon-danger"></i>
        <p>You are about to permanently delete:</p>
        <p class="confirm-subject">${esc(riskTitle)} <span class="muted">(${esc(riskId)})</span></p>
        <p class="confirm-warning">⚠ This will also delete all linked <strong>mitigations</strong> and <strong>history entries</strong>. This action cannot be undone.</p>
      </div>`,
    buttons: [
      {
        label: 'Delete Permanently',
        type: 'danger',
        onClick: () => _deleteRisk(riskId, riskTitle),
      },
      { label: 'Cancel', type: 'secondary', onClick: closeModal },
    ],
  });
  if (window.lucide) window.lucide.createIcons();
}

async function _deleteRisk(riskId, riskTitle) {
  try {
    const res = await apiFetch(`/api/risks/${riskId}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(await extractError(res));
    closeModal();
    toast(`Risk "${riskTitle}" deleted`, 'success');
    await _loadRisks();
  } catch (err) {
    toast(`Delete failed: ${err.message}`, 'error');
  }
}
