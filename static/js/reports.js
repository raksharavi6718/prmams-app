/**
 * static/js/reports.js
 * --------------------
 * PRMAMS — Reports, Exports & Data Management view (Phase 9)
 *
 * Renders:
 *  1. Reports & Exports — CSV export cards, project-wise report, Plotly chart PNG
 *  2. Data Management   — Active dataset status, Reset, CSV Templates, Upload panel
 *
 * Consumes:
 *  GET  /api/data/export/projects   ?department=&status=
 *  GET  /api/data/export/risks      ?category=&severity=
 *  GET  /api/data/export/mitigations
 *  GET  /api/data/export/summary
 *  GET  /api/data/export/project/{id}
 *  GET  /api/data/template/{entity}
 *  POST /api/data/upload            (FormData: file, entity_type, mode)
 *  POST /api/data/reset-synthetic
 *  GET  /api/metadata
 *  GET  /api/projects               (for project dropdown)
 *  GET  /api/analytics/dashboard    (for Plotly exposure snapshot)
 */

import { toast, openModal, closeModal, buildSkeleton, animateViewIn, apiFetch, downloadBlob } from './ui.js';

// ============================================================
//  HTML escaping utility
// ============================================================

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// ============================================================
//  Top-bar badge refresh helper (called after upload / reset)
// ============================================================

async function refreshMetadataBadge() {
  const badgeEl = document.getElementById('dataset-badge');
  const labelEl = document.getElementById('dataset-label');
  if (!badgeEl || !labelEl) return;
  try {
    const res  = await apiFetch('/api/metadata');
    if (!res.ok) return;
    const data = await res.json();
    const meta   = data.dataset_metadata;
    const source = meta?.source_type || meta?.dataset_name || 'Unknown';
    const isSynth = source.toLowerCase().includes('synthetic') ||
                    source.toLowerCase().includes('seed');
    labelEl.textContent = isSynth ? 'Synthetic Data' : 'Uploaded Data';
    badgeEl.className   = `dataset-badge ${isSynth ? 'synthetic' : 'uploaded'}`;
    badgeEl.title       = `Source: ${source}`;
  } catch { /* silent */ }
}

// ============================================================
//  Main render entry-point
// ============================================================

export async function renderReports(container) {
  container.innerHTML = `
    <div class="view reports-view">

      <!-- ============ REPORTS & EXPORTS ============ -->
      <div class="section-header" style="margin-bottom:8px;">
        <h2 class="section-title" style="font-size:1.1rem;">
          <i data-lucide="file-bar-chart" width="18" height="18" style="vertical-align:-3px;margin-right:6px;color:var(--accent);"></i>
          Reports &amp; Exports
        </h2>
      </div>

      <!-- Export cards grid -->
      <div class="export-cards-grid" id="export-cards-grid">
        ${_exportCardHTML('projects-card',  'folder-kanban',  '#4F46E5', 'Projects Portfolio',   'Full project list with risk metrics, budgets, and completion rates.',   _projectsFilterHTML())}
        ${_exportCardHTML('risks-card',     'shield-alert',   '#EF4444', 'Risk Register',         'Complete risk register with severity, scores, and ownership details.',   _risksFilterHTML())}
        ${_exportCardHTML('mits-card',      'shield-check',   '#10B981', 'Mitigation Actions',    'All mitigation plans with residual risk scores and progress.',           '')}
        ${_exportCardHTML('summary-card',   'bar-chart-2',    '#F59E0B', 'Executive Summary',     'Multi-section analytical portfolio summary with KPIs and breakdowns.',   '')}
      </div>

      <!-- Project-wise report card -->
      <div class="card" style="margin-top:16px;padding:20px 24px;">
        <div style="display:flex;align-items:flex-start;gap:14px;">
          <span class="export-card-icon" style="background:#EEF2FF;color:#4F46E5;">
            <i data-lucide="file-text" width="18" height="18"></i>
          </span>
          <div style="flex:1;min-width:0;">
            <div class="export-card-title">Project-Wise Detailed Report</div>
            <div class="export-card-desc">Download a comprehensive CSV for a single project: summary, all linked risks, and all mitigation actions.</div>
            <div style="display:flex;align-items:center;gap:10px;margin-top:12px;flex-wrap:wrap;">
              <select id="project-report-select" class="filter-select" style="min-width:220px;">
                <option value="">Loading projects…</option>
              </select>
              <button id="btn-download-project" class="btn btn-primary" disabled>
                <i data-lucide="download" width="14" height="14"></i>
                Download Report
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Interactive Exposure Chart -->
      <div class="card" style="margin-top:16px;padding:20px 24px;">
        <div class="section-header" style="margin-bottom:12px;">
          <span class="export-card-title">
            <i data-lucide="bar-chart-3" width="16" height="16" style="vertical-align:-2px;margin-right:6px;color:var(--accent);"></i>
            Exposure Snapshot
          </span>
          <button id="btn-dl-chart-png" class="btn btn-secondary" style="font-size:0.78rem;padding:5px 12px;">
            <i data-lucide="image" width="13" height="13"></i>
            Download Chart (PNG)
          </button>
        </div>
        <div id="exposure-chart-container" style="height:320px;">
          ${buildSkeleton('chart', 1)}
        </div>
      </div>

      <!-- ============ DATA MANAGEMENT ============ -->
      <div class="section-header" style="margin-top:32px;margin-bottom:8px;">
        <h2 class="section-title" style="font-size:1.1rem;">
          <i data-lucide="database" width="18" height="18" style="vertical-align:-3px;margin-right:6px;color:#10B981;"></i>
          Data Management
        </h2>
      </div>

      <!-- Active Dataset Status -->
      <div class="card" id="dataset-status-card" style="padding:20px 24px;margin-bottom:16px;">
        ${buildSkeleton('kpi', 1)}
      </div>

      <!-- CSV Templates strip -->
      <div class="card" style="padding:18px 24px;margin-bottom:16px;">
        <div class="export-card-title" style="margin-bottom:10px;">
          <i data-lucide="file-down" width="15" height="15" style="vertical-align:-2px;margin-right:5px;color:#2563EB;"></i>
          Download CSV Templates
        </div>
        <p style="font-size:0.8rem;color:var(--text-muted);margin-bottom:14px;">
          Download a template with column headers and one example row to guide your upload.
        </p>
        <div class="template-strip">
          <button class="btn btn-secondary template-btn" data-tpl="projects" data-filename="template_projects.csv">
            <i data-lucide="folder-kanban" width="14" height="14"></i>
            Projects Template
          </button>
          <button class="btn btn-secondary template-btn" data-tpl="risks" data-filename="template_risks.csv">
            <i data-lucide="shield-alert" width="14" height="14"></i>
            Risks Template
          </button>
          <button class="btn btn-secondary template-btn" data-tpl="mitigations" data-filename="template_mitigations.csv">
            <i data-lucide="shield-check" width="14" height="14"></i>
            Mitigations Template
          </button>
        </div>
      </div>

      <!-- CSV Upload Panel -->
      <div class="card" id="upload-panel" style="padding:20px 24px;margin-bottom:16px;">
        <div class="export-card-title" style="margin-bottom:4px;">
          <i data-lucide="upload" width="15" height="15" style="vertical-align:-2px;margin-right:5px;color:#2563EB;"></i>
          Upload CSV Data
        </div>
        <p style="font-size:0.8rem;color:var(--text-muted);margin-bottom:16px;">
          Import a CSV file into the database. All rows are validated before any changes are saved.
        </p>

        <!-- Controls row -->
        <div style="display:flex;gap:14px;flex-wrap:wrap;margin-bottom:16px;align-items:flex-end;">
          <div>
            <label class="upload-label">Entity Type</label>
            <select id="upload-entity" class="filter-select">
              <option value="projects">Projects</option>
              <option value="risks">Risks</option>
              <option value="mitigations">Mitigations</option>
            </select>
          </div>
          <div>
            <label class="upload-label">Import Mode</label>
            <select id="upload-mode" class="filter-select">
              <option value="append">Append (add rows)</option>
              <option value="replace">Replace (clear table first)</option>
            </select>
          </div>
        </div>

        <!-- Replace warning -->
        <div id="replace-warning" class="replace-warning" style="display:none;">
          <i data-lucide="alert-triangle" width="14" height="14"></i>
          <strong>Destructive operation:</strong> Replace mode will delete <em>all existing rows</em> in the selected table (and dependent tables) before importing. This cannot be undone.
        </div>

        <!-- Drop zone -->
        <div id="dropzone" class="dropzone" tabindex="0" role="button" aria-label="Drag and drop CSV file or click to browse">
          <input type="file" id="csv-file-input" accept=".csv" style="display:none;" aria-hidden="true" />
          <i data-lucide="upload-cloud" width="32" height="32" style="color:var(--text-muted);margin-bottom:8px;"></i>
          <div style="font-size:0.88rem;font-weight:600;color:var(--text-secondary);">Drag &amp; drop a CSV file here</div>
          <div style="font-size:0.78rem;color:var(--text-muted);margin-top:4px;">or <span class="dropzone-browse-link">click to browse</span></div>
          <div id="dropzone-filename" class="dropzone-filename" style="display:none;"></div>
        </div>

        <!-- Upload button -->
        <div style="display:flex;gap:10px;margin-top:14px;align-items:center;">
          <button id="btn-upload" class="btn btn-primary" disabled>
            <i data-lucide="upload-cloud" width="14" height="14"></i>
            Upload &amp; Import
          </button>
          <button id="btn-clear-file" class="btn btn-secondary" style="display:none;">
            <i data-lucide="x" width="13" height="13"></i>
            Clear
          </button>
          <span id="upload-spinner" style="display:none;" class="spin" aria-label="Uploading">
            <i data-lucide="loader-2" width="16" height="16"></i>
          </span>
        </div>

        <!-- Upload result panel (injected here) -->
        <div id="upload-result"></div>
      </div>

    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);

  // Wire everything up
  _bindExportCards();
  _bindTemplateDownloads();
  await _loadProjectDropdown();
  _bindProjectReport();
  await _loadExposureChart();
  await _loadDatasetStatus();
  _bindResetButton();
  _bindUploadPanel();
}

// ============================================================
//  Export card HTML builder
// ============================================================

function _exportCardHTML(id, icon, iconColor, title, desc, filtersHTML) {
  return `
  <div class="export-card card" id="${esc(id)}">
    <div style="display:flex;align-items:flex-start;gap:14px;">
      <span class="export-card-icon" style="background:${esc(iconColor)}18;color:${esc(iconColor)};">
        <i data-lucide="${esc(icon)}" width="18" height="18"></i>
      </span>
      <div style="flex:1;min-width:0;">
        <div class="export-card-title">${esc(title)}</div>
        <div class="export-card-desc">${esc(desc)}</div>
        ${filtersHTML ? `<div class="export-filters">${filtersHTML}</div>` : ''}
        <button class="btn btn-primary export-btn" data-card="${esc(id)}" style="margin-top:12px;">
          <i data-lucide="download" width="14" height="14"></i>
          Download CSV
        </button>
      </div>
    </div>
  </div>`;
}

function _projectsFilterHTML() {
  return `
    <input type="text" placeholder="Filter by Department" class="filter-input export-filter" data-filter="department" />
    <select class="filter-select export-filter" data-filter="status">
      <option value="">All Statuses</option>
      <option>Planning</option><option>Active</option>
      <option>On Hold</option><option>Completed</option><option>At Risk</option>
    </select>`;
}

function _risksFilterHTML() {
  return `
    <select class="filter-select export-filter" data-filter="category">
      <option value="">All Categories</option>
      <option>Financial</option><option>Technical</option><option>Operational</option>
      <option>Resource</option><option>Schedule</option><option>Security</option>
      <option>Environmental</option><option>Compliance</option>
    </select>
    <select class="filter-select export-filter" data-filter="severity">
      <option value="">All Severities</option>
      <option>Low</option><option>Medium</option><option>High</option><option>Critical</option>
    </select>`;
}

// ============================================================
//  Template download buttons (authenticated blob download)
// ============================================================

function _bindTemplateDownloads() {
  document.querySelectorAll('.template-btn[data-tpl]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const tpl      = btn.dataset.tpl;
      const filename = btn.dataset.filename || `template_${tpl}.csv`;
      await downloadBlob(`/api/data/template/${encodeURIComponent(tpl)}`, filename);
    });
  });
}

// ============================================================
//  Export card click → trigger CSV download
// ============================================================

function _bindExportCards() {
  const urlMap = {
    'projects-card':  '/api/data/export/projects',
    'risks-card':     '/api/data/export/risks',
    'mits-card':      '/api/data/export/mitigations',
    'summary-card':   '/api/data/export/summary',
  };

  document.querySelectorAll('.export-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const cardId = btn.dataset.card;
      const base   = urlMap[cardId];
      if (!base) return;

      const card = document.getElementById(cardId);
      const params = new URLSearchParams();
      card?.querySelectorAll('.export-filter').forEach(el => {
        const key = el.dataset.filter;
        const val = el.value.trim();
        if (key && val) params.set(key, val);
      });

      const url = params.toString() ? `${base}?${params}` : base;
      const filename = base.split('/').pop() + '.csv';
      await downloadBlob(url, filename);
    });
  });
}

// ============================================================
//  Project dropdown & project-wise report
// ============================================================

async function _loadProjectDropdown() {
  const sel = document.getElementById('project-report-select');
  const btn = document.getElementById('btn-download-project');
  if (!sel) return;

  try {
    const res  = await apiFetch('/api/projects');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const projects = data.projects || data || [];

    sel.innerHTML = projects.length
      ? `<option value="">Select a project…</option>` +
        projects.map(p => `<option value="${esc(p.project_id)}">${esc(p.project_id)} — ${esc(p.project_name)}</option>`).join('')
      : `<option value="">No projects available</option>`;
  } catch {
    sel.innerHTML = `<option value="">Failed to load projects</option>`;
  }

  sel.addEventListener('change', () => {
    if (btn) btn.disabled = !sel.value;
  });
}

function _bindProjectReport() {
  const btn = document.getElementById('btn-download-project');
  const sel = document.getElementById('project-report-select');
  if (!btn || !sel) return;

  btn.addEventListener('click', async () => {
    const pid = sel.value.trim();
    if (!pid) return;
    await downloadBlob(
      `/api/data/export/project/${encodeURIComponent(pid)}`,
      `report_${pid}.csv`,
    );
  });
}

// ============================================================
//  Plotly Exposure Snapshot Chart
// ============================================================

async function _loadExposureChart() {
  const container = document.getElementById('exposure-chart-container');
  if (!container) return;

  try {
    const res  = await apiFetch('/api/analytics/dashboard');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    // department_analysis returned by GET /api/analytics/dashboard
    const deptData = data.department_analysis || [];
    if (!deptData.length) {
      container.innerHTML = '<p style="color:var(--text-muted);font-size:0.85rem;padding:40px 0;text-align:center;">No exposure data available.</p>';
      return;
    }

    const labels  = deptData.map(d => d.department);
    const totals  = deptData.map(d => d.avg_risk_score || 0);
    const crits   = deptData.map(d => d.critical_count || 0);

    container.innerHTML = '';
    container.id = 'exposure-chart-plotly';

    if (window.Plotly) {
      await window.Plotly.newPlot(
        'exposure-chart-plotly',
        [
          {
            type: 'bar',
            name: 'Total Exposure',
            x: labels,
            y: totals,
            marker: { color: '#4F46E5' },
          },
          {
            type: 'bar',
            name: 'Critical Risks',
            x: labels,
            y: crits,
            marker: { color: '#EF4444' },
          },
        ],
        {
          barmode: 'group',
          margin: { t: 20, b: 60, l: 50, r: 20 },
          paper_bgcolor: 'rgba(0,0,0,0)',
          plot_bgcolor:  'rgba(0,0,0,0)',
          font: { family: 'Inter, system-ui, sans-serif', size: 11, color: '#475569' },
          xaxis: { tickangle: -20, gridcolor: '#E2E8F0' },
          yaxis: { gridcolor: '#E2E8F0' },
          legend: { orientation: 'h', y: -0.25 },
        },
        { responsive: true, displaylogo: false },
      );
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);font-size:0.85rem;padding:40px 0;text-align:center;">Plotly not available.</p>';
    }
  } catch (err) {
    if (container) container.innerHTML = `<p style="color:var(--status-error);font-size:0.85rem;padding:40px 0;text-align:center;">Failed to load chart: ${esc(err.message)}</p>`;
  }

  // Wire the PNG download button
  const dlBtn = document.getElementById('btn-dl-chart-png');
  if (dlBtn) {
    dlBtn.addEventListener('click', () => {
      if (window.Plotly && document.getElementById('exposure-chart-plotly')) {
        window.Plotly.downloadImage('exposure-chart-plotly', {
          format: 'png',
          filename: 'exposure_snapshot',
          width: 1200,
          height: 500,
        });
      } else {
        toast('Chart not ready — please wait for data to load.', 'warning');
      }
    });
  }
}

// ============================================================
//  Active Dataset Status Card
// ============================================================

async function _loadDatasetStatus() {
  const card = document.getElementById('dataset-status-card');
  if (!card) return;

  try {
    const res  = await apiFetch('/api/metadata');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    _renderDatasetStatus(card, data);
  } catch (err) {
    card.innerHTML = `<p style="color:var(--status-error);font-size:0.85rem;">Failed to load dataset info: ${esc(err.message)}</p>`;
  }
}

function _renderDatasetStatus(card, data) {
  const meta   = data.dataset_metadata || {};
  const source = meta.source_type || 'unknown';
  const label  = meta.label || (source === 'synthetic' ? 'Seed-42 Synthetic Dataset' : 'Uploaded Dataset');
  const isSynth = source.toLowerCase().includes('synthetic') || source.toLowerCase().includes('seed');

  let counts = {};
  if (typeof meta.record_counts_json === 'object' && meta.record_counts_json !== null) {
    counts = meta.record_counts_json;
  } else if (typeof meta.record_counts_json === 'string') {
    try { counts = JSON.parse(meta.record_counts_json); } catch { /* ignore */ }
  }

  const projectCount    = counts.projects    ?? data.project_count    ?? '—';
  const riskCount       = counts.risks        ?? data.risk_count        ?? '—';
  const mitigationCount = counts.mitigations  ?? data.mitigation_count  ?? '—';

  card.innerHTML = `
    <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap;">
      <div style="display:flex;align-items:flex-start;gap:14px;">
        <span class="export-card-icon" style="background:${isSynth ? '#EEF2FF' : '#D1FAE5'};color:${isSynth ? '#4F46E5' : '#065F46'};">
          <i data-lucide="${isSynth ? 'database' : 'upload-cloud'}" width="18" height="18"></i>
        </span>
        <div>
          <div style="font-size:0.95rem;font-weight:700;color:var(--text-primary);margin-bottom:3px;">${esc(label)}</div>
          <div style="font-size:0.8rem;color:var(--text-muted);">Source type: <strong>${esc(isSynth ? 'Synthetic Data' : 'Uploaded Data')}</strong></div>
          <div class="dataset-counts" style="margin-top:10px;">
            <span class="count-pill"><i data-lucide="folder-kanban" width="12" height="12"></i>${esc(String(projectCount))} Projects</span>
            <span class="count-pill"><i data-lucide="shield-alert" width="12" height="12"></i>${esc(String(riskCount))} Risks</span>
            <span class="count-pill"><i data-lucide="shield-check" width="12" height="12"></i>${esc(String(mitigationCount))} Mitigations</span>
          </div>
        </div>
      </div>
      <button id="btn-reset-synthetic" class="btn btn-secondary" style="white-space:nowrap;border-color:#EF4444;color:#EF4444;" title="Reset to Synthetic Data">
        <i data-lucide="rotate-ccw" width="13" height="13"></i>
        Reset to Synthetic Data
      </button>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [card] });
  _bindResetButton();
}

// ============================================================
//  Reset to Synthetic Data
// ============================================================

function _bindResetButton() {
  const btn = document.getElementById('btn-reset-synthetic');
  if (!btn) return;

  // Prevent double-binding
  const newBtn = btn.cloneNode(true);
  btn.parentNode?.replaceChild(newBtn, btn);

  newBtn.addEventListener('click', () => {
    openModal({
      title: 'Reset to Synthetic Data',
      bodyHTML: `
        <p style="color:var(--text-secondary);font-size:0.9rem;line-height:1.6;">
          This will <strong>permanently delete all current data</strong> (projects, risks, mitigations)
          and restore the <strong>seed-42 synthetic demo dataset</strong>.
        </p>
        <p style="color:var(--status-error);font-size:0.82rem;margin-top:10px;">
          <i data-lucide="alert-triangle" width="13" height="13" style="vertical-align:-2px;"></i>
          Any uploaded data will be lost and cannot be recovered.
        </p>`,
      buttons: [
        {
          label: 'Cancel',
          type: 'secondary',
          onClick: () => closeModal(),
        },
        {
          label: 'Reset Now',
          type: 'primary',
          onClick: async () => {
            closeModal();
            await _doReset();
          },
        },
      ],
    });
    if (window.lucide) window.lucide.createIcons();
  });
}

async function _doReset() {
  try {
    const res  = await apiFetch('/api/data/reset-synthetic', { method: 'POST' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    await res.json();

    toast('Synthetic dataset restored successfully.', 'success');
    await refreshMetadataBadge();

    // Refresh the status card
    const card = document.getElementById('dataset-status-card');
    if (card) {
      card.innerHTML = buildSkeleton('kpi', 1);
      await _loadDatasetStatus();
    }
  } catch (err) {
    toast(`Reset failed: ${err.message}`, 'error');
  }
}

// ============================================================
//  CSV Upload Panel
// ============================================================

function _bindUploadPanel() {
  const dropzone    = document.getElementById('dropzone');
  const fileInput   = document.getElementById('csv-file-input');
  const entitySel   = document.getElementById('upload-entity');
  const modeSel     = document.getElementById('upload-mode');
  const uploadBtn   = document.getElementById('btn-upload');
  const clearBtn    = document.getElementById('btn-clear-file');
  const filenameEl  = document.getElementById('dropzone-filename');
  const warning     = document.getElementById('replace-warning');

  if (!dropzone || !fileInput) return;

  let _selectedFile = null;

  // --- Mode warning ---
  modeSel?.addEventListener('change', () => {
    if (warning) warning.style.display = modeSel.value === 'replace' ? 'flex' : 'none';
    if (window.lucide) window.lucide.createIcons({ nodes: [warning] });
  });

  // --- Dropzone click ---
  dropzone.addEventListener('click', () => fileInput.click());
  dropzone.addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); }
  });

  // --- Drag events ---
  dropzone.addEventListener('dragover', e => { e.preventDefault(); dropzone.classList.add('drag-over'); });
  dropzone.addEventListener('dragleave',  () => dropzone.classList.remove('drag-over'));
  dropzone.addEventListener('drop', e => {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
    const f = e.dataTransfer?.files?.[0];
    if (f) _setFile(f);
  });

  // --- File input change ---
  fileInput.addEventListener('change', () => {
    if (fileInput.files?.[0]) _setFile(fileInput.files[0]);
  });

  function _setFile(file) {
    if (!file.name.toLowerCase().endsWith('.csv')) {
      toast('Please select a .csv file.', 'warning');
      return;
    }
    _selectedFile = file;
    if (filenameEl) {
      filenameEl.textContent = `📄 ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
      filenameEl.style.display = 'block';
    }
    dropzone.classList.add('has-file');
    if (uploadBtn) uploadBtn.disabled = false;
    if (clearBtn)  clearBtn.style.display = 'inline-flex';
    // Clear any previous result
    const result = document.getElementById('upload-result');
    if (result) result.innerHTML = '';
  }

  // --- Clear ---
  clearBtn?.addEventListener('click', () => {
    _selectedFile = null;
    fileInput.value = '';
    if (filenameEl) { filenameEl.textContent = ''; filenameEl.style.display = 'none'; }
    dropzone.classList.remove('has-file');
    if (uploadBtn) uploadBtn.disabled = true;
    if (clearBtn)  clearBtn.style.display = 'none';
    const result = document.getElementById('upload-result');
    if (result) result.innerHTML = '';
  });

  // --- Upload ---
  uploadBtn?.addEventListener('click', async () => {
    if (!_selectedFile) return;

    const entity   = entitySel?.value || 'projects';
    const mode     = modeSel?.value   || 'append';
    const spinner  = document.getElementById('upload-spinner');

    // Loading state
    uploadBtn.disabled = true;
    if (spinner)   spinner.style.display = 'inline-flex';
    if (clearBtn)  clearBtn.style.display = 'none';

    const fd = new FormData();
    fd.append('file', _selectedFile);
    fd.append('entity_type', entity);
    fd.append('mode', mode);

    try {
      const res  = await apiFetch('/api/data/upload', { method: 'POST', body: fd });
      const json = await res.json();

      if (res.ok) {
        _renderUploadSuccess(json);
        toast(`Imported ${json.rows_imported} row(s) successfully.`, 'success');
        await refreshMetadataBadge();
        const card = document.getElementById('dataset-status-card');
        if (card) {
          card.innerHTML = buildSkeleton('kpi', 1);
          await _loadDatasetStatus();
        }
      } else {
        // 422 or other errors
        _renderUploadError(json);
      }
    } catch (err) {
      const result = document.getElementById('upload-result');
      if (result) result.innerHTML = `<p class="upload-error-msg">Network error: ${esc(err.message)}</p>`;
      toast(`Upload failed: ${err.message}`, 'error');
    } finally {
      uploadBtn.disabled = false;
      if (spinner)  spinner.style.display = 'none';
      if (clearBtn) clearBtn.style.display = 'inline-flex';
      if (window.lucide) window.lucide.createIcons({ nodes: [document.getElementById('upload-panel')] });
    }
  });
}

// ============================================================
//  Upload result renderers
// ============================================================

function _renderUploadSuccess(json) {
  const result = document.getElementById('upload-result');
  if (!result) return;

  const counts = json.record_counts || {};
  result.innerHTML = `
    <div class="upload-success-card">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px;">
        <i data-lucide="check-circle-2" width="20" height="20" style="color:#10B981;flex-shrink:0;"></i>
        <strong style="font-size:0.95rem;color:#065F46;">Import successful — ${esc(String(json.rows_imported))} row(s) saved</strong>
      </div>
      <div style="font-size:0.82rem;color:#374151;">
        File: <strong>${esc(json.filename)}</strong> &nbsp;·&nbsp;
        Entity: <strong>${esc(json.entity_type)}</strong> &nbsp;·&nbsp;
        Mode: <strong>${esc(json.mode)}</strong>
      </div>
      ${Object.keys(counts).length ? `
      <div class="dataset-counts" style="margin-top:10px;">
        <span class="count-pill"><i data-lucide="folder-kanban" width="12" height="12"></i>${esc(String(counts.projects ?? '—'))} Projects</span>
        <span class="count-pill"><i data-lucide="shield-alert" width="12" height="12"></i>${esc(String(counts.risks ?? '—'))} Risks</span>
        <span class="count-pill"><i data-lucide="shield-check" width="12" height="12"></i>${esc(String(counts.mitigations ?? '—'))} Mitigations</span>
      </div>` : ''}
    </div>`;
  if (window.lucide) window.lucide.createIcons({ nodes: [result] });
}

function _renderUploadError(json) {
  const result = document.getElementById('upload-result');
  if (!result) return;

  const detail = json.detail;

  // Simple string error
  if (typeof detail === 'string') {
    result.innerHTML = `<div class="upload-error-card"><i data-lucide="x-circle" width="16" height="16"></i> ${esc(detail)}</div>`;
    if (window.lucide) window.lucide.createIcons({ nodes: [result] });
    return;
  }

  // Missing columns error
  if (detail?.missing_columns) {
    result.innerHTML = `
      <div class="upload-error-card">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
          <i data-lucide="x-circle" width="16" height="16"></i>
          <strong>${esc(detail.message || 'Missing required columns.')}</strong>
        </div>
        <div style="font-size:0.82rem;">Missing: ${detail.missing_columns.map(c => `<code>${esc(c)}</code>`).join(', ')}</div>
      </div>`;
    if (window.lucide) window.lucide.createIcons({ nodes: [result] });
    return;
  }

  // Row-level validation errors
  const errors = detail?.errors || [];
  const msg    = detail?.message || 'Validation failed. No records were saved.';

  const rowsHTML = errors.slice(0, 100).map(e => `
    <tr>
      <td class="err-cell">${esc(String(e.row ?? ''))}</td>
      <td class="err-cell"><code>${esc(e.column ?? '')}</code></td>
      <td class="err-cell err-msg">${esc(e.message ?? '')}</td>
    </tr>`).join('');

  const truncNote = errors.length > 100
    ? `<p style="font-size:0.78rem;color:var(--text-muted);margin-top:8px;">Showing first 100 of ${errors.length} errors.</p>`
    : '';

  result.innerHTML = `
    <div class="upload-error-card">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:12px;">
        <i data-lucide="x-circle" width="16" height="16"></i>
        <strong>${esc(msg)}</strong>
      </div>
      <div style="overflow-x:auto;">
        <table class="error-table">
          <thead>
            <tr>
              <th class="err-th">Row</th>
              <th class="err-th">Column</th>
              <th class="err-th">Issue</th>
            </tr>
          </thead>
          <tbody>${rowsHTML}</tbody>
        </table>
      </div>
      ${truncNote}
    </div>`;
  if (window.lucide) window.lucide.createIcons({ nodes: [result] });
  toast(`${errors.length} validation error(s). Zero rows saved.`, 'error');
}
