/**
 * static/js/predictions.js
 * ------------------------
 * Predictions & What-If Simulator view for PRMAMS.
 *
 * Consumes:
 *   GET  /api/analytics/predictions  — ML model comparison, feature importances,
 *                                      trend analysis, top high-risk items.
 *   GET  /api/risks                  — Risk list for the What-If selector.
 *   POST /api/analytics/what-if      — Runs a read-only simulation.
 *
 * Follows the same Linear/Stripe/Notion aesthetic as the rest of the app.
 */

import { toast, buildSkeleton, animateViewIn, severityBadge, severityColor, apiFetch } from './ui.js';

// ============================================================
//  HTML escaping helper (prevent XSS)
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

// ============================================================
//  Debounce helper
// ============================================================

function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

// ============================================================
//  What-If simulator state
// ============================================================

const _sim = {
  mode: 'custom',       // 'risk' | 'custom'
  riskId: null,
  baseProbability: 3,
  baseImpact: 3,
  simProbability: 3,
  simImpact: 3,
  simEffectiveness: 50,
  debounced: null,
};

// ============================================================
//  Main render entry point
// ============================================================

export async function renderPredictions(container) {
  container.innerHTML = `
    <div class="predictions-view view">
      <div class="an-section-header" style="margin-bottom:20px;">
        <span class="an-count-pill" id="pred-status-pill">Loading…</span>
        <h2 class="section-title">Predictions &amp; What-If Simulator</h2>
      </div>

      <!-- ML Predictions Section -->
      <div id="pred-ml-section">
        ${buildSkeleton('chart', 1)}
        ${buildSkeleton('kpi', 2)}
      </div>

      <!-- What-If Simulator Section -->
      <div id="pred-whatif-section" style="margin-top:32px;">
        ${buildSkeleton('kpi', 1)}
      </div>
    </div>`;

  animateViewIn(container);

  // Fetch predictions and risks in parallel
  try {
    const [predData, risksData] = await Promise.all([
      apiFetch('/api/analytics/predictions').then(r => r.json()),
      apiFetch('/api/risks').then(r => r.ok ? r.json() : { risks: [] }),
    ]);

    _renderMLSection(predData);
    _renderWhatIfSection(risksData.risks || []);

    const pill = document.getElementById('pred-status-pill');
    if (pill) {
      pill.textContent = predData.ml_available ? 'ML Active' : 'ML Unavailable';
      pill.style.background = predData.ml_available ? '#D1FAE5' : '#FEF3C7';
      pill.style.color = predData.ml_available ? '#065F46' : '#92400E';
    }
  } catch (err) {
    document.getElementById('pred-ml-section').innerHTML =
      `<div class="pred-callout pred-callout-error"><strong>Failed to load predictions:</strong> ${esc(err.message)}</div>`;
    toast(`Predictions load failed: ${err.message}`, 'error');
  }
}

// ============================================================
//  ML Predictions section
// ============================================================

function _renderMLSection(data) {
  const el = document.getElementById('pred-ml-section');
  if (!el) return;

  if (!data.ml_available) {
    // --- Adequacy Guard UI ---
    const summary = data.data_summary;
    const trendHtml = data.trend_analysis ? _trendCardHtml(data.trend_analysis) : '';
    el.innerHTML = `
      <div class="pred-callout pred-callout-info">
        <div class="pred-callout-icon">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
          </svg>
        </div>
        <div class="pred-callout-body">
          <div class="pred-callout-title">Machine Learning Unavailable</div>
          <p>${esc(data.explanation)}</p>
          ${summary ? `<p class="pred-callout-hint">Current dataset: <strong>${summary.total_risks ?? '—'}</strong> risks${summary.min_required ? ` (minimum required: ${summary.min_required})` : ''}.</p>` : ''}
        </div>
      </div>
      ${trendHtml}`;
    return;
  }

  // Full ML results
  const mc = data.model_comparison;
  const feats = data.feature_importances || [];
  const topRisks = data.top_predicted_high_risk || [];
  const trend = data.trend_analysis;
  const limits = data.limitations || [];
  const ifs = data.input_features_summary || {};

  el.innerHTML = `
    <!-- Model Comparison Cards -->
    <div class="pred-section-label">Model Comparison</div>
    <div class="pred-model-grid" id="pred-model-grid">
      ${_modelCardHtml('Decision Tree', mc.decision_tree, mc.best_model === 'Decision Tree')}
      ${_modelCardHtml('Random Forest', mc.random_forest, mc.best_model === 'Random Forest')}
    </div>

    <!-- Feature Importance Chart -->
    <div class="pred-section-label" style="margin-top:24px;">Feature Importance (${esc(mc.best_model)})</div>
    <div class="card" style="margin-bottom:0;">
      <div class="card-body" style="padding-top:8px;">
        <div id="pred-fi-chart" class="pred-chart-wrap"></div>
      </div>
    </div>

    <!-- Trend Analysis -->
    <div class="pred-section-label" style="margin-top:24px;">Portfolio Risk Trend</div>
    ${_trendCardHtml(trend)}

    <!-- Top Predicted High-Risk Items -->
    <div class="pred-section-label" style="margin-top:24px;">
      Top Predicted High-Risk Items
      <span class="pred-label-hint">— ranked by escalation probability (${esc(mc.best_model)})</span>
    </div>
    <div class="card table-card" style="margin-bottom:0;">
      <div class="card-body" style="padding:0;">
        ${_topRisksTableHtml(topRisks)}
      </div>
    </div>

    <!-- Interpretability Panel -->
    <div class="pred-section-label" style="margin-top:24px;">Model Interpretability &amp; Limitations</div>
    <div class="pred-interp-panel">
      <div class="pred-interp-block">
        <div class="pred-interp-title">Why ${esc(mc.best_model)} was chosen</div>
        <p>${esc(data.model_selection_rationale)}</p>
      </div>
      <div class="pred-interp-block">
        <div class="pred-interp-title">Input Features Used</div>
        <div class="pred-tags-row">
          ${(ifs.features_used || []).map(f => `<span class="pred-tag">${esc(f)}</span>`).join('')}
        </div>
        <p class="pred-interp-note" style="margin-top:8px;">${esc(ifs.features_excluded_reason)}</p>
      </div>
      <div class="pred-interp-block">
        <div class="pred-interp-title">Training Data Summary</div>
        <div class="pred-data-pills">
          <span class="pred-data-pill">Total: <strong>${ifs.total_risks ?? '—'}</strong></span>
          <span class="pred-data-pill">Train: <strong>${ifs.train_size ?? '—'}</strong></span>
          <span class="pred-data-pill">Test: <strong>${ifs.test_size ?? '—'}</strong></span>
        </div>
      </div>
      <div class="pred-interp-block">
        <div class="pred-interp-title">Known Limitations</div>
        <ul class="pred-limits-list">
          ${limits.map(l => `<li>${esc(l)}</li>`).join('')}
        </ul>
      </div>
    </div>`;

  // Render Plotly charts after DOM is ready
  requestAnimationFrame(() => {
    _renderFeatureImportanceChart(feats);
    _renderTrendChart(trend);
  });
}

// ============================================================
//  Model comparison card HTML
// ============================================================

function _modelCardHtml(name, m, isWinner) {
  if (!m) return '';
  const accPct = m.accuracy != null ? (m.accuracy * 100).toFixed(1) : '—';
  const f1Pct  = m.weighted_f1 != null ? (m.weighted_f1 * 100).toFixed(1) : '—';
  return `
    <div class="pred-model-card${isWinner ? ' pred-model-winner' : ''}">
      ${isWinner ? '<div class="pred-winner-badge">✓ Selected</div>' : ''}
      <div class="pred-model-name">${esc(name)}</div>
      <div class="pred-model-metrics">
        <div class="pred-metric">
          <span class="pred-metric-val tabnum">${accPct}%</span>
          <span class="pred-metric-lbl">Accuracy</span>
        </div>
        <div class="pred-metric">
          <span class="pred-metric-val tabnum">${f1Pct}%</span>
          <span class="pred-metric-lbl">Weighted F1</span>
        </div>
        <div class="pred-metric">
          <span class="pred-metric-val tabnum">${m.train_size ?? '—'}</span>
          <span class="pred-metric-lbl">Train</span>
        </div>
        <div class="pred-metric">
          <span class="pred-metric-val tabnum">${m.test_size ?? '—'}</span>
          <span class="pred-metric-lbl">Test</span>
        </div>
      </div>
    </div>`;
}

// ============================================================
//  Trend card HTML
// ============================================================

function _trendCardHtml(trend) {
  if (!trend) return '';
  const dirMap = {
    increasing:        { label: '↑ Increasing', cls: 'pred-trend-up' },
    decreasing:        { label: '↓ Decreasing', cls: 'pred-trend-down' },
    stable:            { label: '→ Stable',      cls: 'pred-trend-stable' },
    insufficient_data: { label: '— Insufficient Data', cls: 'pred-trend-neutral' },
  };
  const d = dirMap[trend.direction] || dirMap.insufficient_data;
  const slopeStr = trend.slope != null ? `Slope: ${trend.slope > 0 ? '+' : ''}${trend.slope}` : '';
  return `
    <div class="card" style="margin-bottom:0;">
      <div class="card-body">
        <div class="pred-trend-header">
          <span class="pred-trend-badge ${d.cls}">${d.label}</span>
          ${slopeStr ? `<span class="pred-trend-slope">${esc(slopeStr)}</span>` : ''}
          <span class="pred-trend-dp">${trend.data_points ?? 0} data points</span>
        </div>
        <div id="pred-trend-chart" class="pred-chart-wrap" style="height:220px;"></div>
      </div>
    </div>`;
}

// ============================================================
//  Top predicted high-risk table HTML
// ============================================================

function _topRisksTableHtml(risks) {
  if (!risks || risks.length === 0) {
    return '<div class="empty-state" style="padding:24px;">No high-risk predictions available.</div>';
  }
  const rows = risks.map((r, i) => {
    const pct = r.escalation_probability != null
      ? (r.escalation_probability * 100).toFixed(1)
      : '—';
    const barWidth = r.escalation_probability != null
      ? Math.round(r.escalation_probability * 100)
      : 0;
    const barColor = barWidth >= 70 ? '#EF4444' : barWidth >= 40 ? '#F97316' : '#F59E0B';
    return `
      <tr>
        <td class="tabnum" style="color:var(--text-muted);font-size:0.78rem;">${i + 1}</td>
        <td class="tabnum" style="font-weight:600;font-size:0.82rem;">${esc(r.risk_id)}</td>
        <td>${severityBadge(r.current_severity)}</td>
        <td>
          <div class="pred-prob-cell">
            <span class="pred-prob-num tabnum">${pct}%</span>
            <div class="pred-prob-bar-bg"><div class="pred-prob-bar-fill" style="width:${barWidth}%;background:${barColor};"></div></div>
          </div>
        </td>
        <td style="font-size:0.82rem;">${esc(r.category)}</td>
        <td style="font-size:0.82rem;">${esc(r.department)}</td>
      </tr>`;
  }).join('');

  return `
    <table class="data-table" style="width:100%;">
      <thead>
        <tr>
          <th style="width:36px;">#</th>
          <th>Risk ID</th>
          <th>Current Severity</th>
          <th>Escalation Probability</th>
          <th>Category</th>
          <th>Department</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

// ============================================================
//  Feature Importance Plotly chart
// ============================================================

function _renderFeatureImportanceChart(feats) {
  const el = document.getElementById('pred-fi-chart');
  if (!el || !window.Plotly || !feats.length) return;

  const names = feats.map(f => f.feature).reverse();
  const vals  = feats.map(f => f.importance).reverse();

  window.Plotly.newPlot(el, [{
    type: 'bar',
    orientation: 'h',
    x: vals,
    y: names,
    marker: {
      color: vals.map((_, i) => {
        const alpha = 0.4 + (0.6 * i / Math.max(vals.length - 1, 1));
        return `rgba(59,130,212,${alpha.toFixed(2)})`;
      }),
    },
    hovertemplate: '<b>%{y}</b><br>Importance: %{x:.4f}<extra></extra>',
  }], {
    margin: { l: 180, r: 20, t: 10, b: 30 },
    height: Math.max(220, feats.length * 32),
    paper_bgcolor: 'transparent',
    plot_bgcolor:  'transparent',
    xaxis: {
      showgrid: true,
      gridcolor: '#E5E7EB',
      tickfont: { size: 11, color: '#57606A', family: 'inherit' },
    },
    yaxis: {
      tickfont: { size: 11, color: '#1F2328', family: 'inherit' },
      automargin: true,
    },
    font: { family: '-apple-system,"Segoe UI",system-ui,sans-serif', size: 12 },
  }, { responsive: true, displayModeBar: false });
}

// ============================================================
//  Trend Plotly chart
// ============================================================

function _renderTrendChart(trend) {
  const el = document.getElementById('pred-trend-chart');
  if (!el || !window.Plotly) return;
  if (!trend || !trend.monthly_averages || trend.monthly_averages.length < 2) {
    el.style.display = 'none';
    return;
  }

  const months = trend.monthly_averages.map(m => m.month);
  const scores = trend.monthly_averages.map(m => m.avg_score);

  const lineColor = {
    increasing: '#EF4444',
    decreasing: '#10B981',
    stable:     '#3B82D4',
    insufficient_data: '#94A3B8',
  }[trend.direction] || '#3B82D4';

  window.Plotly.newPlot(el, [{
    type: 'scatter',
    mode: 'lines+markers',
    x: months,
    y: scores,
    line: { color: lineColor, width: 2 },
    marker: { color: lineColor, size: 6 },
    fill: 'tozeroy',
    fillcolor: lineColor.replace(')', ',0.07)').replace('rgb', 'rgba').replace('#', ''),
    hovertemplate: '%{x}<br>Avg Score: <b>%{y:.2f}</b><extra></extra>',
  }], {
    margin: { l: 50, r: 20, t: 10, b: 36 },
    height: 200,
    paper_bgcolor: 'transparent',
    plot_bgcolor:  'transparent',
    xaxis: {
      showgrid: false,
      tickfont: { size: 11, color: '#57606A', family: 'inherit' },
    },
    yaxis: {
      showgrid: true,
      gridcolor: '#E5E7EB',
      tickfont: { size: 11, color: '#57606A', family: 'inherit' },
      title: { text: 'Avg Score', font: { size: 10, color: '#57606A' } },
    },
    font: { family: '-apple-system,"Segoe UI",system-ui,sans-serif', size: 12 },
  }, { responsive: true, displayModeBar: false });
}

// ============================================================
//  What-If Simulator section
// ============================================================

function _renderWhatIfSection(risks) {
  const el = document.getElementById('pred-whatif-section');
  if (!el) return;

  const riskOptions = risks.map(r =>
    `<option value="${esc(r.risk_id)}">[${esc(r.risk_id)}] ${esc(r.title)} — P${r.probability}×I${r.impact} (${esc(r.severity)})</option>`
  ).join('');

  el.innerHTML = `
    <div class="pred-section-label" style="margin-top:0;">
      Interactive What-If Simulator
      <span class="pred-label-hint">— read-only, saved data is never changed</span>
    </div>

    <div class="pred-simulator-card">
      <div class="pred-sim-disclaimer">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0;color:#3B82D4;">
          <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
        </svg>
        <span><strong>Simulation Only</strong> — Saved Data Unchanged. Use this tool to explore risk scenarios without modifying the database.</span>
      </div>

      <!-- Mode & Input Controls -->
      <div class="pred-sim-controls">
        <div class="pred-sim-col">
          <div class="pred-sim-block">
            <label class="pred-sim-label">Simulation Mode</label>
            <select class="filter-select" id="sim-mode-select" style="width:100%;">
              <option value="custom">Custom Baseline (manual P×I)</option>
              <option value="risk">Existing Risk</option>
            </select>
          </div>

          <div class="pred-sim-block" id="sim-risk-block" style="display:none;">
            <label class="pred-sim-label">Select Risk</label>
            <select class="filter-select" id="sim-risk-select" style="width:100%;">
              <option value="">— choose a risk —</option>
              ${riskOptions}
            </select>
          </div>

          <div id="sim-baseline-block">
            <div class="pred-sim-block">
              <label class="pred-sim-label">Baseline Probability (1–5) <span class="pred-sim-val" id="lbl-base-prob">3</span></label>
              <input type="range" min="1" max="5" step="1" value="3" id="sim-base-prob" class="pred-slider" />
            </div>
            <div class="pred-sim-block">
              <label class="pred-sim-label">Baseline Impact (1–5) <span class="pred-sim-val" id="lbl-base-imp">3</span></label>
              <input type="range" min="1" max="5" step="1" value="3" id="sim-base-imp" class="pred-slider" />
            </div>
          </div>
        </div>

        <div class="pred-sim-col">
          <div class="pred-sim-block">
            <label class="pred-sim-label">Simulated Probability (1–5) <span class="pred-sim-val" id="lbl-sim-prob">3</span></label>
            <input type="range" min="1" max="5" step="1" value="3" id="sim-prob" class="pred-slider" />
          </div>
          <div class="pred-sim-block">
            <label class="pred-sim-label">Simulated Impact (1–5) <span class="pred-sim-val" id="lbl-sim-imp">3</span></label>
            <input type="range" min="1" max="5" step="1" value="3" id="sim-imp" class="pred-slider" />
          </div>
          <div class="pred-sim-block">
            <label class="pred-sim-label">Mitigation Effectiveness (0–100%) <span class="pred-sim-val" id="lbl-sim-eff">50%</span></label>
            <input type="range" min="0" max="100" step="1" value="50" id="sim-eff" class="pred-slider" />
          </div>
          <div style="margin-top:12px;">
            <button class="btn btn-primary" id="sim-run-btn" style="width:100%;">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="margin-right:6px;">
                <polygon points="5 3 19 12 5 21 5 3"/>
              </svg>
              Run Simulation
            </button>
          </div>
        </div>
      </div>

      <!-- Results area -->
      <div id="sim-results" style="display:none;">
        <div class="pred-sim-results-sep"></div>
        <div class="pred-sim-results-label">Simulation Results</div>
        <div class="pred-sim-compare-grid" id="sim-compare-grid"></div>
        <div id="sim-chart-wrap" class="pred-chart-wrap" style="height:260px;margin-top:16px;"></div>
      </div>

      <div id="sim-loading" style="display:none; padding:16px 0; text-align:center; color:var(--text-muted); font-size:0.85rem;">
        Running simulation…
      </div>
    </div>`;

  _bindSimulatorEvents(risks);
}

// ============================================================
//  Simulator event binding
// ============================================================

function _bindSimulatorEvents(risks) {
  const modeSelect    = document.getElementById('sim-mode-select');
  const riskSelect    = document.getElementById('sim-risk-select');
  const riskBlock     = document.getElementById('sim-risk-block');
  const baseBlock     = document.getElementById('sim-baseline-block');
  const baseProb      = document.getElementById('sim-base-prob');
  const baseImp       = document.getElementById('sim-base-imp');
  const simProb       = document.getElementById('sim-prob');
  const simImp        = document.getElementById('sim-imp');
  const simEff        = document.getElementById('sim-eff');
  const runBtn        = document.getElementById('sim-run-btn');

  if (!modeSelect || !runBtn) return;

  // Build a risk lookup map for baseline values
  const riskMap = {};
  risks.forEach(r => { riskMap[r.risk_id] = r; });

  // Debounced auto-run
  _sim.debounced = debounce(() => _runSimulation(), 500);

  // Mode switch
  modeSelect.addEventListener('change', () => {
    _sim.mode = modeSelect.value;
    if (_sim.mode === 'risk') {
      riskBlock.style.display = '';
      baseBlock.style.display = 'none';
    } else {
      riskBlock.style.display = 'none';
      baseBlock.style.display = '';
      _sim.riskId = null;
    }
    _clearResults();
  });

  // Risk selector
  riskSelect.addEventListener('change', () => {
    _sim.riskId = riskSelect.value || null;
    if (_sim.riskId && riskMap[_sim.riskId]) {
      const r = riskMap[_sim.riskId];
      simProb.value = r.probability;
      simImp.value  = r.impact;
      document.getElementById('lbl-sim-prob').textContent = r.probability;
      document.getElementById('lbl-sim-imp').textContent  = r.impact;
      _sim.simProbability = r.probability;
      _sim.simImpact      = r.impact;
    }
    _clearResults();
  });

  // Slider live labels + debounced trigger
  const _wireSlider = (slider, labelId, stateProp, suffix = '', onChange) => {
    if (!slider) return;
    slider.addEventListener('input', () => {
      const v = Number(slider.value);
      const lbl = document.getElementById(labelId);
      if (lbl) lbl.textContent = suffix ? `${v}${suffix}` : v;
      _sim[stateProp] = v;
      if (onChange) onChange(v);
      _sim.debounced();
    });
  };

  _wireSlider(baseProb, 'lbl-base-prob', 'baseProbability');
  _wireSlider(baseImp,  'lbl-base-imp',  'baseImpact');
  _wireSlider(simProb,  'lbl-sim-prob',  'simProbability');
  _wireSlider(simImp,   'lbl-sim-imp',   'simImpact');
  _wireSlider(simEff,   'lbl-sim-eff',   'simEffectiveness', '%');

  // Manual run button
  runBtn.addEventListener('click', () => _runSimulation());
}

// ============================================================
//  Run simulation
// ============================================================

async function _runSimulation() {
  const resultsEl = document.getElementById('sim-results');
  const loadingEl = document.getElementById('sim-loading');
  const runBtn    = document.getElementById('sim-run-btn');

  if (!resultsEl) return;

  // Validate risk mode selection
  if (_sim.mode === 'risk' && !_sim.riskId) {
    toast('Please select a risk first.', 'warning');
    return;
  }

  // Show loading
  if (loadingEl) loadingEl.style.display = '';
  if (resultsEl) resultsEl.style.display = 'none';
  if (runBtn)    runBtn.disabled = true;

  try {
    const body = {
      simulated_probability:   _sim.simProbability,
      simulated_impact:        _sim.simImpact,
      simulated_effectiveness: _sim.simEffectiveness,
    };

    if (_sim.mode === 'risk') {
      body.risk_id = _sim.riskId;
    } else {
      body.baseline_probability = _sim.baseProbability;
      body.baseline_impact      = _sim.baseImpact;
    }

    const res = await apiFetch('/api/analytics/what-if', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    _renderSimResults(data);
    if (resultsEl) resultsEl.style.display = '';
  } catch (err) {
    toast(`Simulation failed: ${err.message}`, 'error');
  } finally {
    if (loadingEl) loadingEl.style.display = 'none';
    if (runBtn)    runBtn.disabled = false;
  }
}

// ============================================================
//  Render simulation results
// ============================================================

function _renderSimResults(data) {
  const grid    = document.getElementById('sim-compare-grid');
  const chartEl = document.getElementById('sim-chart-wrap');
  if (!grid) return;

  const orig = data.original;
  const sim  = data.simulated;
  const port = data.portfolio;

  const scoreDelta   = sim.risk_score - orig.risk_score;
  const residDelta   = (sim.residual_risk_score ?? 0) - (orig.residual_risk_score ?? 0);
  const deltaClass   = scoreDelta > 0 ? 'pred-delta-up' : scoreDelta < 0 ? 'pred-delta-down' : 'pred-delta-neutral';
  const deltaLabel   = scoreDelta > 0 ? `+${scoreDelta.toFixed(1)}` : scoreDelta.toFixed(1);
  const portDelta    = port.exposure_delta;
  const portDeltaCls = portDelta > 0 ? 'pred-delta-up' : portDelta < 0 ? 'pred-delta-down' : 'pred-delta-neutral';
  const portLabel    = portDelta > 0 ? `+${portDelta.toFixed(2)}` : portDelta.toFixed(2);

  grid.innerHTML = `
    <div class="pred-compare-card pred-compare-orig">
      <div class="pred-compare-label">Original</div>
      <div class="pred-compare-score tabnum">${orig.risk_score}</div>
      <div class="pred-compare-sev">${severityBadge(orig.severity)}</div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Probability</span>
        <span class="pred-compare-val tabnum">${orig.probability}</span>
      </div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Impact</span>
        <span class="pred-compare-val tabnum">${orig.impact}</span>
      </div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Residual Risk</span>
        <span class="pred-compare-val tabnum">${(orig.residual_risk_score ?? 0).toFixed(2)}</span>
      </div>
    </div>

    <div class="pred-compare-arrow">
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>
      </svg>
      <span class="pred-compare-delta-badge ${deltaClass}">${deltaLabel}</span>
    </div>

    <div class="pred-compare-card pred-compare-sim">
      <div class="pred-compare-label">Simulated</div>
      <div class="pred-compare-score tabnum">${sim.risk_score}</div>
      <div class="pred-compare-sev">${severityBadge(sim.severity)}</div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Probability</span>
        <span class="pred-compare-val tabnum">${sim.probability}</span>
      </div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Impact</span>
        <span class="pred-compare-val tabnum">${sim.impact}</span>
      </div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Residual Risk</span>
        <span class="pred-compare-val tabnum">${(sim.residual_risk_score ?? 0).toFixed(2)}</span>
      </div>
      <div class="pred-compare-row">
        <span class="pred-compare-key">Effectiveness</span>
        <span class="pred-compare-val tabnum">${sim.effectiveness ?? 0}%</span>
      </div>
    </div>

    <div class="pred-compare-port">
      <div class="pred-compare-port-label">Portfolio Exposure</div>
      <div class="pred-compare-port-row">
        <span>Original Total</span>
        <span class="tabnum">${(port.original_total_exposure ?? 0).toFixed(1)}</span>
      </div>
      <div class="pred-compare-port-row">
        <span>Simulated Total</span>
        <span class="tabnum">${(port.simulated_total_exposure ?? 0).toFixed(1)}</span>
      </div>
      <div class="pred-compare-port-row">
        <span>Delta</span>
        <span class="tabnum ${portDeltaCls}">${portLabel}</span>
      </div>
    </div>`;

  // Plotly comparison bar chart
  if (chartEl && window.Plotly) {
    window.Plotly.newPlot(chartEl, [
      {
        name: 'Original',
        type: 'bar',
        x: ['Risk Score', 'Residual Risk'],
        y: [orig.risk_score, orig.residual_risk_score ?? 0],
        marker: { color: ['#3B82D4', '#93C5FD'] },
        hovertemplate: '<b>%{x}</b> (Original): %{y}<extra></extra>',
      },
      {
        name: 'Simulated',
        type: 'bar',
        x: ['Risk Score', 'Residual Risk'],
        y: [sim.risk_score, sim.residual_risk_score ?? 0],
        marker: {
          color: [
            scoreDelta > 0 ? '#EF4444' : scoreDelta < 0 ? '#10B981' : '#3B82D4',
            scoreDelta > 0 ? '#FCA5A5' : scoreDelta < 0 ? '#6EE7B7' : '#93C5FD',
          ],
        },
        hovertemplate: '<b>%{x}</b> (Simulated): %{y}<extra></extra>',
      },
    ], {
      barmode: 'group',
      margin: { l: 50, r: 20, t: 20, b: 36 },
      height: 240,
      paper_bgcolor: 'transparent',
      plot_bgcolor:  'transparent',
      legend: { orientation: 'h', y: -0.2, font: { size: 11 } },
      xaxis: { tickfont: { size: 12, color: '#57606A', family: 'inherit' } },
      yaxis: {
        showgrid: true,
        gridcolor: '#E5E7EB',
        tickfont: { size: 11, color: '#57606A', family: 'inherit' },
      },
      font: { family: '-apple-system,"Segoe UI",system-ui,sans-serif', size: 12 },
    }, { responsive: true, displayModeBar: false });
  }
}

// ============================================================
//  Clear results (on control change)
// ============================================================

function _clearResults() {
  const el = document.getElementById('sim-results');
  if (el) el.style.display = 'none';
}
