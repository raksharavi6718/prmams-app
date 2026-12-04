/**
 * static/js/analytics.js
 * ----------------------
 * PRMAMS — Deep Risk Analytics & Smart Analytical Insights View
 *
 * Consumes:
 *   GET /api/analytics/overview  → get_deep_analytics()
 *   GET /api/analytics/insights  → get_smart_insights()
 *
 * Sections:
 *   1. Smart Analytical Insights  (live insight cards)
 *   2. Descriptive Statistics     (risk scores + budgets)
 *   3. Risk Score & Severity Distribution chart
 *   4. Category Analysis chart
 *   5. Department & Project Comparison chart
 *   6. Trend & New vs. Resolved chart
 *   7. Correlation Matrix Heatmap
 */

import { toast, buildSkeleton, animateViewIn, apiFetch } from './ui.js';

// ============================================================
//  Constants
// ============================================================

const PLOTLY_BASE_LAYOUT = {
  font:    { family: 'Inter, system-ui, sans-serif', size: 12, color: '#475569' },
  paper_bgcolor: 'rgba(0,0,0,0)',
  plot_bgcolor:  'rgba(0,0,0,0)',
  margin: { t: 32, r: 16, b: 48, l: 48 },
  xaxis:  { gridcolor: '#E2E8F0', linecolor: '#E2E8F0', tickcolor: '#94A3B8' },
  yaxis:  { gridcolor: '#E2E8F0', linecolor: '#E2E8F0', tickcolor: '#94A3B8' },
  colorway: ['#4F46E5','#2563EB','#10B981','#F59E0B','#F97316','#EF4444','#8B5CF6','#EC4899'],
};

const PLOTLY_CONFIG = {
  responsive: true,
  displaylogo: false,
  modeBarButtonsToRemove: ['select2d','lasso2d','autoScale2d'],
  toImageButtonOptions: { format: 'png', filename: 'prmams_analytics', scale: 2 },
};

// Insight type → { icon, accent color }
const INSIGHT_META = {
  high_risk_project:       { icon: 'flame',          color: '#EF4444', bg: '#FEF2F2', border: '#FCA5A5' },
  common_category:         { icon: 'tag',             color: '#F59E0B', bg: '#FFFBEB', border: '#FCD34D' },
  elevated_department_risk:{ icon: 'building-2',      color: '#F97316', bg: '#FFF7ED', border: '#FDBA74' },
  increasing_risk_trend:   { icon: 'trending-up',     color: '#EF4444', bg: '#FEF2F2', border: '#FCA5A5' },
  overdue_mitigations:     { icon: 'clock-alert',     color: '#F97316', bg: '#FFF7ED', border: '#FDBA74' },
  ineffective_mitigations: { icon: 'shield-x',        color: '#F59E0B', bg: '#FFFBEB', border: '#FCD34D' },
};

const SEVERITY_COLORS = {
  Low:      '#10B981',
  Medium:   '#F59E0B',
  High:     '#F97316',
  Critical: '#EF4444',
};

// ============================================================
//  HTML helpers
// ============================================================

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmt(val, decimals = 2) {
  if (val === null || val === undefined) return '—';
  return Number(val).toFixed(decimals);
}

function fmtBudget(val) {
  if (val === null || val === undefined) return '—';
  const n = Number(val);
  if (n >= 1_000_000) return '$' + (n / 1_000_000).toFixed(2) + 'M';
  if (n >= 1_000)     return '$' + (n / 1_000).toFixed(1) + 'K';
  return '$' + n.toFixed(0);
}

// ============================================================
//  Main render entry point
// ============================================================

export async function renderAnalytics(container) {
  // Skeleton
  container.innerHTML = `
    <div class="view analytics-view">
      <div class="section-header" style="margin-bottom:8px;">
        <h2 class="section-title">Risk Analytics</h2>
        <p style="font-size:0.82rem;color:var(--text-muted);margin-top:2px;">
          Live insights, descriptive statistics, and multi-dimensional risk analysis
        </p>
      </div>
      <div id="an-insights-wrap">${buildSkeleton('kpi', 3)}</div>
      <div id="an-stats-wrap"   style="margin-top:24px;">${buildSkeleton('chart', 1)}</div>
      <div id="an-charts-wrap"  style="margin-top:24px;">${buildSkeleton('chart', 2)}</div>
    </div>`;
  animateViewIn(container);

  // Parallel fetch
  let overview, insights;
  try {
    [overview, insights] = await Promise.all([
      _fetchJSON('/api/analytics/overview'),
      _fetchJSON('/api/analytics/insights'),
    ]);
  } catch (err) {
    toast(`Analytics failed to load: ${err.message}`, 'error');
    container.querySelector('#an-insights-wrap').innerHTML =
      `<div class="empty-state"><p>Failed to load analytics data.</p></div>`;
    return;
  }

  // Render sections
  _renderInsights(container.querySelector('#an-insights-wrap'), insights);
  _renderStats(container.querySelector('#an-stats-wrap'), overview);
  _renderCharts(container.querySelector('#an-charts-wrap'), overview);

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
}

// ============================================================
//  Fetch helper
// ============================================================

async function _fetchJSON(url) {
  const res = await apiFetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} from ${url}`);
  return res.json();
}

// ============================================================
//  1. Smart Analytical Insights
// ============================================================

function _renderInsights(wrap, data) {
  const items = data?.insights ?? [];

  if (!items.length) {
    wrap.innerHTML = `<div class="card" style="padding:20px;">
      <p style="color:var(--text-muted);font-size:0.85rem;">
        No insights generated yet — add more risks and mitigations to see analysis.
      </p>
    </div>`;
    return;
  }

  const cards = items.map(ins => {
    const meta   = INSIGHT_META[ins.type] || { icon: 'info', color: '#3B82F6', bg: '#EFF6FF', border: '#93C5FD' };
    const metric = _insightMetric(ins);
    return `
    <div class="an-insight-card" style="border-left-color:${meta.border};background:${meta.bg};">
      <div class="an-insight-header">
        <span class="an-insight-icon" style="color:${meta.color};">
          <i data-lucide="${meta.icon}" width="18" height="18"></i>
        </span>
        <span class="an-insight-title">${esc(_insightTitle(ins.type))}</span>
        <span class="an-insight-pill" style="background:${meta.border};color:${meta.color};">${esc(ins.severity)}</span>
      </div>
      ${metric ? `<div class="an-insight-metric" style="color:${meta.color};">${metric}</div>` : ''}
      <p class="an-insight-msg">${esc(ins.message)}</p>
    </div>`;
  }).join('');

  wrap.innerHTML = `
    <div class="an-section-header">
      <i data-lucide="lightbulb" width="16" height="16" style="color:#F59E0B;"></i>
      <span class="section-title" style="font-size:0.95rem;">Smart Analytical Insights</span>
      <span class="an-count-pill">${items.length} observation${items.length !== 1 ? 's' : ''}</span>
    </div>
    <div class="an-insights-grid">${cards}</div>`;
}

function _insightTitle(type) {
  return {
    high_risk_project:        'High-Risk Project',
    common_category:          'Dominant Risk Category',
    elevated_department_risk: 'Elevated Department Risk',
    increasing_risk_trend:    'Increasing Risk Trend',
    overdue_mitigations:      'Overdue Mitigations',
    ineffective_mitigations:  'Ineffective Mitigations',
  }[type] || 'Insight';
}

function _insightMetric(ins) {
  if (ins.type === 'high_risk_project' && ins.value != null)
    return `Cumulative exposure: <strong>${ins.value}</strong>`;
  if (ins.type === 'common_category' && ins.percentage != null)
    return `<strong>${ins.count}</strong> risks &nbsp;·&nbsp; <strong>${ins.percentage}%</strong> of total`;
  if (ins.type === 'elevated_department_risk' && ins.avg_score != null)
    return `Avg score <strong>${ins.avg_score}</strong> vs portfolio <strong>${ins.portfolio_avg}</strong>`;
  if (ins.type === 'increasing_risk_trend' && ins.change_pct != null)
    return `+<strong>${ins.change_pct}%</strong> over period &nbsp;(${ins.from_avg} → ${ins.to_avg})`;
  if (ins.type === 'overdue_mitigations' && ins.count != null)
    return `<strong>${ins.count}</strong> action${ins.count !== 1 ? 's' : ''} require immediate attention`;
  if (ins.type === 'ineffective_mitigations' && ins.count != null)
    return `<strong>${ins.count}</strong> mitigation${ins.count !== 1 ? 's' : ''} with effectiveness &lt;30`;
  return '';
}

// ============================================================
//  2. Descriptive Statistics
// ============================================================

function _renderStats(wrap, overview) {
  const rs = overview?.risk_score_statistics ?? {};
  const bs = overview?.budget_statistics ?? {};

  wrap.innerHTML = `
    <div class="card">
      <div class="card-header">
        <span class="card-title">
          <i data-lucide="sigma" width="15" height="15" style="vertical-align:-2px;margin-right:5px;color:var(--accent);"></i>
          Descriptive Statistics
        </span>
      </div>
      <div class="card-body" style="overflow-x:auto;">
        <table class="data-table" style="min-width:540px;">
          <thead>
            <tr>
              <th>Metric</th>
              <th class="col-stats tabnum">Count</th>
              <th class="col-stats tabnum">Mean</th>
              <th class="col-stats tabnum">Median</th>
              <th class="col-stats tabnum">Std Dev</th>
              <th class="col-stats tabnum">Min</th>
              <th class="col-stats tabnum">Q1</th>
              <th class="col-stats tabnum">Q3</th>
              <th class="col-stats tabnum">Max</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>Risk Score</strong></td>
              <td class="col-stats tabnum">${rs.count ?? '—'}</td>
              <td class="col-stats tabnum">${fmt(rs.mean)}</td>
              <td class="col-stats tabnum">${fmt(rs.median)}</td>
              <td class="col-stats tabnum">${fmt(rs.std)}</td>
              <td class="col-stats tabnum">${fmt(rs.min)}</td>
              <td class="col-stats tabnum">${fmt(rs.q25)}</td>
              <td class="col-stats tabnum">${fmt(rs.q75)}</td>
              <td class="col-stats tabnum">${fmt(rs.max)}</td>
            </tr>
            <tr>
              <td><strong>Project Budget</strong></td>
              <td class="col-stats tabnum">${bs.count ?? '—'}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.mean)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.median)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.std)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.min)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.q25)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.q75)}</td>
              <td class="col-stats tabnum">${fmtBudget(bs.max)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>`;
}

// ============================================================
//  3–7. Charts
// ============================================================

function _renderCharts(wrap, overview) {
  wrap.innerHTML = `
    <div class="an-charts-grid">
      <!-- Row 1: severity dist + category analysis -->
      <div class="card an-chart-card" id="an-sev-dist"></div>
      <div class="card an-chart-card" id="an-cat-analysis"></div>

      <!-- Row 2: dept / project + trend -->
      <div class="card an-chart-card" id="an-dept-proj"></div>
      <div class="card an-chart-card" id="an-trend"></div>

      <!-- Row 3: correlation matrix (full width) -->
      <div class="card an-chart-card an-full-width" id="an-corr"></div>
    </div>`;

  _chartSeverityDist(document.getElementById('an-sev-dist'), overview);
  _chartCategoryAnalysis(document.getElementById('an-cat-analysis'), overview);
  _chartDeptProject(document.getElementById('an-dept-proj'), overview);
  _chartTrend(document.getElementById('an-trend'), overview);
  _chartCorrelation(document.getElementById('an-corr'), overview);
}

// ---- Chart header helper ----
function _chartHeader(title, subtitle) {
  return `
    <div class="card-header" style="padding-bottom:4px;">
      <span class="card-title">${title}</span>
      ${subtitle ? `<span style="font-size:0.76rem;color:var(--text-muted);">${subtitle}</span>` : ''}
    </div>`;
}

// ---- 3. Risk Score & Severity Distribution ----
function _chartSeverityDist(el, overview) {
  if (!el) return;

  // Gather data from dashboard_summary stored in overview via insights
  // We actually use residual_by_category or severity distribution
  // The overview endpoint returns: risk_score_statistics, budget_statistics,
  // new_vs_resolved_risks, correlation_matrix, residual_by_project, residual_by_category
  // We'll compute a simple severity bar from residual_by_category reduction data
  // and show a grouped bar: original vs residual by category

  const cats = overview?.residual_by_category ?? [];
  el.innerHTML = _chartHeader('Risk Score & Category Exposure', 'Original vs Residual by category');
  const plotDiv = document.createElement('div');
  plotDiv.className = 'chart-wrap';
  el.appendChild(plotDiv);

  if (!cats.length) {
    plotDiv.innerHTML = '<div class="empty-state"><p>No category data available.</p></div>';
    return;
  }

  const labels   = cats.map(c => c.category);
  const original = cats.map(c => c.original_exposure ?? 0);
  const residual = cats.map(c => c.residual_exposure ?? 0);

  window.Plotly.newPlot(plotDiv, [
    {
      type: 'bar', name: 'Original Exposure',
      x: labels, y: original,
      marker: { color: '#EF4444', opacity: 0.85 },
    },
    {
      type: 'bar', name: 'Residual Exposure',
      x: labels, y: residual,
      marker: { color: '#10B981', opacity: 0.85 },
    },
  ], {
    ...PLOTLY_BASE_LAYOUT,
    barmode: 'group',
    legend:  { orientation: 'h', y: -0.2 },
    margin:  { t: 10, r: 16, b: 80, l: 56 },
    xaxis:   { ...PLOTLY_BASE_LAYOUT.xaxis, tickangle: -30 },
    yaxis:   { ...PLOTLY_BASE_LAYOUT.yaxis, title: 'Exposure (Σ risk score)' },
  }, PLOTLY_CONFIG);
}

// ---- 4. Category Analysis ----
function _chartCategoryAnalysis(el, overview) {
  if (!el) return;

  const cats = overview?.residual_by_category ?? [];
  el.innerHTML = _chartHeader('Category Reduction Analysis', 'Risk reduction % by category after mitigation');
  const plotDiv = document.createElement('div');
  plotDiv.className = 'chart-wrap';
  el.appendChild(plotDiv);

  if (!cats.length) {
    plotDiv.innerHTML = '<div class="empty-state"><p>No category data available.</p></div>';
    return;
  }

  // Sort by reduction_pct descending
  const sorted = [...cats].sort((a, b) => (b.reduction_pct ?? 0) - (a.reduction_pct ?? 0));
  const labels = sorted.map(c => c.category);
  const pcts   = sorted.map(c => c.reduction_pct ?? 0);
  const colors = pcts.map(p =>
    p >= 40 ? '#10B981' : p >= 20 ? '#F59E0B' : '#EF4444'
  );

  window.Plotly.newPlot(plotDiv, [
    {
      type: 'bar', orientation: 'h',
      x: pcts, y: labels,
      marker: { color: colors },
      text: pcts.map(p => p.toFixed(1) + '%'),
      textposition: 'outside',
    },
  ], {
    ...PLOTLY_BASE_LAYOUT,
    margin:  { t: 10, r: 64, b: 48, l: 100 },
    xaxis:   { ...PLOTLY_BASE_LAYOUT.xaxis, title: 'Reduction %', range: [0, Math.max(...pcts) * 1.2 || 10] },
    yaxis:   { ...PLOTLY_BASE_LAYOUT.yaxis, automargin: true },
    showlegend: false,
  }, PLOTLY_CONFIG);
}

// ---- 5. Department & Project Comparison ----
function _chartDeptProject(el, overview) {
  if (!el) return;

  const projs = overview?.residual_by_project ?? [];
  el.innerHTML = _chartHeader('Project Exposure Comparison', 'Original vs Residual risk exposure per project');
  const plotDiv = document.createElement('div');
  plotDiv.className = 'chart-wrap';
  el.appendChild(plotDiv);

  if (!projs.length) {
    plotDiv.innerHTML = '<div class="empty-state"><p>No project data available.</p></div>';
    return;
  }

  // Sort by original_exposure descending, show top 10
  const sorted = [...projs]
    .sort((a, b) => (b.original_exposure ?? 0) - (a.original_exposure ?? 0))
    .slice(0, 10);

  const labels   = sorted.map(p => esc(p.project_id));
  const original = sorted.map(p => p.original_exposure ?? 0);
  const residual = sorted.map(p => p.residual_exposure ?? 0);

  window.Plotly.newPlot(plotDiv, [
    {
      type: 'bar', name: 'Original',
      x: labels, y: original,
      marker: { color: '#4F46E5', opacity: 0.8 },
    },
    {
      type: 'bar', name: 'Residual',
      x: labels, y: residual,
      marker: { color: '#10B981', opacity: 0.8 },
    },
  ], {
    ...PLOTLY_BASE_LAYOUT,
    barmode: 'group',
    legend:  { orientation: 'h', y: -0.25 },
    margin:  { t: 10, r: 16, b: 90, l: 56 },
    xaxis:   { ...PLOTLY_BASE_LAYOUT.xaxis, tickangle: -40 },
    yaxis:   { ...PLOTLY_BASE_LAYOUT.yaxis, title: 'Exposure (Σ risk score)' },
  }, PLOTLY_CONFIG);
}

// ---- 6. Trend & New vs. Resolved ----
function _chartTrend(el, overview) {
  if (!el) return;

  const trend = overview?.new_vs_resolved_risks ?? [];
  el.innerHTML = _chartHeader('New vs. Resolved Risks Over Time', 'Monthly counts of new and resolved risks');
  const plotDiv = document.createElement('div');
  plotDiv.className = 'chart-wrap';
  el.appendChild(plotDiv);

  if (!trend.length) {
    plotDiv.innerHTML = '<div class="empty-state"><p>No trend data available yet.</p></div>';
    return;
  }

  const months   = trend.map(t => t.month);
  const newRisks = trend.map(t => t.new ?? 0);
  const resolved = trend.map(t => t.resolved ?? 0);

  window.Plotly.newPlot(plotDiv, [
    {
      type: 'scatter', mode: 'lines+markers', name: 'New Risks',
      x: months, y: newRisks,
      line:   { color: '#EF4444', width: 2.5 },
      marker: { size: 6, color: '#EF4444' },
      fill: 'tozeroy', fillcolor: 'rgba(239,68,68,0.08)',
    },
    {
      type: 'scatter', mode: 'lines+markers', name: 'Resolved',
      x: months, y: resolved,
      line:   { color: '#10B981', width: 2.5 },
      marker: { size: 6, color: '#10B981' },
      fill: 'tozeroy', fillcolor: 'rgba(16,185,129,0.08)',
    },
  ], {
    ...PLOTLY_BASE_LAYOUT,
    legend: { orientation: 'h', y: -0.2 },
    margin: { t: 10, r: 16, b: 72, l: 48 },
    xaxis:  { ...PLOTLY_BASE_LAYOUT.xaxis, tickangle: -30 },
    yaxis:  { ...PLOTLY_BASE_LAYOUT.yaxis, title: 'Risk Count', rangemode: 'tozero' },
  }, PLOTLY_CONFIG);
}

// ---- 7. Correlation Matrix Heatmap ----
function _chartCorrelation(el, overview) {
  if (!el) return;

  const matrix = overview?.correlation_matrix ?? {};
  const cols   = Object.keys(matrix);

  el.innerHTML = `
    ${_chartHeader('Correlation Matrix Heatmap', 'Pearson correlations across numeric risk metrics')}
    <div id="an-corr-plot" class="chart-wrap" style="height:320px;"></div>
    <div class="an-corr-note">
      <i data-lucide="info" width="13" height="13" style="flex-shrink:0;color:var(--accent);"></i>
      <span>
        <strong>How to read this:</strong> Each cell shows the Pearson correlation between two metrics.
        <strong>+1</strong> = perfect positive relationship (both rise together).
        <strong>0</strong> = no relationship.
        <strong>−1</strong> = perfect inverse relationship (one rises as the other falls).
        Values between <strong>+0.7 and +1</strong> (or <strong>−0.7 to −1</strong>) indicate strong relationships worth investigating.
      </span>
    </div>`;

  const plotDiv = el.querySelector('#an-corr-plot');

  if (!cols.length) {
    plotDiv.innerHTML = '<div class="empty-state"><p>Not enough numeric data for correlation analysis (need ≥3 risks).</p></div>';
    return;
  }

  const rows = cols;
  const z = rows.map(r => cols.map(c => {
    const v = matrix[c]?.[r];
    return (v === null || v === undefined) ? null : v;
  }));

  const annotations = [];
  rows.forEach((r, ri) => {
    cols.forEach((c, ci) => {
      const val = z[ri][ci];
      annotations.push({
        xref: 'x', yref: 'y',
        x: c, y: r,
        text: val !== null ? val.toFixed(2) : '—',
        showarrow: false,
        font: { size: 12, color: Math.abs(val ?? 0) > 0.5 ? '#fff' : '#0F172A' },
      });
    });
  });

  window.Plotly.newPlot(plotDiv, [
    {
      type: 'heatmap',
      z, x: cols, y: rows,
      zmin: -1, zmax: 1,
      colorscale: [
        [0.0,  '#1E40AF'],
        [0.25, '#60A5FA'],
        [0.5,  '#F9FAFB'],
        [0.75, '#FCA5A5'],
        [1.0,  '#991B1B'],
      ],
      colorbar: {
        title:        'r',
        tickvals:     [-1, -0.5, 0, 0.5, 1],
        ticktext:     ['-1', '-0.5', '0', '+0.5', '+1'],
        thickness:    14,
        outlinewidth: 0,
      },
      showscale:  true,
      hovertemplate: '<b>%{x} vs %{y}</b><br>r = %{z:.4f}<extra></extra>',
    },
  ], {
    ...PLOTLY_BASE_LAYOUT,
    annotations,
    margin: { t: 16, r: 80, b: 48, l: 100 },
    xaxis:  { side: 'bottom', tickcolor: '#94A3B8' },
    yaxis:  { autorange: 'reversed', tickcolor: '#94A3B8' },
    height: 320,
  }, PLOTLY_CONFIG);
}
