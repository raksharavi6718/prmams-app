/**
 * static/js/dashboard.js
 * -----------------------
 * PRMAMS Executive Dashboard  — consumes GET /api/analytics/dashboard
 *
 * JSON field mapping (from engine.py get_dashboard_summary):
 *   total_projects, total_risks, critical_risks, high_risk_projects,
 *   mitigation_completion_rate, overdue_mitigations,
 *   overall_risk_exposure, residual_risk_exposure,
 *   severity_distribution   { Low, Medium, High, Critical }
 *   category_distribution   { Financial, Technical, … (8 categories) }
 *   department_analysis     [{ department, risk_count, avg_risk_score, critical_count }]
 *   project_comparisons     [{ project_id, project_name, … max_risk_score, … }]
 *   risk_trends             [{ month, avg_risk_score, risk_count }]
 *   recent_activities       [{ risk_id, title, project_id, severity, status, created_at }]
 *   critical_risk_alerts    [{ risk_id, title, project_id, risk_score, status }]
 *   top_5_risks             [{ risk_id, title, project_id, risk_score, severity, category, status }]
 */

import { countUp, buildSkeleton, toast, animateViewIn, severityBadge, severityColor, apiFetch } from './ui.js';

// ============================================================
//  Constants
// ============================================================

const SEVERITY_COLORS = {
  Low:      '#10B981',
  Medium:   '#F59E0B',
  High:     '#F97316',
  Critical: '#EF4444',
};

const CATEGORY_COLORS = [
  '#6366F1','#3B82F6','#10B981','#F59E0B',
  '#F97316','#EF4444','#8B5CF6','#EC4899',
];

const PLOTLY_CONFIG = {
  responsive: true,
  displaylogo: false,
  modeBarButtonsToRemove: ['select2d','lasso2d','autoScale2d','toggleSpikelines'],
  toImageButtonOptions: { format: 'png', scale: 2 },
};

const PLOTLY_LAYOUT_BASE = {
  paper_bgcolor: 'rgba(0,0,0,0)',
  plot_bgcolor:  'rgba(0,0,0,0)',
  font: { family: 'Inter, system-ui, sans-serif', size: 12, color: '#475569' },
  margin: { t: 24, r: 16, b: 48, l: 48 },
  hoverlabel: { bgcolor: '#fff', bordercolor: '#E2E8F0', font: { size: 12 } },
  showlegend: true,
  legend: { orientation: 'h', x: 0, y: -0.18, font: { size: 11 } },
};


// ============================================================
//  Main render entry point
// ============================================================

/**
 * Render the Executive Dashboard into `container`.
 * Shows skeleton loaders immediately, then fetches live data.
 *
 * @param {HTMLElement} container
 */
export async function renderDashboard(container) {
  // 1 — Paint skeleton frame immediately
  container.innerHTML = _skeletonFrame();
  animateViewIn(container);

  // 2 — Fetch live data
  let data;
  try {
    const res = await apiFetch('/api/analytics/dashboard');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (err) {
    container.innerHTML = _errorState(err.message);
    toast(`Dashboard fetch failed: ${err.message}`, 'error');
    return;
  }

  // 3 — Build full dashboard HTML
  container.innerHTML = _dashboardHTML(data);
  animateViewIn(container);

  // 4 — Animate KPI counters
  _animateKPIs(data);

  // 5 — Render Plotly charts
  _renderSeverityChart(data.severity_distribution);
  _renderCategoryChart(data.category_distribution);
  _renderTrendsChart(data.risk_trends);
  _renderDeptProjectChart(data.department_analysis, data.project_comparisons);

  // 6 — Render icon set for any new lucide refs
  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
}


// ============================================================
//  Skeleton frame
// ============================================================

function _skeletonFrame() {
  const kpiSkeletons = Array.from({ length: 7 }, () =>
    buildSkeleton('kpi', 1)
  ).join('');

  return `
    <div>
      <div class="kpi-grid">${kpiSkeletons}</div>
      <div class="section-grid cols-2" style="margin-bottom:20px;">
        ${buildSkeleton('chart')}
        ${buildSkeleton('chart')}
      </div>
      <div class="section-grid cols-2">
        ${buildSkeleton('chart')}
        ${buildSkeleton('chart')}
      </div>
    </div>`;
}


// ============================================================
//  Error state
// ============================================================

function _errorState(msg) {
  return `
    <div class="placeholder-view">
      <i data-lucide="wifi-off" width="52" height="52"></i>
      <h2>Dashboard Unavailable</h2>
      <p>Could not load dashboard data from the API.</p>
      <p style="font-size:0.75rem;color:#EF4444;margin-top:4px;">${msg}</p>
      <button class="btn btn-primary" onclick="location.reload()">
        <i data-lucide="refresh-cw" width="14" height="14"></i> Retry
      </button>
    </div>`;
}


// ============================================================
//  Full Dashboard HTML template
// ============================================================

function _dashboardHTML(d) {
  const alertsHTML   = _criticalAlertsHTML(d.critical_risk_alerts);
  const topRisksHTML = _topRisksHTML(d.top_5_risks);
  const activityHTML = _activityFeedHTML(d.recent_activities);

  return `
  <!-- Critical Risk Alerts -->
  ${alertsHTML}

  <!-- KPI Cards Row -->
  <div class="kpi-grid" id="kpi-grid">
    ${_kpiCard('total-projects',   'folder-kanban', 'Total Projects',          0, '',  '#6366F1', '#EEF2FF', 'Projects in portfolio')}
    ${_kpiCard('total-risks',      'shield-alert',  'Total Risks',             0, '',  '#3B82F6', '#EFF6FF', 'Across all projects')}
    ${_kpiCard('critical-risks',   'alert-octagon', 'Critical Risks',          0, '',  '#EF4444', '#FEF2F2', 'Requiring immediate action')}
    ${_kpiCard('high-risk-proj',   'trending-up',   'High-Risk Projects',      0, '',  '#F97316', '#FFF7ED', 'With critical or elevated risk')}
    ${_kpiCard('mit-rate',         'check-circle',  'Mitigation Completion',   0, '%', '#10B981', '#F0FDF4', 'Of all mitigations done')}
    ${_kpiCard('overdue-mit',      'clock',         'Overdue Actions',         0, '',  '#F59E0B', '#FFFBEB', 'Mitigation actions overdue')}
    ${_kpiCard('risk-exposure',    'activity',      'Overall Risk Exposure',   0, '',  '#8B5CF6', '#F5F3FF', 'Residual: —')}
  </div>

  <!-- Charts Row 1: Severity + Category -->
  <div class="section-grid cols-2" style="margin-bottom:20px;">
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="pie-chart" width="16" height="16"></i>
          Risk Severity Distribution
        </span>
      </div>
      <div class="card-body">
        <div id="chart-severity" class="chart-wrap"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="bar-chart-2" width="16" height="16"></i>
          Risk Category Distribution
        </span>
      </div>
      <div class="card-body">
        <div id="chart-category" class="chart-wrap"></div>
      </div>
    </div>
  </div>

  <!-- Charts Row 2: Trends + Department/Project -->
  <div class="section-grid cols-2" style="margin-bottom:20px;">
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="trending-up" width="16" height="16"></i>
          Risk Trends Over Time
        </span>
      </div>
      <div class="card-body">
        <div id="chart-trends" class="chart-wrap"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="building-2" width="16" height="16"></i>
          Department &amp; Project Risk Analysis
        </span>
      </div>
      <div class="card-body">
        <div id="chart-dept-project" class="chart-wrap"></div>
      </div>
    </div>
  </div>

  <!-- Bottom Panels: Top Risks + Activity + (spacer) -->
  <div class="bottom-panels">
    <!-- Top 5 Risks -->
    <div class="card" style="grid-column: span 2;">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="list-ordered" width="16" height="16"></i>
          Top 5 Risks Requiring Attention
        </span>
      </div>
      <div class="card-body" style="padding-top:8px;">
        ${topRisksHTML}
      </div>
    </div>

    <!-- Recent Activities -->
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="activity" width="16" height="16"></i>
          Recent Activities
        </span>
      </div>
      <div class="card-body">
        ${activityHTML}
      </div>
    </div>
  </div>`;
}


// ============================================================
//  KPI Card Template
// ============================================================

function _kpiCard(id, icon, label, _initial, suffix, iconColor, iconBg, sub) {
  return `
    <div class="kpi-card">
      <div class="kpi-card-icon" style="background:${iconBg};color:${iconColor};">
        <i data-lucide="${icon}" width="18" height="18"></i>
      </div>
      <div class="kpi-card-label">${label}</div>
      <div class="kpi-card-value" id="kpi-${id}">—</div>
      <div class="kpi-card-sub" id="kpi-${id}-sub">${sub}</div>
    </div>`;
}


// ============================================================
//  Animate KPI Counters
// ============================================================

function _animateKPIs(d) {
  const cfg = [
    ['total-projects',  d.total_projects,              { duration: 800 }],
    ['total-risks',     d.total_risks,                 { duration: 850 }],
    ['critical-risks',  d.critical_risks,              { duration: 750 }],
    ['high-risk-proj',  d.high_risk_projects,          { duration: 800 }],
    ['mit-rate',        d.mitigation_completion_rate,  { duration: 900, decimals: 1, suffix: '%' }],
    ['overdue-mit',     d.overdue_mitigations,         { duration: 750 }],
    ['risk-exposure',   d.overall_risk_exposure,       { duration: 1000, decimals: 1 }],
  ];

  cfg.forEach(([id, val, opts]) => {
    const el = document.getElementById(`kpi-${id}`);
    countUp(el, val ?? 0, opts);
  });

  // Update residual subtitle for exposure card
  const subEl = document.getElementById('kpi-risk-exposure-sub');
  if (subEl && d.residual_risk_exposure != null) {
    subEl.textContent = `Residual: ${d.residual_risk_exposure.toFixed(1)}`;
  }
}


// ============================================================
//  Critical Risk Alerts Banner
// ============================================================

function _criticalAlertsHTML(alerts) {
  if (!alerts || alerts.length === 0) return '';

  const items = alerts.slice(0, 5).map(a => `
    <div class="alert-item">
      <span class="alert-item-id">${a.risk_id}</span>
      <span class="alert-item-title">${_esc(a.title)}</span>
      <span style="font-size:0.75rem;color:#94A3B8;">proj: ${a.project_id}</span>
      <span class="alert-item-score">Score ${a.risk_score}</span>
    </div>`).join('');

  return `
    <div class="alert-banner" role="alert">
      <div class="alert-banner-title">
        <i data-lucide="alert-octagon" width="15" height="15"></i>
        ${alerts.length} Critical Risk${alerts.length > 1 ? 's' : ''} Require Immediate Attention
      </div>
      ${items}
      ${alerts.length > 5 ? `<div style="font-size:0.75rem;color:#94A3B8;padding-top:6px;">+ ${alerts.length - 5} more critical risks</div>` : ''}
    </div>`;
}


// ============================================================
//  Top 5 Risks Table
// ============================================================

function _topRisksHTML(risks) {
  if (!risks || risks.length === 0) {
    return '<p style="color:#94A3B8;font-size:0.85rem;padding:8px 0;">No risk data available.</p>';
  }

  const rows = risks.map((r, i) => `
    <tr>
      <td style="font-weight:700;color:#6366F1;">#${i + 1}</td>
      <td style="font-weight:600;">${_esc(r.risk_id)}</td>
      <td>${_esc(r.title)}</td>
      <td style="color:#475569;">${_esc(r.project_id)}</td>
      <td style="font-weight:700;">${r.risk_score}</td>
      <td>${severityBadge(r.severity)}</td>
      <td style="color:#94A3B8;font-size:0.75rem;">${_esc(r.category)}</td>
    </tr>`).join('');

  return `
    <table class="risks-table">
      <thead>
        <tr>
          <th>#</th>
          <th>Risk ID</th>
          <th>Title</th>
          <th>Project</th>
          <th>Score</th>
          <th>Severity</th>
          <th>Category</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}


// ============================================================
//  Recent Activities Feed
// ============================================================

function _activityFeedHTML(activities) {
  if (!activities || activities.length === 0) {
    return '<p style="color:#94A3B8;font-size:0.85rem;">No recent activity.</p>';
  }

  const items = activities.map(a => {
    const dot  = severityColor(a.severity);
    const date = a.created_at ? new Date(a.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '—';
    return `
      <div class="activity-item">
        <span class="activity-dot" style="background:${dot};"></span>
        <div class="activity-info">
          <div class="activity-title">${_esc(a.title)}</div>
          <div class="activity-meta">${_esc(a.project_id)} · ${_esc(a.status)} · ${date}</div>
        </div>
        ${severityBadge(a.severity)}
      </div>`;
  }).join('');

  return `<div class="activity-feed">${items}</div>`;
}


// ============================================================
//  Chart: Risk Severity Distribution (Donut)
// ============================================================

function _renderSeverityChart(dist) {
  const el = document.getElementById('chart-severity');
  if (!el || !dist) return;

  const labels = Object.keys(dist);
  const values = Object.values(dist);
  const colors = labels.map(l => SEVERITY_COLORS[l] || '#94A3B8');

  Plotly.newPlot(el, [{
    type: 'pie',
    labels,
    values,
    hole: 0.52,
    marker: { colors, line: { color: '#fff', width: 2 } },
    textinfo: 'label+percent',
    textfont: { size: 11, family: 'Inter, sans-serif' },
    hovertemplate: '<b>%{label}</b><br>Count: %{value}<br>%{percent}<extra></extra>',
    sort: false,
  }], {
    ...PLOTLY_LAYOUT_BASE,
    margin: { t: 16, r: 16, b: 16, l: 16 },
    height: 300,
    showlegend: true,
    legend: { orientation: 'h', x: 0.1, y: -0.1, font: { size: 11 } },
  }, PLOTLY_CONFIG);
}


// ============================================================
//  Chart: Risk Category Distribution (Horizontal Bar)
// ============================================================

function _renderCategoryChart(dist) {
  const el = document.getElementById('chart-category');
  if (!el || !dist) return;

  const labels = Object.keys(dist);
  const values = Object.values(dist);

  Plotly.newPlot(el, [{
    type: 'bar',
    orientation: 'h',
    x: values,
    y: labels,
    marker: {
      color: CATEGORY_COLORS.slice(0, labels.length),
      line: { color: 'rgba(0,0,0,0.05)', width: 1 },
    },
    text: values.map(String),
    textposition: 'outside',
    hovertemplate: '<b>%{y}</b><br>Risks: %{x}<extra></extra>',
  }], {
    ...PLOTLY_LAYOUT_BASE,
    height: 300,
    showlegend: false,
    xaxis: { title: { text: 'Risk Count', font: { size: 11 } }, gridcolor: '#F1F5F9', zeroline: false },
    yaxis: { automargin: true, tickfont: { size: 11 } },
    margin: { t: 16, r: 48, b: 48, l: 100 },
  }, PLOTLY_CONFIG);
}


// ============================================================
//  Chart: Risk Trends Over Time (Line)
// ============================================================

function _renderTrendsChart(trends) {
  const el = document.getElementById('chart-trends');
  if (!el) return;

  if (!trends || trends.length === 0) {
    el.innerHTML = '<p style="color:#94A3B8;text-align:center;padding:60px 0;">No trend data available.</p>';
    return;
  }

  const months    = trends.map(t => t.month);
  const avgScores = trends.map(t => t.avg_risk_score);
  const counts    = trends.map(t => t.risk_count);

  Plotly.newPlot(el, [
    {
      type: 'scatter',
      mode: 'lines+markers',
      name: 'Avg Risk Score',
      x: months,
      y: avgScores,
      line: { color: '#6366F1', width: 2.5, shape: 'spline' },
      marker: { size: 6, color: '#6366F1' },
      hovertemplate: '<b>%{x}</b><br>Avg Score: %{y:.2f}<extra></extra>',
      fill: 'tozeroy',
      fillcolor: 'rgba(99,102,241,0.08)',
    },
    {
      type: 'bar',
      name: 'Risk Count',
      x: months,
      y: counts,
      yaxis: 'y2',
      marker: { color: 'rgba(59,130,246,0.25)', line: { color: 'rgba(59,130,246,0.6)', width: 1 } },
      hovertemplate: '<b>%{x}</b><br>Count: %{y}<extra></extra>',
    },
  ], {
    ...PLOTLY_LAYOUT_BASE,
    height: 300,
    xaxis: { tickfont: { size: 10 }, gridcolor: '#F1F5F9' },
    yaxis: { title: { text: 'Avg Score', font: { size: 11 } }, gridcolor: '#F1F5F9', zeroline: false },
    yaxis2: { title: { text: 'Count', font: { size: 11 } }, overlaying: 'y', side: 'right', showgrid: false },
    legend: { orientation: 'h', x: 0, y: -0.22, font: { size: 11 } },
  }, PLOTLY_CONFIG);
}


// ============================================================
//  Chart: Department & Project Analysis (Grouped)
// ============================================================

function _renderDeptProjectChart(deptData, projData) {
  const el = document.getElementById('chart-dept-project');
  if (!el) return;

  if ((!deptData || deptData.length === 0) && (!projData || projData.length === 0)) {
    el.innerHTML = '<p style="color:#94A3B8;text-align:center;padding:60px 0;">No data available.</p>';
    return;
  }

  const traces = [];

  // Department trace — avg risk score per department (bars)
  if (deptData && deptData.length > 0) {
    const sorted = [...deptData].sort((a, b) => b.avg_risk_score - a.avg_risk_score);
    traces.push({
      type: 'bar',
      name: 'Dept Avg Score',
      x: sorted.map(d => d.department),
      y: sorted.map(d => d.avg_risk_score),
      marker: { color: '#6366F1', opacity: 0.85 },
      hovertemplate: '<b>%{x}</b><br>Avg Score: %{y:.2f}<br>Risks: ' +
        sorted.map(d => d.risk_count).join(',') + '<extra></extra>',
    });
  }

  // Top projects by max_risk_score (scatter overlay)
  if (projData && projData.length > 0) {
    const top = [...projData].sort((a, b) => b.max_risk_score - a.max_risk_score).slice(0, 10);
    traces.push({
      type: 'scatter',
      mode: 'markers',
      name: 'Project Max Score',
      x: top.map(p => p.department || p.project_id),
      y: top.map(p => p.max_risk_score),
      marker: { size: 9, color: '#EF4444', symbol: 'diamond', opacity: 0.9 },
      text: top.map(p => p.project_name),
      hovertemplate: '<b>%{text}</b><br>Max Risk Score: %{y}<extra></extra>',
      xaxis: 'x2',
      yaxis: 'y',
    });
  }

  Plotly.newPlot(el, traces, {
    ...PLOTLY_LAYOUT_BASE,
    height: 320,
    barmode: 'group',
    xaxis:  { tickangle: -35, tickfont: { size: 10 }, automargin: true },
    xaxis2: { overlaying: 'x', side: 'bottom', showticklabels: false },
    yaxis:  { title: { text: 'Score', font: { size: 11 } }, gridcolor: '#F1F5F9', zeroline: false },
    margin: { t: 16, r: 16, b: 110, l: 48 },
    legend: { orientation: 'h', y: 1.12, x: 0.5, xanchor: 'center' },
  }, PLOTLY_CONFIG);
}


// ============================================================
//  Utility: HTML escaping
// ============================================================

function _esc(str) {
  if (str == null) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
