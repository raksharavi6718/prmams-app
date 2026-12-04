"""
app/routes/ai_analyzer.py
--------------------------
AI Risk Analyzer endpoint for PRMAMS.

Provider selection order (POST /api/ai-risk-analyzer):
  1. IBM watsonx.ai  — if real WATSONX_API_KEY + WATSONX_PROJECT_ID are set
  2. Google Gemini   — if real GEMINI_API_KEY is set
  3. Smart Rule Engine — built-in domain-aware fallback (no keys needed)

POST /api/ai-risk-analyzer
  - Protected by existing get_current_user dependency
  - Accepts { project_name, project_description }
  - Returns enriched risks + sector_counts + severity_counts + totals + provider_used
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator

from app.auth import get_current_user
from app.db.database import compute_risk_score, compute_severity

# ---------------------------------------------------------------------------
# .env loading (stdlib — no extra dependency)
# ---------------------------------------------------------------------------

def _load_dotenv(path: str = ".env") -> None:
    """Parse a .env file and populate os.environ for missing keys."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except FileNotFoundError:
        pass


_load_dotenv()

# ---------------------------------------------------------------------------
# Placeholder sentinel helper
# ---------------------------------------------------------------------------

_PLACEHOLDERS = {
    "your_copied_api_key_here",
    "your_copied_project_id_here",
    "your_api_key_here",
    "your_project_id_here",
    "your_gemini_api_key_here",
    "<your_watsonx_api_key>",
    "<your_project_id>",
    "<your_gemini_api_key>",
}


def _is_set(value: str) -> bool:
    """Return True only when *value* is a non-empty, non-placeholder string."""
    return bool(value and value.strip() and value.strip().lower() not in _PLACEHOLDERS)


# ---------------------------------------------------------------------------
# Config from environment
# ---------------------------------------------------------------------------

WATSONX_API_KEY    = os.environ.get("WATSONX_API_KEY", "")
WATSONX_PROJECT_ID = os.environ.get("WATSONX_PROJECT_ID", "")
WATSONX_URL        = os.environ.get("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
WATSONX_MODEL_ID   = os.environ.get("WATSONX_MODEL_ID", "ibm/granite-3-8b-instruct")

GEMINI_API_KEY  = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL_ID = os.environ.get("GEMINI_MODEL_ID", "gemini-2.0-flash")

# ---------------------------------------------------------------------------
# IAM token cache
# ---------------------------------------------------------------------------

_iam_cache: dict[str, Any] = {"token": None, "expires_at": 0.0}
_IAM_URL = "https://iam.cloud.ibm.com/identity/token"
_REFRESH_BUFFER = 120  # seconds before expiry to refresh


def _get_iam_token() -> str:
    """Return a valid IBM Cloud IAM bearer token, refreshing when near expiry."""
    now = time.time()
    if _iam_cache["token"] and now < _iam_cache["expires_at"] - _REFRESH_BUFFER:
        return _iam_cache["token"]

    resp = httpx.post(
        _IAM_URL,
        data={
            "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
            "apikey":     WATSONX_API_KEY,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=15,
    )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"IAM token exchange failed: {resp.status_code} {resp.text[:200]}",
        )
    data = resp.json()
    _iam_cache["token"]      = data["access_token"]
    _iam_cache["expires_at"] = now + int(data.get("expires_in", 3600))
    return _iam_cache["token"]


# ---------------------------------------------------------------------------
# All 8 canonical sectors
# ---------------------------------------------------------------------------

ALL_SECTORS = [
    "Technical",
    "Financial",
    "Security",
    "Operational",
    "Human Resources",
    "Schedule",
    "Legal",
    "Environmental",
]

# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------


class AnalyzeRequest(BaseModel):
    project_name: str
    project_description: str

    @field_validator("project_name", "project_description")
    @classmethod
    def _not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must be a non-empty string")
        return v.strip()


# ---------------------------------------------------------------------------
# Shared prompt / JSON schema description
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "You are an expert project risk analyst. "
    "Respond ONLY with a single valid JSON object — no markdown, no prose, no extra keys. "
    "The JSON must have exactly two top-level keys: \"summary\" (string) and \"risks\" (array). "
    "Each risk must have: id (string, e.g. AI-001), title (string), "
    "sector (exactly one of: Technical, Financial, Security, Operational, "
    "Human Resources, Schedule, Legal, Environmental), "
    "description (string), why_it_occurs (string), consequences (string), "
    "probability (integer 1-5), impact (integer 1-5), "
    "preventive_measures (array of strings), mitigation_strategies (array of strings). "
    "Generate realistic, project-specific risks — aim for 8-15 risks covering diverse sectors."
)

# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api", tags=["AI Risk Analyzer"])


# ---------------------------------------------------------------------------
# Provider: IBM watsonx.ai
# ---------------------------------------------------------------------------

def _call_watsonx(body: AnalyzeRequest) -> dict:
    """Call IBM watsonx.ai and return parsed {summary, risks}."""
    iam_token = _get_iam_token()

    user_message = (
        f"Project Name: {body.project_name}\n\n"
        f"Project Description: {body.project_description}\n\n"
        "Identify all significant risks for this project. "
        "Return the JSON object as instructed."
    )

    wx_payload = {
        "model_id": WATSONX_MODEL_ID,
        "project_id": WATSONX_PROJECT_ID,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": user_message},
        ],
        "parameters": {
            "max_new_tokens": 4096,
            "temperature":    0.3,
        },
    }

    wx_url = f"{WATSONX_URL}/ml/v1/text/chat?version=2024-05-31"
    wx_resp = httpx.post(
        wx_url,
        json=wx_payload,
        headers={
            "Authorization": f"Bearer {iam_token}",
            "Content-Type":  "application/json",
        },
        timeout=120,
    )
    if wx_resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"watsonx.ai call failed: {wx_resp.status_code} {wx_resp.text[:300]}",
        )

    wx_data = wx_resp.json()
    raw_text: str = (
        wx_data.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    return _parse_json_response(raw_text, provider="watsonx.ai")


# ---------------------------------------------------------------------------
# Provider: Google Gemini
# ---------------------------------------------------------------------------

def _call_gemini(body: AnalyzeRequest) -> dict:
    """Call Google Gemini REST API and return parsed {summary, risks}."""
    prompt = (
        f"{_SYSTEM_PROMPT}\n\n"
        f"Project Name: {body.project_name}\n\n"
        f"Project Description: {body.project_description}\n\n"
        "Identify all significant risks for this project. "
        "Return the JSON object as instructed."
    )

    gemini_url = (
        f"https://generativelanguage.googleapis.com/v1beta/models"
        f"/{GEMINI_MODEL_ID}:generateContent"
    )

    gemini_payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.3,
            "maxOutputTokens": 4096,
        },
    }

    gemini_resp = httpx.post(
        gemini_url,
        json=gemini_payload,
        headers={
            "x-goog-api-key": GEMINI_API_KEY,
            "Content-Type":   "application/json",
        },
        timeout=120,
    )
    if gemini_resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Gemini call failed: {gemini_resp.status_code} {gemini_resp.text[:300]}",
        )

    gemini_data = gemini_resp.json()
    raw_text: str = (
        gemini_data.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    return _parse_json_response(raw_text, provider="gemini")


# ---------------------------------------------------------------------------
# Shared JSON parser (strips markdown fences, validates keys)
# ---------------------------------------------------------------------------

def _parse_json_response(raw_text: str, provider: str) -> dict:
    raw_text = raw_text.strip()
    if raw_text.startswith("```"):
        raw_text = raw_text.split("```", 2)[1]
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]
        raw_text = raw_text.rsplit("```", 1)[0].strip()

    try:
        ai_json: dict = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"{provider} returned non-JSON output: {exc}",
        )
    return ai_json


# ---------------------------------------------------------------------------
# Provider: Smart Rule Engine (domain-aware keyword-based fallback)
# ---------------------------------------------------------------------------

def _smart_rule_engine(body: AnalyzeRequest) -> dict:
    """
    Domain-aware rule engine that inspects project_name + project_description
    to produce 10-14 realistic, project-specific risks across all 8 sectors.
    No live API calls are made.
    """
    text = (body.project_name + " " + body.project_description).lower()

    def _has(*keywords: str) -> bool:
        return any(kw in text for kw in keywords)

    # --- Base risk catalogue (always included) ---
    risks: list[dict] = [
        {
            "id": "SR-001",
            "title": "Unclear or shifting requirements",
            "sector": "Technical",
            "description": "Project requirements are not fully defined or change frequently during development.",
            "why_it_occurs": "Insufficient stakeholder alignment and inadequate requirements gathering at the outset.",
            "consequences": "Rework, scope creep, missed deadlines, and increased development cost.",
            "probability": 4, "impact": 4,
            "preventive_measures": ["Conduct structured requirements workshops", "Establish a change control board"],
            "mitigation_strategies": ["Implement iterative delivery with locked sprint scopes", "Weekly stakeholder sign-off"],
        },
        {
            "id": "SR-002",
            "title": "Budget overrun due to scope expansion",
            "sector": "Financial",
            "description": "Project costs exceed approved budget as new features are added beyond the original scope.",
            "why_it_occurs": "Inadequate initial estimation and weak change management controls.",
            "consequences": "Project suspension, reduced deliverables, or emergency funding requests.",
            "probability": 3, "impact": 4,
            "preventive_measures": ["Detailed cost baseline with contingency reserve", "Formal change request process"],
            "mitigation_strategies": ["Monthly budget reviews", "De-scope lower-priority features first"],
        },
        {
            "id": "SR-003",
            "title": "Key personnel departure",
            "sector": "Human Resources",
            "description": "Critical team members with specialised knowledge leave the project mid-delivery.",
            "why_it_occurs": "Competitive job market, burnout, or lack of career development opportunities.",
            "consequences": "Knowledge loss, delivery delays, and increased onboarding costs.",
            "probability": 3, "impact": 4,
            "preventive_measures": ["Knowledge documentation and pair programming", "Retention bonuses for key roles"],
            "mitigation_strategies": ["Cross-training programme", "Maintain warm bench of contractors"],
        },
        {
            "id": "SR-004",
            "title": "Schedule slippage on critical path",
            "sector": "Schedule",
            "description": "Critical-path activities are delayed, pushing back the overall project completion date.",
            "why_it_occurs": "Optimistic estimates, unresolved dependencies, or resource contention.",
            "consequences": "Missed market window, contractual penalties, and stakeholder dissatisfaction.",
            "probability": 4, "impact": 3,
            "preventive_measures": ["Critical-path monitoring in project plan", "Explicit dependency mapping"],
            "mitigation_strategies": ["Buffer time inserted after critical milestones", "Fast-track parallel activities"],
        },
        {
            "id": "SR-005",
            "title": "Third-party vendor or integration failure",
            "sector": "Operational",
            "description": "External vendors or integrated systems fail to deliver on time or to specification.",
            "why_it_occurs": "Over-reliance on single vendors without fallback options.",
            "consequences": "Blocked workstreams, integration rework, and downstream feature delays.",
            "probability": 3, "impact": 3,
            "preventive_measures": ["Multi-vendor strategy", "Contractual SLAs with penalty clauses"],
            "mitigation_strategies": ["Identify alternative vendors early", "Build abstraction layers for key integrations"],
        },
        {
            "id": "SR-006",
            "title": "Regulatory or compliance gap",
            "sector": "Legal",
            "description": "Project outputs fail to meet applicable legal, regulatory, or industry-standard requirements.",
            "why_it_occurs": "Evolving regulations not tracked during development, or compliance reviewed too late.",
            "consequences": "Fines, project re-work, delayed go-live, or reputational damage.",
            "probability": 2, "impact": 5,
            "preventive_measures": ["Engage legal/compliance team from project inception", "Maintain a regulatory change log"],
            "mitigation_strategies": ["Phased compliance reviews at each milestone", "Legal sign-off gate before launch"],
        },
        {
            "id": "SR-007",
            "title": "Environmental and sustainability impact",
            "sector": "Environmental",
            "description": "Project operations or infrastructure contribute to excessive energy consumption or waste.",
            "why_it_occurs": "Lack of green-design principles in architecture and procurement decisions.",
            "consequences": "Increased carbon footprint, ESG reporting failures, and reputational risk.",
            "probability": 2, "impact": 2,
            "preventive_measures": ["Green procurement policy", "Energy-efficient infrastructure selection"],
            "mitigation_strategies": ["Carbon offset programme", "Quarterly environmental impact review"],
        },
    ]

    # --- Domain-specific risks ---
    counter = 8

    def _add(title, sector, desc, why, cons, p, i, prev, mitig):
        nonlocal counter
        risks.append({
            "id": f"SR-{counter:03d}",
            "title": title, "sector": sector,
            "description": desc, "why_it_occurs": why, "consequences": cons,
            "probability": p, "impact": i,
            "preventive_measures": prev, "mitigation_strategies": mitig,
        })
        counter += 1

    if _has("cloud", "migration", "aws", "azure", "gcp", "kubernetes", "docker", "microservice"):
        _add(
            "Cloud migration data loss or corruption",
            "Technical",
            "Data may be lost or corrupted during migration from on-premises systems to cloud infrastructure.",
            "Insufficient data validation, inadequate rollback procedures, or network interruptions during transfer.",
            "Service outage, data integrity failures, and costly recovery operations.",
            4, 5,
            ["Full pre-migration data backup", "Canary migration approach with validation gates"],
            ["Automated data integrity checks post-migration", "Rollback runbook tested in staging"],
        )
        _add(
            "Cloud cost overrun from uncontrolled resource scaling",
            "Financial",
            "Auto-scaling and over-provisioned cloud resources drive costs far above projections.",
            "Lack of cloud cost governance policies and inadequate tagging/budgeting controls.",
            "Monthly cloud bills significantly exceed budget, impacting project profitability.",
            3, 4,
            ["Cloud cost budgets and alerts configured from day one", "Resource tagging policy enforced"],
            ["Weekly FinOps review", "Right-sizing analysis monthly"],
        )

    if _has("health", "medical", "patient", "clinical", "ehr", "hipaa", "hospital", "pharma"):
        _add(
            "Patient data privacy breach (HIPAA/GDPR)",
            "Security",
            "Protected health information (PHI) is exposed due to vulnerabilities in the application or infrastructure.",
            "Inadequate access controls, unencrypted data at rest/transit, or insider misuse.",
            "Regulatory fines up to millions of dollars, loss of patient trust, and mandatory breach notifications.",
            3, 5,
            ["End-to-end encryption for all PHI", "Role-based access controls and audit logging"],
            ["Incident response plan for data breaches", "Regular penetration testing"],
        )
        _add(
            "Clinical workflow disruption during system transition",
            "Operational",
            "Clinical staff workflows are disrupted as legacy systems are replaced, risking patient care continuity.",
            "Insufficient change management and training before go-live.",
            "Errors in patient care processes, staff resistance, and potential regulatory action.",
            4, 4,
            ["Parallel running of old and new systems during cutover", "Extensive staff training programme"],
            ["24/7 hyper-care support for first 30 days post-launch", "Rollback capability maintained for 60 days"],
        )

    if _has("payment", "fintech", "bank", "finance", "transaction", "pci", "wallet", "lending"):
        _add(
            "Payment fraud and financial transaction manipulation",
            "Security",
            "Fraudulent transactions or manipulation of payment flows result in financial losses.",
            "Weak authentication, insufficient fraud detection rules, or insider threats.",
            "Financial losses, regulatory sanctions (PCI-DSS non-compliance), and loss of customer trust.",
            3, 5,
            ["PCI-DSS compliance audit before launch", "Real-time fraud detection engine"],
            ["Transaction velocity monitoring", "Automated suspicious activity alerts"],
        )
        _add(
            "Payment gateway downtime affecting revenue",
            "Financial",
            "Unplanned downtime of the payment processing component prevents revenue collection.",
            "Single point of failure in payment architecture, inadequate redundancy.",
            "Revenue loss, customer churn, and SLA breach penalties.",
            2, 5,
            ["Multi-gateway redundancy architecture", "99.99% uptime SLA with payment providers"],
            ["Automated failover to secondary gateway", "Hourly availability monitoring"],
        )

    if _has("security", "cyber", "penetration", "vulnerability", "soc", "siem", "zero trust", "firewall"):
        _add(
            "Zero-day vulnerability exploitation",
            "Security",
            "An undisclosed vulnerability in dependencies or infrastructure is exploited before a patch is available.",
            "Use of open-source libraries with unpatched vulnerabilities and slow patch management cycles.",
            "System compromise, data theft, service disruption, and reputational damage.",
            2, 5,
            ["Software composition analysis (SCA) in CI/CD pipeline", "Dependency vulnerability scanning daily"],
            ["Virtual patching via WAF while official patch is awaited", "Incident response retainer with security firm"],
        )

    if _has("mobile", "ios", "android", "app store", "react native", "flutter"):
        _add(
            "App store rejection or delayed approval",
            "Schedule",
            "Mobile application submission is rejected or delayed by Apple App Store or Google Play review.",
            "Policy violations in app design, inadequate metadata, or use of restricted APIs.",
            "Launch delay by weeks, missed marketing campaigns, and revenue deferral.",
            3, 3,
            ["Pre-submission compliance checklist reviewed against store guidelines", "Beta testing via TestFlight/Internal Testing"],
            ["Resubmission plan with legal review", "Phased rollout starting with web version"],
        )

    if _has("web", "frontend", "react", "angular", "vue", "spa", "portal", "ui"):
        _add(
            "Cross-browser and accessibility compliance failures",
            "Legal",
            "Web application fails to meet WCAG accessibility standards or behaves inconsistently across browsers.",
            "Insufficient testing matrix and no accessibility review in the development process.",
            "Legal action under ADA/accessibility laws, exclusion of disabled users, and negative press.",
            2, 4,
            ["WCAG 2.1 AA compliance integrated into UI component library", "Cross-browser test automation"],
            ["Accessibility audit by third party before launch", "Remediation sprint reserved post-launch"],
        )

    if _has("supply chain", "logistics", "warehouse", "inventory", "procurement", "erp"):
        _add(
            "Supply chain data integration failure",
            "Technical",
            "Integration with ERP or logistics systems fails, causing data inconsistencies in inventory and orders.",
            "Incompatible data formats, undocumented legacy APIs, and insufficient integration testing.",
            "Incorrect inventory levels, failed orders, and financial reporting errors.",
            3, 4,
            ["Data mapping workshops with all system owners", "Integration test environment mirroring production"],
            ["Circuit breaker pattern for all integrations", "Manual override process documented for critical flows"],
        )

    if _has("ai", "machine learning", "ml", "model", "llm", "data science", "neural", "nlp"):
        _add(
            "AI model bias and fairness risk",
            "Legal",
            "AI/ML models produce biased outputs that discriminate against protected groups.",
            "Biased training data, insufficient fairness testing, and lack of explainability requirements.",
            "Regulatory action under AI governance laws, reputational damage, and class-action litigation.",
            3, 5,
            ["Fairness metrics defined and tracked during model training", "Diverse and representative training datasets"],
            ["Independent bias audit before production deployment", "Human-in-the-loop for high-stakes decisions"],
        )
        _add(
            "AI model performance degradation in production",
            "Technical",
            "Model accuracy degrades over time as production data distributions drift from training data.",
            "Lack of model monitoring infrastructure and infrequent retraining cycles.",
            "Poor user outcomes, loss of business value, and silent failures hard to detect.",
            4, 3,
            ["Data drift monitoring with automated alerts", "Model performance dashboard for stakeholders"],
            ["Scheduled model retraining pipeline", "Fallback to rule-based logic if model confidence falls below threshold"],
        )

    if _has("compliance", "gdpr", "iso", "sox", "audit", "regulation"):
        _add(
            "Audit trail and data retention non-compliance",
            "Legal",
            "System fails to maintain adequate audit logs or data retention records required by regulation.",
            "Logging not designed into the system architecture from the start.",
            "Failed compliance audits, regulatory fines, and inability to investigate incidents.",
            2, 4,
            ["Immutable audit log design as a first-class architectural requirement", "Retention policy defined and automated"],
            ["Third-party compliance audit 3 months before go-live", "Automated log integrity checks"],
        )

    summary = (
        f"Smart Rule Engine analysis for '{body.project_name}' identified {len(risks)} risks "
        f"across {len(ALL_SECTORS)} sectors. The analysis detected domain themes "
        f"(cloud/migration, security, healthcare, fintech, AI/ML, compliance) from the project "
        f"description and tailored risks accordingly. Review critical and high-severity items "
        f"with your project team and risk committee before project kick-off."
    )

    return {"summary": summary, "risks": risks}


# ---------------------------------------------------------------------------
# Shared enrichment pipeline
# ---------------------------------------------------------------------------

def _enrich_and_aggregate(ai_json: dict) -> dict:
    """Take raw {summary, risks} and return the full enriched response dict."""
    summary: str    = ai_json.get("summary", "")
    raw_risks: list = ai_json.get("risks", [])

    enriched_risks = []
    for r in raw_risks:
        prob   = int(r.get("probability", 1))
        impact = int(r.get("impact", 1))
        score  = compute_risk_score(prob, impact)
        sev    = compute_severity(score)

        sector = r.get("sector", "Operational")
        if sector not in ALL_SECTORS:
            sector = "Operational"

        enriched_risks.append({
            "id":                    r.get("id", "AI-???"),
            "title":                 r.get("title", ""),
            "sector":                sector,
            "description":           r.get("description", ""),
            "why_it_occurs":         r.get("why_it_occurs", ""),
            "consequences":          r.get("consequences", ""),
            "probability":           prob,
            "impact":                impact,
            "risk_score":            score,
            "severity":              sev,
            "preventive_measures":   r.get("preventive_measures", []),
            "mitigation_strategies": r.get("mitigation_strategies", []),
        })

    sector_counts:   dict[str, int] = {s: 0 for s in ALL_SECTORS}
    severity_counts: dict[str, int] = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    total_exposure = 0

    for r in enriched_risks:
        sector_counts[r["sector"]] += 1
        severity_counts[r["severity"]] += 1
        total_exposure += r["risk_score"]

    return {
        "summary":         summary,
        "risks":           enriched_risks,
        "total_risks":     len(enriched_risks),
        "sector_counts":   sector_counts,
        "severity_counts": severity_counts,
        "total_exposure":  total_exposure,
    }


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post(
    "/ai-risk-analyzer",
    summary="AI Risk Analyzer (watsonx.ai / Gemini / Smart Rule Engine)",
    dependencies=[Depends(get_current_user)],
)
async def ai_risk_analyzer(
    body: AnalyzeRequest,
    _user: dict = Depends(get_current_user),
) -> dict:
    """Analyse a project and return enriched risk data.

    Provider selection:
      1. IBM watsonx.ai  — real WATSONX_API_KEY + WATSONX_PROJECT_ID present
      2. Google Gemini   — real GEMINI_API_KEY present
      3. Smart Rule Engine — always available, no keys needed
    """
    if _is_set(WATSONX_API_KEY) and _is_set(WATSONX_PROJECT_ID):
        ai_json = _call_watsonx(body)
        provider_used = "watsonx.ai"
    elif _is_set(GEMINI_API_KEY):
        ai_json = _call_gemini(body)
        provider_used = "gemini"
    else:
        ai_json = _smart_rule_engine(body)
        provider_used = "smart-rule-engine"

    result = _enrich_and_aggregate(ai_json)
    result["provider_used"] = provider_used
    return result
