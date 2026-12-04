/**
 * static/js/app.js
 * ----------------
 * PRMAMS Application Shell & Navigation Controller
 *
 * Responsibilities:
 *  - Initialise Lucide icons
 *  - Wire sidebar navigation (view switching)
 *  - Manage sidebar collapse on tablet viewports
 *  - Fetch /api/metadata and display Dataset Source Badge
 *  - Wire the Refresh button
 *  - Render correct view on nav click
 */

import { renderDashboard }   from './dashboard.js';
import { renderProjects }    from './projects.js';
import { renderRisks }       from './risks.js';
import { renderHeatmap }     from './heatmap.js';
import { renderMitigations } from './mitigations.js';
import { renderAnalytics }   from './analytics.js';
import { renderPredictions } from './predictions.js';
import { renderReports }     from './reports.js';
import { renderAiAnalyzer }  from './ai_analyzer.js';
import { toast, animateViewIn, apiFetch } from './ui.js';
import { initAuth } from './auth.js';

// ============================================================
//  View registry
// ============================================================

const VIEW_TITLES = {
  'dashboard':     'Executive Dashboard',
  'projects':      'Projects',
  'risk-register': 'Risk Register',
  'heatmap':       '5×5 Risk Heatmap',
  'mitigations':   'Mitigations',
  'ai-analyzer':   'AI Risk Analyzer',
  'analytics':     'Risk Analytics',
  'predictions':   'Predictions & What-If',
  'reports':       'Reports & Data',
};

// ============================================================
//  State
// ============================================================

let _currentView = 'dashboard';

// ============================================================
//  Bootstrap
// ============================================================

document.addEventListener('DOMContentLoaded', () => {
  // 1. Initialise Lucide icon set
  if (window.lucide) window.lucide.createIcons();

  // 2. Auth gate: initAuth() shows the login screen if no token;
  //    once logged in it fires 'prmams:authed' and we boot the app.
  document.addEventListener('prmams:authed', () => {
    _bootApp();
  }, { once: true });

  initAuth();
});

function _bootApp() {
  // Wire navigation items
  _bindNav();

  // Wire sidebar toggle (tablet)
  _bindSidebarToggle();

  // Wire refresh button
  _bindRefresh();

  // Load metadata badge
  _loadMetadataBadge();

  // Render initial view
  _activateView('dashboard');
}


// ============================================================
//  Navigation binding
// ============================================================

function _bindNav() {
  document.querySelectorAll('.nav-item[data-view]').forEach(item => {
    item.addEventListener('click', () => {
      const view = item.dataset.view;
      _activateView(view);
      // Close drawer on tablet
      _closeSidebarDrawer();
    });

    // Keyboard accessibility
    item.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        item.click();
      }
    });
  });
}


// ============================================================
//  View activation
// ============================================================

function _activateView(viewName) {
  _currentView = viewName;

  // Update active state on nav items
  document.querySelectorAll('.nav-item[data-view]').forEach(item => {
    const isActive = item.dataset.view === viewName;
    item.classList.toggle('active', isActive);
    item.setAttribute('aria-current', isActive ? 'page' : 'false');
  });

  // Update top bar title
  const titleEl = document.getElementById('view-title');
  if (titleEl) titleEl.textContent = VIEW_TITLES[viewName] || viewName;

  // Render the view
  const container = document.getElementById('view-container');
  if (!container) return;

  if (viewName === 'dashboard') {
    renderDashboard(container);
  } else if (viewName === 'projects') {
    renderProjects(container);
  } else if (viewName === 'risk-register') {
    renderRisks(container);
  } else if (viewName === 'heatmap') {
    renderHeatmap(container);
  } else if (viewName === 'mitigations') {
    renderMitigations(container);
  } else if (viewName === 'analytics') {
    renderAnalytics(container);
  } else if (viewName === 'predictions') {
    renderPredictions(container);
  } else if (viewName === 'reports') {
    renderReports(container);
  } else if (viewName === 'ai-analyzer') {
    renderAiAnalyzer(container);
  } else {
    _renderPlaceholder(container, viewName);
  }
}


// ============================================================
//  Placeholder view renderer (Phases 6-9)
// ============================================================

const PLACEHOLDER_META = {
  'projects':      { icon: 'folder-kanban',  phase: 'Phase 6', desc: 'Full project CRUD, status tracking, and portfolio overview.' },
  'risk-register': { icon: 'shield-alert',   phase: 'Phase 6', desc: 'Risk register with filtering, sorting, and inline editing.' },
  'heatmap':       { icon: 'grid-3x3',       phase: 'Phase 6', desc: 'Interactive 5×5 probability-impact heatmap visualization.' },
  'mitigations':   { icon: 'shield-check',   phase: 'Phase 7', desc: 'Mitigation action tracking, assignment, and status updates.' },
  'analytics':     { icon: 'bar-chart-3',    phase: 'Phase 7', desc: 'Deep analytics: correlation, residual risk, before/after comparison.' },
  'predictions':   { icon: 'brain-circuit',  phase: 'Phase 8', desc: 'ML risk escalation predictions and what-if scenario simulations.' },
  'reports':       { icon: 'file-bar-chart', phase: 'Phase 9', desc: 'Export reports, import datasets, and manage data sources.' },
};

function _renderPlaceholder(container, viewName) {
  const meta = PLACEHOLDER_META[viewName] || { icon: 'layers', phase: 'Coming Soon', desc: 'This view is under construction.' };

  container.innerHTML = `
    <div class="placeholder-view view">
      <i data-lucide="${meta.icon}" width="56" height="56"></i>
      <span class="placeholder-pill">${meta.phase}</span>
      <h2>${VIEW_TITLES[viewName] || viewName}</h2>
      <p>${meta.desc}</p>
      <p style="font-size:0.75rem;color:#CBD5E1;margin-top:4px;">
        Backend API is fully operational — UI coming in the next phase.
      </p>
    </div>`;

  if (window.lucide) window.lucide.createIcons({ nodes: [container] });
  animateViewIn(container);
}


// ============================================================
//  Sidebar drawer (tablet)
// ============================================================

function _bindSidebarToggle() {
  const toggleBtn  = document.getElementById('sidebar-toggle');
  const sidebar    = document.getElementById('sidebar');
  const backdrop   = document.getElementById('sidebar-backdrop');

  if (!toggleBtn || !sidebar) return;

  toggleBtn.addEventListener('click', () => {
    const isOpen = sidebar.classList.toggle('open');
    toggleBtn.setAttribute('aria-expanded', String(isOpen));
    if (backdrop) backdrop.classList.toggle('show', isOpen);
  });

  backdrop?.addEventListener('click', _closeSidebarDrawer);
}

function _closeSidebarDrawer() {
  const sidebar  = document.getElementById('sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');
  const toggleBtn = document.getElementById('sidebar-toggle');

  sidebar?.classList.remove('open');
  backdrop?.classList.remove('show');
  toggleBtn?.setAttribute('aria-expanded', 'false');
}


// ============================================================
//  Dataset Source Badge  — GET /api/metadata
// ============================================================

async function _loadMetadataBadge() {
  const badgeEl = document.getElementById('dataset-badge');
  const labelEl = document.getElementById('dataset-label');
  if (!badgeEl || !labelEl) return;

  try {
    const res  = await apiFetch('/api/metadata');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    const meta   = data.dataset_metadata;
    const source = meta?.source_type || meta?.dataset_name || 'Unknown';
    const isSynth = source.toLowerCase().includes('synthetic') ||
                    source.toLowerCase().includes('seed');

    labelEl.textContent = isSynth ? 'Synthetic Data' : 'Uploaded Data';
    badgeEl.className   = `dataset-badge ${isSynth ? 'synthetic' : 'uploaded'}`;
    badgeEl.title       = `Source: ${source}`;
  } catch {
    labelEl.textContent = 'Data Source';
    badgeEl.className   = 'dataset-badge synthetic';
  }
}


// ============================================================
//  Refresh button
// ============================================================

function _bindRefresh() {
  const btn = document.getElementById('refresh-btn');
  if (!btn) return;

  btn.addEventListener('click', async () => {
    btn.classList.add('spinning');
    btn.disabled = true;

    try {
      await _loadMetadataBadge();
      const container = document.getElementById('view-container');
      if (container) {
        if (_currentView === 'dashboard') {
          await renderDashboard(container);
        } else if (_currentView === 'projects') {
          await renderProjects(container);
        } else if (_currentView === 'risk-register') {
          await renderRisks(container);
        } else if (_currentView === 'heatmap') {
          await renderHeatmap(container);
        } else if (_currentView === 'mitigations') {
          await renderMitigations(container);
        } else if (_currentView === 'analytics') {
          await renderAnalytics(container);
        } else if (_currentView === 'predictions') {
          await renderPredictions(container);
        } else if (_currentView === 'reports') {
          await renderReports(container);
        } else if (_currentView === 'ai-analyzer') {
          renderAiAnalyzer(container);
        }
      }
      toast('Dashboard refreshed with latest data', 'success', 2500);
    } catch (err) {
      toast(`Refresh failed: ${err.message}`, 'error');
    } finally {
      btn.classList.remove('spinning');
      btn.disabled = false;
      if (window.lucide) window.lucide.createIcons({ nodes: [btn] });
    }
  });
}
