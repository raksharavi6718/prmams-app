/**
 * static/js/heatmap.js
 * --------------------
 * Interactive 5×5 Risk Heatmap view.
 *
 * Consumes GET /api/analytics/heatmap → { heatmap: [{probability, impact, risk_score, severity, count, risks}] }
 * Consumes GET /api/risks/{risk_id}   → risk detail object
 */

import { toast, openModal, buildSkeleton, animateViewIn, severityBadge, severityColor, apiFetch } from './ui.js';

// ─── Severity color helpers ────────────────────────────────────────────────

const SEV_BG = {
  Low:      '#D1FAE5',
  Medium:   '#FEF3C7',
  High:     '#FFEDD5',
  Critical: '#FEE2E2',
};

const SEV_BORDER = {
  Low:      '#6EE7B7',
  Medium:   '#FCD34D',
  High:     '#FDBA74',
  Critical: '#FCA5A5',
};

function _escape(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ─── Main render entry point ───────────────────────────────────────────────

export async function renderHeatmap(container) {
  container.innerHTML = `
    <div class="view" id="heatmap-view">
      <!-- Summary bar skeleton -->
      <div class="hm-summary-bar" id="hm-summary-bar">
        ${buildSkeleton('kpi', 4)}
      </div>
      <!-- Matrix + drill-down wrapper -->
      <div class="hm-layout" id="hm-layout">
        <div class="card hm-matrix-card" id="hm-matrix-card">
          <div class="card-header">
            <span class="card-title">5×5 Probability–Impact Heatmap</span>
            <span style="font-size:0.75rem;color:var(--text-muted)">Click a cell to inspect risks</span>
          </div>
          <div class="card-body">
            <div class="skeleton skeleton-chart"></div>
          </div>
        </div>
        <div class="card hm-drill-card" id="hm-drill-card" style="display:none">
          <div class="card-header">
            <span class="card-title" id="hm-drill-title">Selected Cell</span>
          </div>
          <div class="card-body" id="hm-drill-body" style="padding:0"></div>
        </div>
      </div>
    </div>`;

  animateViewIn(container);

  let heatmapData;
  try {
    const res = await apiFetch('/api/analytics/heatmap');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    heatmapData = await res.json();
  } catch (err) {
    container.querySelector('#hm-layout').innerHTML = `
      <div class="empty-state"><p>Failed to load heatmap: ${_escape(err.message)}</p></div>`;
    return;
  }

  const cells = heatmapData.heatmap ?? [];

  // Build a lookup map keyed by "P-I"
  const cellMap = {};
  let critCount = 0, highCount = 0, medCount = 0, lowCount = 0;
  for (const c of cells) {
    cellMap[`${c.probability}-${c.impact}`] = c;
    if (c.severity === 'Critical') critCount += c.count;
    else if (c.severity === 'High')     highCount += c.count;
    else if (c.severity === 'Medium')   medCount  += c.count;
    else                                lowCount  += c.count;
  }

  _renderSummaryBar(container, critCount, highCount, medCount, lowCount);
  _renderMatrix(container, cellMap);
}

// ─── Summary bar ──────────────────────────────────────────────────────────

function _renderSummaryBar(container, crit, high, med, low) {
  const bar = container.querySelector('#hm-summary-bar');
  const tiers = [
    { label: 'Critical', count: crit, bg: '#FEE2E2', fg: '#991B1B', border: '#FCA5A5' },
    { label: 'High',     count: high, bg: '#FFEDD5', fg: '#9A3412', border: '#FDBA74' },
    { label: 'Medium',   count: med,  bg: '#FEF3C7', fg: '#92400E', border: '#FCD34D' },
    { label: 'Low',      count: low,  bg: '#D1FAE5', fg: '#065F46', border: '#6EE7B7' },
  ];

  bar.innerHTML = tiers.map(t => `
    <div class="hm-tier-pill" style="background:${t.bg};border-color:${t.border};color:${t.fg}">
      <span class="hm-tier-count">${t.count}</span>
      <span class="hm-tier-label">${t.label}</span>
    </div>`).join('');
}

// ─── 5×5 Matrix ───────────────────────────────────────────────────────────

function _renderMatrix(container, cellMap) {
  const card = container.querySelector('#hm-matrix-card .card-body');

  // Probabilities 5 down to 1; Impacts 1 to 5
  const rows = [];

  // Header row
  rows.push(`
    <div class="hm-row hm-header-row">
      <div class="hm-axis-label hm-p-label"></div>
      ${[1,2,3,4,5].map(i => `<div class="hm-cell hm-col-header">Impact ${i}</div>`).join('')}
    </div>`);

  for (let p = 5; p >= 1; p--) {
    const cells = [];
    for (let i = 1; i <= 5; i++) {
      const c = cellMap[`${p}-${i}`] ?? { probability: p, impact: i, risk_score: p*i, severity: 'Low', count: 0, risks: [] };
      const bg     = SEV_BG[c.severity]     ?? '#F1F5F9';
      const border = SEV_BORDER[c.severity] ?? '#CBD5E1';
      cells.push(`
        <div class="hm-cell hm-data-cell"
             data-p="${p}" data-i="${i}"
             style="background:${bg};border-color:${border}"
             title="P${p} × I${i} = ${c.risk_score} (${c.severity}) · ${c.count} risk(s)"
             tabindex="0" role="button" aria-label="Probability ${p} Impact ${i} cell, ${c.severity}, ${c.count} risks">
          <div class="hm-score">${c.risk_score}</div>
          <div class="hm-sev-label" style="color:${_sevFgColor(c.severity)}">${c.severity}</div>
          ${c.count > 0 ? `<div class="hm-badge">${c.count}</div>` : ''}
        </div>`);
    }
    rows.push(`
      <div class="hm-row">
        <div class="hm-axis-label hm-p-label">P${p}</div>
        ${cells.join('')}
      </div>`);
  }

  // Impact axis label
  card.innerHTML = `
    <div class="hm-wrap">
      <div class="hm-p-axis-title">Probability ↑</div>
      <div class="hm-grid">
        ${rows.join('')}
        <div class="hm-row">
          <div class="hm-axis-label"></div>
          <div class="hm-col-footer" style="grid-column:span 5;text-align:center;font-size:0.72rem;color:var(--text-muted);padding:4px 0">Impact →</div>
        </div>
      </div>
    </div>`;

  // Wire hover tooltips and click drill-down
  card.querySelectorAll('.hm-data-cell').forEach(cell => {
    cell.addEventListener('click',   () => _drillDown(container, cellMap, +cell.dataset.p, +cell.dataset.i));
    cell.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); cell.click(); }
    });
  });
}

function _sevFgColor(sev) {
  return { Low: '#065F46', Medium: '#92400E', High: '#9A3412', Critical: '#991B1B' }[sev] ?? '#374151';
}

// ─── Drill-down panel ─────────────────────────────────────────────────────

function _drillDown(container, cellMap, p, i) {
  const c = cellMap[`${p}-${i}`] ?? { probability: p, impact: i, risk_score: p*i, severity: 'Low', count: 0, risks: [] };

  // Highlight selected cell
  container.querySelectorAll('.hm-data-cell').forEach(el => el.classList.remove('hm-selected'));
  const sel = container.querySelector(`.hm-data-cell[data-p="${p}"][data-i="${i}"]`);
  sel?.classList.add('hm-selected');

  const drillCard = container.querySelector('#hm-drill-card');
  const drillTitle = container.querySelector('#hm-drill-title');
  const drillBody  = container.querySelector('#hm-drill-body');

  drillCard.style.display = '';
  drillTitle.innerHTML = `
    P${p} × I${i} = <strong>${c.risk_score}</strong>&nbsp;
    ${severityBadge(c.severity)}&nbsp;
    <span style="font-size:0.78rem;color:var(--text-muted)">${c.count} risk(s)</span>`;

  if (c.risks.length === 0) {
    drillBody.innerHTML = `<div class="empty-state" style="padding:24px">No risks in this cell.</div>`;
    return;
  }

  drillBody.innerHTML = `
    <table class="data-table" style="width:100%">
      <thead>
        <tr>
          <th>ID</th><th>Title</th><th>Project</th><th>Status</th>
        </tr>
      </thead>
      <tbody>
        ${c.risks.map(r => `
          <tr class="table-row-hover">
            <td><span class="link-text hm-risk-link tabnum" data-rid="${_escape(r.risk_id)}" style="cursor:pointer">${_escape(r.risk_id)}</span></td>
            <td>${_escape(r.title)}</td>
            <td><span class="small-id">${_escape(r.project_id)}</span></td>
            <td>${_statusBadge(r.status)}</td>
          </tr>`).join('')}
      </tbody>
    </table>`;

  // Wire risk detail clicks
  drillBody.querySelectorAll('.hm-risk-link').forEach(link => {
    link.addEventListener('click', () => _openRiskDetail(link.dataset.rid));
  });
}

function _statusBadge(status) {
  const cls = { Open: 'badge-high', Monitoring: 'badge-info', Mitigated: 'badge-low', Closed: 'badge-success', Escalated: 'badge-critical' }[status] ?? 'badge-medium';
  return `<span class="badge ${cls}">${_escape(status)}</span>`;
}

// ─── Risk Detail modal ────────────────────────────────────────────────────

async function _openRiskDetail(riskId) {
  openModal({
    title: `Risk Detail — ${riskId}`,
    bodyHTML: `<div id="hm-risk-modal-body">${buildSkeleton('text', 6)}</div>`,
    buttons: [{ label: 'Close', type: 'secondary', onClick: () => {} }],
  });

  try {
    const res = await apiFetch(`/api/risks/${encodeURIComponent(riskId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const r = await res.json();

    document.getElementById('hm-risk-modal-body').innerHTML = `
      <div class="detail-meta-grid">
        ${_metaItem('Risk ID',      r.risk_id)}
        ${_metaItem('Project',      r.project_id)}
        ${_metaItem('Status',       r.status)}
        ${_metaItem('Severity',     r.severity)}
        ${_metaItem('Category',     r.category)}
        ${_metaItem('Probability',  r.probability)}
        ${_metaItem('Impact',       r.impact)}
        ${_metaItem('Risk Score',   r.risk_score)}
        ${_metaItem('Risk Owner',   r.risk_owner ?? '—')}
        ${_metaItem('Identified',   r.identification_date ?? '—')}
      </div>
      ${r.description ? `<div class="detail-desc" style="margin-top:12px"><strong>Description</strong><p style="margin-top:4px">${_escape(r.description)}</p></div>` : ''}
      ${r.mitigation_strategy ? `<div class="detail-desc" style="margin-top:8px"><strong>Mitigation Strategy</strong><p style="margin-top:4px">${_escape(r.mitigation_strategy)}</p></div>` : ''}`;
  } catch (err) {
    const el = document.getElementById('hm-risk-modal-body');
    if (el) el.innerHTML = `<p style="color:#EF4444">Failed to load risk: ${_escape(err.message)}</p>`;
    toast(`Failed to load risk ${riskId}: ${err.message}`, 'error');
  }
}

function _metaItem(label, value) {
  return `
    <div class="detail-meta-item">
      <div class="detail-label">${_escape(label)}</div>
      <div style="font-size:0.85rem;color:var(--text-primary);font-weight:600">${_escape(String(value ?? '—'))}</div>
    </div>`;
}
