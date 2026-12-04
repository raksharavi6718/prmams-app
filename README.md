# PRMAMS — Project Risk Management & Analytics Management System

> **Enterprise-grade risk intelligence platform** — full CRUD risk register, ML-powered escalation predictions, interactive heatmaps, real-time analytics dashboards, Role-Based Access Control, and CSV data import/export. Built with FastAPI + SQLite + vanilla ES6 (no frontend frameworks).

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Technology Stack](#technology-stack)
4. [Folder Structure](#folder-structure)
5. [Feature List](#feature-list)
6. [Risk Scoring Formula & ML Rationale](#risk-scoring-formula--ml-rationale)
7. [Setup & Installation](#setup--installation)
8. [Running the App](#running-the-app)
9. [Demo Credentials](#demo-credentials)
10. [Running Tests](#running-tests)
11. [API Reference](#api-reference)
12. [Browser Verification Checklist](#browser-verification-checklist)

---

## Overview

PRMAMS is a single-page enterprise application for managing portfolio-level project risk. It lets risk managers, project analysts, and executives:

- Track **40+ projects** and **240+ risks** across 8 departments with full CRUD operations.
- Score every risk on a **5×5 probability–impact matrix** (scores 1–25, four severity bands).
- Manage **mitigation actions** (assign owners, deadlines, track effectiveness and residual risk).
- Visualise trends and distributions via **Plotly** charts embedded in every view.
- Run **ML risk escalation predictions** (Decision Tree vs. Random Forest comparison).
- Perform **What-If simulations** without touching the database.
- **Export** any dataset as CSV and **import** CSV uploads with validation.
- Enforce **Role-Based Access Control** (Admin vs. Analyst) with JWT Bearer tokens.

---

## Architecture

```
Browser (SPA)
  │
  │  ES6 modules (static/js/)
  │  Plotly.js for charts
  │
  ▼
FastAPI Application (app/)
  ├── app/main.py          — ASGI entry point, mounts routers & static files
  ├── app/auth.py          — JWT creation/verification, password hashing
  ├── app/routes/          — RESTful routers (projects, risks, mitigations, analytics, data, auth)
  ├── app/analytics/       — Pandas/NumPy analytics engine + ML predictor
  └── app/db/              — SQLite connection factory, schema, seed data
  │
  ▼
SQLite (data/prmams.db)
  Tables: projects · risks · mitigations · risk_history · users · dataset_metadata
```

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.10+, FastAPI, Uvicorn |
| **Data** | SQLite (via built-in `sqlite3`), Pandas, NumPy |
| **ML** | scikit-learn (DecisionTreeClassifier, RandomForestClassifier) |
| **Auth** | PyJWT, bcrypt (passlib), OAuth2 Password Bearer |
| **Frontend** | Vanilla ES6 modules, Plotly.js, Lucide icons |
| **Testing** | pytest, httpx (FastAPI TestClient) |

---

## Folder Structure

```
prmams/
├── app/
│   ├── main.py                 # FastAPI app factory, router mounts
│   ├── auth.py                 # JWT auth helpers, apiFetch wrapper
│   ├── routes/
│   │   ├── auth.py             # POST /api/auth/login, /register, /users
│   │   ├── projects.py         # CRUD /api/projects/
│   │   ├── risks.py            # CRUD /api/risks/
│   │   ├── mitigations.py      # CRUD /api/mitigations/
│   │   ├── analytics.py        # GET  /api/analytics/* (dashboard, heatmap, etc.)
│   │   └── data.py             # GET/POST /api/data/* (export, upload, reset)
│   ├── analytics/
│   │   ├── engine.py           # Pandas KPI/analytics computations
│   │   └── predictor.py        # ML model training & inference
│   └── db/
│       ├── database.py         # SQLite connection factory, risk scoring helpers
│       ├── schema.py           # CREATE TABLE statements
│       └── seed_data.py        # Deterministic synthetic data generator (seed=42)
├── static/
│   ├── index.html              # SPA shell
│   ├── css/
│   │   └── styles.css
│   └── js/
│       ├── app.js              # Router + nav shell
│       ├── ui.js               # Shared utilities: countUp, toast, modal, downloadBlob
│       ├── auth.js             # Login/register forms, apiFetch() with Bearer token
│       ├── dashboard.js        # Executive KPI dashboard
│       ├── projects.js         # Project CRUD view
│       ├── risks.js            # Risk register CRUD view
│       ├── mitigations.js      # Mitigation management view
│       ├── heatmap.js          # Interactive 5×5 risk heatmap
│       ├── analytics.js        # Deep analytics & smart insights view
│       ├── predictions.js      # ML predictions & What-If simulator
│       └── reports.js          # CSV exports, data upload, exposure chart
├── tests/
│   ├── test_projects.py
│   ├── test_risks.py
│   ├── test_mitigations.py
│   ├── test_analytics.py
│   ├── test_auth.py
│   ├── test_data.py
│   └── test_frontend_smoke.py
├── data/
│   └── prmams.db               # SQLite database (auto-created on first run)
├── requirements.txt
└── README.md
```

---

## Feature List

### Screen 1 — Login & Registration
- JWT-based authentication with username/password.
- Persistent `localStorage` token; auto-redirect to dashboard on valid token.
- Register new Analyst accounts; Admins can view all users.

### Screen 2 — Executive Dashboard
- 8 live KPI tiles (projects, risks, critical count, high-risk projects, mitigation rate, overdue, total/residual exposure).
- Severity distribution doughnut, category distribution bar, 6-month trend line.
- Department & Project Risk Analysis chart (avg risk score per department).
- Critical risk alerts panel, top-5 risks table, activity feed.

### Screen 3 — Project Management
- Full CRUD: create, edit, delete projects with validation.
- Search, filter (department / status / priority), sortable table.
- Project detail modal with linked risk table and **authenticated CSV report download**.

### Screen 4 — Risk Register
- Full CRUD for 240 risks (probability 1–5 × impact 1–5 = risk score).
- Live score/severity preview while editing.
- Filter by project, category, severity, status; full-text search.

### Screen 5 — Mitigation Management
- Create/edit/delete mitigation actions with assignee, deadline, progress, effectiveness.
- **Before vs After Risk Exposure** chart (original vs. residual by project).
- Status KPI tiles; project-based filtering.

### Screen 6 — 5×5 Risk Heatmap
- Interactive Plotly heatmap coloured by severity band.
- Click any cell to drill into the risk list; click a risk ID to open full detail modal.

### Screen 7 — Risk Analytics
- Smart AI-generated insight cards (data-driven, never hardcoded).
- Descriptive statistics (mean, median, std, quartiles) for risk scores and budgets.
- New vs. resolved risk trend, Pearson correlation matrix heatmap.

### Screen 8 — Predictions & What-If Simulator
- Decision Tree vs. Random Forest comparison (accuracy, precision, recall, F1).
- Feature importance bar chart.
- Interactive What-If simulator: adjust probability, impact, effectiveness → see portfolio exposure delta instantly.

### Screen 9 — Reports & Data Management
- 4 CSV export cards (projects, risks, mitigations, summary) with filter parameters.
- Per-project CSV report download.
- Plotly **Exposure Snapshot** chart (avg risk score + critical count by department).
- Dataset status card (source, record counts, seed).
- CSV template downloads (Projects / Risks / Mitigations).
- CSV upload panel with drag-and-drop, append/replace modes, row validation.
- Synthetic data reset button (Admin only).

### Role-Based Access Control
- **Admin**: full access to all CRUD, user list, data reset.
- **Analyst**: read-only on analytics; can create/edit risks and mitigations but cannot delete projects or reset data.
- All API calls use `Authorization: Bearer <token>` via `apiFetch()`.

---

## Risk Scoring Formula & ML Rationale

### Scoring Formula

```
Risk Score = Probability × Impact
```

Both **Probability** and **Impact** are integers from 1 (lowest) to 5 (highest).

| Risk Score | Severity |
|---|---|
| 1–4 | **Low** |
| 5–9 | **Medium** |
| 10–16 | **High** |
| 17–25 | **Critical** |

**Examples:**
- Probability 2, Impact 3 → Score 6 → **Medium**
- Probability 4, Impact 5 → Score 20 → **Critical**

### Residual Risk

After a mitigation action is applied:

```
Residual Score = Risk Score reduced by effectiveness of the mitigation control
```

The `residual_risk_score` stored per mitigation is computed by reducing the original `probability` and `impact` by up to 2 points based on the `effectiveness_score` percentage (0–100%).

### ML Model Rationale

PRMAMS trains two classifiers on the live risk dataset:

| Model | Rationale |
|---|---|
| **Decision Tree** | Interpretable, audit-friendly — shows exact decision rules. |
| **Random Forest** | Higher accuracy through ensemble averaging; reduces overfitting. |

**Features used:** probability, impact, risk_score, category (encoded), status (encoded).  
**Target:** binary label — will this risk escalate to High or Critical severity?

**Limitations:**
- Trained on synthetic data (~240 records). Real-world accuracy requires hundreds of historical escalation events.
- No temporal features; the model does not capture time-series trajectory.
- Retrains on every `/api/analytics/predictions` call — no model persistence.
- With fewer than 30 risks or only one class present, the endpoint returns `ml_available: false`.

---

## Setup & Installation

### Prerequisites

- Python 3.10 or higher
- pip (Python package manager)

### Steps

```bash
# 1. Clone the repository
git clone <repo-url>
cd prmams

# 2. Create and activate a virtual environment
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) Pre-seed the database with synthetic data
#    This happens automatically on first launch, but you can run it manually:
python -c "from app.db.seed_data import seed_database; seed_database()"
```

### requirements.txt (key packages)

```
fastapi
uvicorn[standard]
pandas
numpy
scikit-learn
passlib[bcrypt]
python-jose[cryptography]
python-multipart
httpx
pytest
```

---

## Running the App

```bash
uvicorn app.main:app --reload
```

The app will be available at **http://127.0.0.1:8000**.

The interactive API docs (Swagger UI) are at **http://127.0.0.1:8000/docs**.

The database (`data/prmams.db`) and demo users are created automatically on first startup.

---

## Demo Credentials

| Role | Username | Password | Access Level |
|---|---|---|---|
| **Admin** | `admin` | `Admin@123` | Full access — CRUD, user list, data reset |
| **Analyst** | `analyst` | `User@123` | Analytics, risk/mitigation management, no delete/reset |

> **Note:** These accounts are seeded automatically every time the app starts, even if project data already exists. You can always log in with these credentials against an existing database.

---

## Running Tests

```bash
python -m pytest tests/ -v
```

Expected output: **206+ tests passing, 0 failures**.

To run a specific test file:

```bash
python -m pytest tests/test_analytics.py -v
python -m pytest tests/test_auth.py -v
```

---

## API Reference

All endpoints are under the base path `/api/`.

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/auth/login` | Obtain JWT token |
| `POST` | `/api/auth/register` | Register new user |
| `GET` | `/api/auth/users` | List users (Admin only) |
| `GET/POST` | `/api/projects/` | List / Create projects |
| `GET/PUT/DELETE` | `/api/projects/{id}` | Get / Update / Delete project |
| `GET/POST` | `/api/risks/` | List / Create risks |
| `GET/PUT/DELETE` | `/api/risks/{id}` | Get / Update / Delete risk |
| `GET/POST` | `/api/mitigations/` | List / Create mitigations |
| `GET/PUT/DELETE` | `/api/mitigations/{id}` | Get / Update / Delete mitigation |
| `GET` | `/api/analytics/dashboard` | Full dashboard KPIs |
| `GET` | `/api/analytics/heatmap` | 5×5 heatmap data |
| `GET` | `/api/analytics/overview` | Deep analytics (stats, correlations, residual by project/category) |
| `GET` | `/api/analytics/mitigations` | Mitigation summary metrics |
| `GET` | `/api/analytics/insights` | Smart data-driven insights |
| `POST` | `/api/analytics/what-if` | What-If simulation (read-only) |
| `GET` | `/api/analytics/predictions` | ML risk escalation predictions |
| `GET` | `/api/data/export/{entity}` | Download CSV export |
| `GET` | `/api/data/export/project/{id}` | Per-project CSV report |
| `GET` | `/api/data/template/{entity}` | Download CSV upload template |
| `POST` | `/api/data/upload` | Upload and import CSV data |
| `POST` | `/api/data/reset-synthetic` | Reset to synthetic seed data (Admin only) |
| `GET` | `/api/metadata` | Dataset metadata / record counts |

All endpoints (except `/api/auth/login` and `/api/auth/register`) require `Authorization: Bearer <token>`.

---

## Browser Verification Checklist

After starting the server, verify the full app end-to-end:

1. **Login** — Navigate to `http://127.0.0.1:8000`. Enter `admin` / `Admin@123`. Confirm redirect to Dashboard.
2. **Dashboard** — All 8 KPI tiles show non-zero numbers. All 4 charts render (severity doughnut, category bar, trend line, department chart with labels not overlapping the legend).
3. **Projects** — Table loads with 40 projects. Create a new project → it appears in the table. Edit and Delete work. Click a project row → detail modal shows linked risks and a "Download Report" button that triggers a CSV download.
4. **Risks** — 240 risks load. Filter by severity "Critical" → list updates. Create a risk with Probability 5 × Impact 5 → score shows 25 / Critical in the preview. Edit and Delete work.
5. **Mitigations** — KPI tiles load. **"Before vs After Risk Exposure"** bar chart renders with two bar groups (Original / Residual). Create a mitigation.
6. **Heatmap** — 5×5 matrix renders. Click cell (5,5) → shows Critical risk list. Click a risk ID → detail modal opens.
7. **Analytics** — Smart insight cards appear. Statistics table shows mean/median/std. Charts render.
8. **Predictions** — ML results panel shows accuracy metrics for both models. What-If simulator returns a result when you submit a simulation.
9. **Reports**:
   - Exposure Snapshot chart renders bars for each department (uses `avg_risk_score` and `critical_count`).
   - Click "Download CSV" on the Projects export card → browser saves `projects.csv` (not a 401 error).
   - Click "Projects Template" button → browser saves `template_projects.csv`.
10. **Analyst user** — Log out, log in as `analyst` / `User@123`. Confirm Admin-only buttons (Delete Project, Reset Data) are hidden or disabled.
11. **Console** — Open browser DevTools → Console tab. Zero red errors should appear across all views.
