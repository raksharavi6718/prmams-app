/**
 * static/js/ai_analyzer.js
 * -------------------------
 * IBM watsonx.ai-powered AI Risk Analyzer view for PRMAMS.
 *
 * Reuses: apiFetch, severityBadge, toast, buildSkeleton, animateViewIn (from ui.js)
 * Charts:  Plotly.js (sector bar chart + severity donut)
 */

import { apiFetch, severityBadge, toast, buildSkeleton, animateViewIn } from './ui.js';

// ============================================================
//  Constants
// ============================================================

const ALL_SECTORS = [
  'Technical', 'Financial', 'Security', 'Operational',
  'Human Resources', 'Schedule', 'Legal', 'Environmental',
];

const SECTOR_ICONS = {
  'Technical':       'cpu',
  'Financial':       'dollar-sign',
  'Security':        'shield',
  'Operational':     'settings',
  'Human Resources': 'users',
  'Schedule':        'clock',
  'Legal':           'scale',
  'Environmental':   'leaf',
};

const SEVERITY_COLORS = {
  Critical: '#EF4444',
  High:     '#F97316',
  Medium:   '#F59E0B',
  Low:      '#10B981',
};

const SECTOR_COLORS = [
  '#4F46E5', '#3B82F6', '#EF4444', '#F97316',
  '#8B5CF6', '#06B6D4', '#10B981', '#F59E0B',
];

// ============================================================
//  State
// ============================================================

let _results      = null;   // last API result
let _sectorFilter = null;   // null = all
let _severityFilter = '';
let _searchQuery  = '';

// ============================================================
//  Main render entry-point
// ============================================================

export function renderAiAnalyzer(container) {
  // Reset state on each view load
  _results      = null;
  _sectorFilter = null;
  _severityFilter = '';
  _searchQuery  = '';

  container.innerHTML = `
    <div class="view" id="ai-analyzer-view">

      <!-- ── Input Card ──────────────────────────────────── -->
      <div class="card" style="margin-bottom:24px;" id="ai-input-card">
        <div class="card-header">
          <span class="card-title">
            <i data-lucide="brain-circuit" width="16" height="16" style="color:var(--accent)"></i>
            AI Risk Analyzer — IBM watsonx.ai
          </span>
          <span id="ai-engine-badge" style="font-size:0.75rem;color:var(--text-muted);">
            Powered by <strong>AI Risk Engine</strong>
          </span>
        </div>
        <div class="card-body">
          <div class="modal-form">
            <div class="form-group">
              <label class="form-label" for="ai-project-name">
                Project Name <span class="req">*</span>
              </label>
              <input
                id="ai-project-name"
                class="form-input"
                type="text"
                placeholder="e.g. Next-Gen Payment Gateway Migration"
                maxlength="200"
              />
            </div>
            <div class="form-group">
              <label class="form-label" for="ai-project-desc">
                Detailed Project Description <span class="req">*</span>
              </label>
              <textarea
                id="ai-project-desc"
                class="form-input form-textarea"
                rows="5"
                placeholder="Describe the project scope, technology stack, team size, timeline, budget constraints, and any known challenges. The more detail you provide, the more precise the risk analysis will be."
              ></textarea>
            </div>
            <div id="ai-form-error" class="form-error" style="display:none;"></div>
            <div style="display:flex;gap:10px;align-items:center;">
              <button class="btn btn-primary" id="ai-analyze-btn">
                <i data-lucide="zap" width="14" height="14"></i>
                Analyze Risks with watsonx.ai
              </button>
              <button class="btn btn-secondary" id="ai-clear-btn" style="display:none;">
                <i data-lucide="x" width="14" height="14"></i>
                Clear Results
              </button>
              <span id="ai-loading-msg" style="display:none;font-size:0.82rem;color:var(--text-muted);">
                <i data-lucide="loader" width="14" height="14" class="spin" style="vertical-align:middle;margin-right:4px;"></i>
                Analyzing with watsonx.ai — this may take 10–30 seconds…
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- ── Results Dashboard ───────────────────────────── -->
      <div id="ai-results-area" style="display:none;"></div>

    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);
  _bindInputEvents(container);
}

// ============================================================
//  Input event wiring
// ============================================================

function _bindInputEvents(container) {
  const analyzeBtn = container.querySelector('#ai-analyze-btn');
  const clearBtn   = container.querySelector('#ai-clear-btn');

  analyzeBtn?.addEventListener('click', () => _runAnalysis(container));
  clearBtn?.addEventListener('click',   () => _clearResults(container));

  // Allow Enter in project name field to trigger analysis
  container.querySelector('#ai-project-name')?.addEventListener('keydown', e => {
    if (e.key === 'Enter') _runAnalysis(container);
  });
}

// ============================================================
//  Run analysis
// ============================================================

async function _runAnalysis(container) {
  const nameEl  = container.querySelector('#ai-project-name');
  const descEl  = container.querySelector('#ai-project-desc');
  const errEl   = container.querySelector('#ai-form-error');
  const btn     = container.querySelector('#ai-analyze-btn');
  const loadMsg = container.querySelector('#ai-loading-msg');

  const name = nameEl?.value?.trim() || '';
  const desc = descEl?.value?.trim() || '';

  // Validate
  if (!name || !desc) {
    errEl.textContent = 'Both Project Name and Project Description are required.';
    errEl.style.display = 'block';
    return;
  }
  errEl.style.display = 'none';

  // Loading state
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader" width="14" height="14" class="spin"></i> Analyzing…`;
  loadMsg.style.display = 'inline-flex';
  if (window.lucide) window.lucide.createIcons({ nodes: [btn, loadMsg] });

  // Show skeleton in results area
  const resultsArea = container.querySelector('#ai-results-area');
  resultsArea.style.display = 'block';
  resultsArea.innerHTML = `
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:24px;">
      ${buildSkeleton('kpi', 4)}
    </div>
    ${buildSkeleton('chart')}`;

  try {
    const res = await apiFetch('/api/ai-risk-analyzer', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({
        project_name:        name,
        project_description: desc,
      }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(errData.detail || `HTTP ${res.status}`);
    }

    _results = await res.json();
    _sectorFilter   = null;
    _severityFilter = '';
    _searchQuery    = '';

    // Update engine badge to reflect the active provider
    const badge = container.querySelector('#ai-engine-badge');
    if (badge) {
      const providerLabels = {
        'watsonx.ai':         'watsonx.ai',
        'gemini':             'Gemini AI',
        'smart-rule-engine':  'Smart Rule Engine',
      };
      const label = providerLabels[_results.provider_used] || _results.provider_used || 'AI Risk Engine';
      badge.innerHTML = `Powered by <strong>${label}</strong>`;
    }

    _renderResults(container, name);
    container.querySelector('#ai-clear-btn').style.display = 'inline-flex';
    toast(`Analysis complete — ${_results.total_risks} risks identified`, 'success');
  } catch (err) {
    resultsArea.innerHTML = `
      <div class="alert-banner">
        <div class="alert-banner-title">
          <i data-lucide="x-circle" width="14" height="14"></i>
          Analysis Failed
        </div>
        <div style="font-size:0.83rem;color:var(--text-secondary);">${err.message}</div>
      </div>`;
    if (window.lucide) window.lucide.createIcons({ nodes: [resultsArea] });
    toast(`Analysis failed: ${err.message}`, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="zap" width="14" height="14"></i> Analyze Risks with watsonx.ai`;
    loadMsg.style.display = 'none';
    if (window.lucide) window.lucide.createIcons({ nodes: [btn] });
  }
}

// ============================================================
//  Clear results
// ============================================================

function _clearResults(container) {
  _results      = null;
  _sectorFilter = null;
  _severityFilter = '';
  _searchQuery  = '';

  const resultsArea = container.querySelector('#ai-results-area');
  resultsArea.style.display = 'none';
  resultsArea.innerHTML = '';
  container.querySelector('#ai-clear-btn').style.display = 'none';
  container.querySelector('#ai-project-name').value = '';
  container.querySelector('#ai-project-desc').value = '';
}

// ============================================================
//  Render results dashboard
// ============================================================

function _renderResults(container, projectName) {
  const { summary, risks, total_risks, sector_counts, severity_counts, total_exposure } = _results;
  const resultsArea = container.querySelector('#ai-results-area');

  resultsArea.innerHTML = `

    <!-- KPI Strip -->
    <div class="kpi-grid" id="ai-kpi-grid" style="margin-bottom:20px;">
      ${_kpiCard('Total Risks',    total_risks,                    'layers',       '#4F46E5')}
      ${_kpiCard('Critical',       severity_counts.Critical || 0, 'alert-octagon', '#EF4444')}
      ${_kpiCard('High',           severity_counts.High     || 0, 'trending-up',   '#F97316')}
      ${_kpiCard('Medium',         severity_counts.Medium   || 0, 'activity',      '#F59E0B')}
      ${_kpiCard('Low',            severity_counts.Low      || 0, 'check-circle',  '#10B981')}
      ${_kpiCard('Total Exposure', total_exposure,                'bar-chart-2',   '#6366F1')}
    </div>

    <!-- Executive Summary -->
    <div class="card" style="margin-bottom:20px;">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="file-text" width="14" height="14" style="color:var(--accent)"></i>
          Executive Summary — ${_escHtml(projectName)}
        </span>
      </div>
      <div class="card-body">
        <p style="font-size:0.88rem;color:var(--text-secondary);line-height:1.7;">${_escHtml(summary)}</p>
      </div>
    </div>

    <!-- 8-Sector Grid -->
    <div style="margin-bottom:20px;">
      <div class="section-header">
        <div class="section-title">Risk Distribution by Sector</div>
        <button class="btn btn-secondary btn-sm" id="ai-clear-sector-filter" style="display:none;">
          <i data-lucide="x" width="12" height="12"></i> Clear Filter
        </button>
      </div>
      <div id="ai-sector-grid" style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;">
        ${ALL_SECTORS.map((s, i) => _sectorCard(s, sector_counts[s] || 0, i)).join('')}
      </div>
    </div>

    <!-- Charts -->
    <div class="section-grid cols-2" style="margin-bottom:20px;">
      <div class="card">
        <div class="card-header">
          <span class="card-title">
            <i data-lucide="bar-chart-3" width="14" height="14" style="color:var(--accent)"></i>
            Sector-Wise Risk Count
          </span>
        </div>
        <div class="card-body" style="padding:12px;">
          <div id="ai-chart-sector" class="chart-wrap"></div>
        </div>
      </div>
      <div class="card">
        <div class="card-header">
          <span class="card-title">
            <i data-lucide="pie-chart" width="14" height="14" style="color:var(--accent)"></i>
            Severity Distribution
          </span>
        </div>
        <div class="card-body" style="padding:12px;">
          <div id="ai-chart-severity" class="chart-wrap"></div>
        </div>
      </div>
    </div>

    <!-- Filter Bar + Risk List -->
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="shield-alert" width="14" height="14" style="color:var(--accent)"></i>
          Risk Cards
        </span>
        <span id="ai-risk-count-pill" class="an-count-pill">${total_risks} risks</span>
      </div>
      <div class="card-body" style="padding:14px 16px;">

        <!-- Filters -->
        <div class="view-toolbar" style="margin-bottom:14px;">
          <div class="toolbar-left">
            <div class="search-wrap">
              <i data-lucide="search" class="search-icon" width="14" height="14"></i>
              <input
                id="ai-search"
                class="search-input"
                type="text"
                placeholder="Search risks…"
                value=""
              />
            </div>
            <select id="ai-sector-select" class="filter-select">
              <option value="">All Sectors</option>
              ${ALL_SECTORS.map(s => `<option value="${s}">${s}</option>`).join('')}
            </select>
            <select id="ai-severity-select" class="filter-select">
              <option value="">All Severities</option>
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
        </div>

        <!-- Risk List -->
        <div id="ai-risk-list"></div>
      </div>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [resultsArea] });

  // Render charts
  _renderSectorChart(sector_counts);
  _renderSeverityChart(severity_counts);

  // Render risk cards
  _renderRiskList(resultsArea, risks);

  // Bind filter events
  _bindFilterEvents(container, resultsArea);
  _bindSectorGridEvents(container, resultsArea);
}

// ============================================================
//  Filter events
// ============================================================

function _bindFilterEvents(container, resultsArea) {
  const searchEl   = resultsArea.querySelector('#ai-search');
  const sectorSel  = resultsArea.querySelector('#ai-sector-select');
  const severitySel = resultsArea.querySelector('#ai-severity-select');

  const refresh = () => {
    _searchQuery    = searchEl?.value?.toLowerCase() || '';
    _severityFilter = severitySel?.value || '';
    if (!_sectorFilter) sectorSel.value = '';
    _renderRiskList(resultsArea, _results.risks);
  };

  searchEl?.addEventListener('input', refresh);
  sectorSel?.addEventListener('change', e => {
    _sectorFilter = e.target.value || null;
    _highlightSectorCard(resultsArea, _sectorFilter);
    _showClearSectorBtn(resultsArea, !!_sectorFilter);
    _renderRiskList(resultsArea, _results.risks);
  });
  severitySel?.addEventListener('change', refresh);
}

function _bindSectorGridEvents(container, resultsArea) {
  resultsArea.querySelectorAll('.ai-sector-card').forEach(card => {
    card.addEventListener('click', () => {
      const sector = card.dataset.sector;
      if (_sectorFilter === sector) {
        _sectorFilter = null;
      } else {
        _sectorFilter = sector;
      }
      // Sync the select
      const sel = resultsArea.querySelector('#ai-sector-select');
      if (sel) sel.value = _sectorFilter || '';
      _highlightSectorCard(resultsArea, _sectorFilter);
      _showClearSectorBtn(resultsArea, !!_sectorFilter);
      _renderRiskList(resultsArea, _results.risks);
    });
  });

  resultsArea.querySelector('#ai-clear-sector-filter')?.addEventListener('click', () => {
    _sectorFilter = null;
    const sel = resultsArea.querySelector('#ai-sector-select');
    if (sel) sel.value = '';
    _highlightSectorCard(resultsArea, null);
    _showClearSectorBtn(resultsArea, false);
    _renderRiskList(resultsArea, _results.risks);
  });
}

function _highlightSectorCard(resultsArea, activeSector) {
  resultsArea.querySelectorAll('.ai-sector-card').forEach(card => {
    const isActive = activeSector ? card.dataset.sector === activeSector : false;
    card.style.outline = isActive ? '2px solid var(--accent)' : '';
    card.style.outlineOffset = isActive ? '2px' : '';
  });
}

function _showClearSectorBtn(resultsArea, show) {
  const btn = resultsArea.querySelector('#ai-clear-sector-filter');
  if (btn) btn.style.display = show ? 'inline-flex' : 'none';
}

// ============================================================
//  Risk list rendering
// ============================================================

function _renderRiskList(resultsArea, risks) {
  const listEl = resultsArea.querySelector('#ai-risk-list');
  const countPill = resultsArea.querySelector('#ai-risk-count-pill');
  if (!listEl) return;

  let filtered = risks;

  if (_sectorFilter) {
    filtered = filtered.filter(r => r.sector === _sectorFilter);
  }
  if (_severityFilter) {
    filtered = filtered.filter(r => r.severity === _severityFilter);
  }
  if (_searchQuery) {
    filtered = filtered.filter(r =>
      r.title.toLowerCase().includes(_searchQuery) ||
      r.description.toLowerCase().includes(_searchQuery) ||
      r.id.toLowerCase().includes(_searchQuery) ||
      r.sector.toLowerCase().includes(_searchQuery),
    );
  }

  if (countPill) {
    countPill.textContent = `${filtered.length} risk${filtered.length !== 1 ? 's' : ''}`;
  }

  if (filtered.length === 0) {
    listEl.innerHTML = `<div class="empty-state">No risks match the current filters.</div>`;
    return;
  }

  listEl.innerHTML = filtered.map(r => _riskCard(r)).join('');
  if (window.lucide) window.lucide.createIcons({ nodes: [listEl] });
}

// ============================================================
//  HTML helpers
// ============================================================

function _kpiCard(label, value, icon, color) {
  return `
    <div class="kpi-card">
      <div class="kpi-card-icon" style="background:${color}20;">
        <i data-lucide="${icon}" width="18" height="18" style="color:${color}"></i>
      </div>
      <div class="kpi-card-label">${label}</div>
      <div class="kpi-card-value" style="color:${color};">${value}</div>
    </div>`;
}

function _sectorCard(sector, count, colorIdx) {
  const color = SECTOR_COLORS[colorIdx % SECTOR_COLORS.length];
  const icon  = SECTOR_ICONS[sector] || 'tag';
  return `
    <div
      class="ai-sector-card kpi-card"
      data-sector="${sector}"
      style="cursor:pointer;border-left:3px solid ${color};padding:12px 14px;"
      title="Click to filter by ${sector}"
    >
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
        <i data-lucide="${icon}" width="14" height="14" style="color:${color};flex-shrink:0;"></i>
        <span style="font-size:0.75rem;font-weight:600;color:var(--text-secondary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${sector}</span>
      </div>
      <div style="font-size:1.5rem;font-weight:800;color:${color};font-variant-numeric:tabular-nums;">${count}</div>
      <div style="font-size:0.68rem;color:var(--text-muted);">risk${count !== 1 ? 's' : ''}</div>
    </div>`;
}

function _riskCard(r) {
  const score    = r.risk_score;
  const sevColor = SEVERITY_COLORS[r.severity] || '#94A3B8';
  const sectorIdx = ALL_SECTORS.indexOf(r.sector);
  const sectorColor = SECTOR_COLORS[sectorIdx >= 0 ? sectorIdx : 0];

  const preventive = Array.isArray(r.preventive_measures) ? r.preventive_measures : [];
  const mitigations = Array.isArray(r.mitigation_strategies) ? r.mitigation_strategies : [];

  return `
    <div class="an-insight-card" style="margin-bottom:12px;border-left-color:${sevColor};">
      <!-- Header Row -->
      <div class="an-insight-header" style="flex-wrap:wrap;gap:8px;">
        <span style="font-size:0.72rem;font-weight:700;color:var(--text-muted);font-variant-numeric:tabular-nums;min-width:56px;">${_escHtml(r.id)}</span>
        <span class="an-insight-title">${_escHtml(r.title)}</span>
        <span class="badge" style="background:${sectorColor}20;color:${sectorColor};border:1px solid ${sectorColor}40;">${_escHtml(r.sector)}</span>
        ${severityBadge(r.severity)}
      </div>

      <!-- Metrics Row -->
      <div class="stats-row">
        <span class="stat-pill">
          <i data-lucide="percent" width="12" height="12"></i>
          Probability <strong>${r.probability}/5</strong>
        </span>
        <span class="stat-pill">
          <i data-lucide="zap" width="12" height="12"></i>
          Impact <strong>${r.impact}/5</strong>
        </span>
        <span class="stat-pill" style="border-color:${sevColor}60;background:${sevColor}10;">
          <i data-lucide="activity" width="12" height="12" style="color:${sevColor}"></i>
          Score <strong style="color:${sevColor};">${score}</strong>
        </span>
      </div>

      <!-- Description -->
      <p class="an-insight-msg">${_escHtml(r.description)}</p>

      <!-- Why It Occurs -->
      <div style="margin-top:8px;">
        <div class="detail-section-title" style="margin:0 0 4px;">Why It May Occur</div>
        <p class="an-insight-msg">${_escHtml(r.why_it_occurs)}</p>
      </div>

      <!-- Consequences -->
      <div style="margin-top:8px;">
        <div class="detail-section-title" style="margin:0 0 4px;">Possible Consequences</div>
        <p class="an-insight-msg">${_escHtml(r.consequences)}</p>
      </div>

      ${preventive.length ? `
      <!-- Preventive Measures -->
      <div style="margin-top:8px;">
        <div class="detail-section-title" style="margin:0 0 4px;">Preventive Measures</div>
        <ul style="margin:0;padding-left:18px;font-size:0.8rem;color:var(--text-secondary);line-height:1.7;">
          ${preventive.map(p => `<li>${_escHtml(p)}</li>`).join('')}
        </ul>
      </div>` : ''}

      ${mitigations.length ? `
      <!-- Mitigation Strategies -->
      <div style="margin-top:8px;">
        <div class="detail-section-title" style="margin:0 0 4px;">Mitigation Strategies</div>
        <ul style="margin:0;padding-left:18px;font-size:0.8rem;color:var(--text-secondary);line-height:1.7;">
          ${mitigations.map(m => `<li>${_escHtml(m)}</li>`).join('')}
        </ul>
      </div>` : ''}
    </div>`;
}

function _escHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// ============================================================
//  Plotly charts
// ============================================================

function _renderSectorChart(sectorCounts) {
  const el = document.getElementById('ai-chart-sector');
  if (!el || !window.Plotly) return;

  const labels = ALL_SECTORS;
  const values = labels.map(s => sectorCounts[s] || 0);

  Plotly.newPlot(el, [{
    type:        'bar',
    x:           labels,
    y:           values,
    marker:      { color: SECTOR_COLORS },
    text:        values.map(v => v > 0 ? String(v) : ''),
    textposition:'outside',
    hovertemplate: '%{x}: <b>%{y} risks</b><extra></extra>',
  }], {
    margin:   { t: 20, b: 100, l: 30, r: 10 },
    yaxis:    { title: 'Count', tickformat: 'd', rangemode: 'tozero' },
    xaxis:    { tickangle: -35, automargin: true },
    bargap:   0.35,
    plot_bgcolor:  'transparent',
    paper_bgcolor: 'transparent',
    font:     { family: 'Inter, system-ui, sans-serif', size: 11, color: '#475569' },
  }, { responsive: true, displayModeBar: false });
}

function _renderSeverityChart(severityCounts) {
  const el = document.getElementById('ai-chart-severity');
  if (!el || !window.Plotly) return;

  const labels = ['Critical', 'High', 'Medium', 'Low'];
  const values = labels.map(s => severityCounts[s] || 0);
  const colors = labels.map(s => SEVERITY_COLORS[s]);

  Plotly.newPlot(el, [{
    type:      'pie',
    labels,
    values,
    marker:    { colors },
    hole:      0.52,
    textinfo:  'label+percent',
    hovertemplate: '%{label}: <b>%{value} risks</b> (%{percent})<extra></extra>',
    textfont:  { size: 11 },
  }], {
    margin:          { t: 20, b: 20, l: 20, r: 20 },
    showlegend:      true,
    legend:          { orientation: 'v', x: 1.02, y: 0.5, font: { size: 11 } },
    plot_bgcolor:    'transparent',
    paper_bgcolor:   'transparent',
    font:            { family: 'Inter, system-ui, sans-serif', size: 11, color: '#475569' },
  }, { responsive: true, displayModeBar: false });
}
