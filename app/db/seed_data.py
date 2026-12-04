"""
app/db/seed_data.py
-------------------
Reproducible synthetic-data generator for PRMAMS.

Call ``seed_database()`` once to populate all five tables with realistic
enterprise records.  Re-running with ``force=False`` (default) is a no-op
if data already exists.  Pass ``force=True`` to wipe and re-seed.

Fixed seed: 42  — all random choices are deterministic.
"""

import json
import random
from datetime import date, timedelta

import numpy as np

from app.db.database import compute_risk_score, compute_severity, get_connection
from app.db.schema import create_all_tables
from app.auth import hash_password

# ── Reproducible RNG ────────────────────────────────────────────────────────
random.seed(42)
rng = np.random.default_rng(42)

# ── Lookup tables ───────────────────────────────────────────────────────────
DEPARTMENTS = [
    "Information Technology",
    "Finance & Accounting",
    "Human Resources",
    "Operations & Supply Chain",
    "Legal & Compliance",
    "Research & Development",
    "Marketing & Communications",
    "Infrastructure & Facilities",
]

PROJECT_MANAGERS = [
    "Alexandra Reed", "Benjamin Torres", "Chloe Patel", "Daniel Kim",
    "Elena Vasquez", "Franklin Osei", "Grace Huang", "Henry Müller",
    "Isabelle Fontaine", "James Okonkwo", "Karen Lindström", "Lucas Ferreira",
    "Mia Johansson", "Nathan Adeyemi", "Olivia Chen", "Patrick Sullivan",
    "Quinn Ramirez", "Rachel Nkosi", "Samuel Bergman", "Tanya Ivanova",
]

PROJECT_STATUSES = ["Planning", "Active", "On Hold", "Completed", "At Risk"]
PROJECT_PRIORITIES = ["Low", "Medium", "High", "Critical"]

RISK_CATEGORIES = [
    "Financial", "Technical", "Operational", "Resource",
    "Schedule", "Security", "Environmental", "Compliance",
]

RISK_STATUSES = ["Open", "Monitoring", "Mitigated", "Closed", "Escalated"]
MITIGATION_STATUSES = ["Pending", "In Progress", "Completed", "Overdue"]

RISK_OWNERS = [
    "Ahmed Al-Farsi", "Beatrice Lombardi", "Carlos Mendez", "Diana Osei",
    "Emeka Nwosu", "Fatima Hassan", "George Papadopoulos", "Hannah Yeboah",
    "Ivan Petrov", "Julia Larsson", "Kevin O'Brien", "Leila Nazari",
    "Marcus Steele", "Nadia Bouchard", "Omar Khalid", "Priya Sharma",
    "Rohan Desai", "Sophie Dumont", "Tariq Al-Rashid", "Uma Krishnamurthy",
]

STAFF = [
    "Alex Johnson", "Bailey Smith", "Cameron Williams", "Drew Brown",
    "Emery Davis", "Finley Wilson", "Harper Moore", "Indira Taylor",
    "Jordan Anderson", "Kennedy Thomas", "Logan Jackson", "Morgan White",
    "Noah Harris", "Olivia Martin", "Parker Thompson", "Quinn Garcia",
    "Riley Martinez", "Sage Robinson", "Taylor Clark", "Ursula Lewis",
]

# ── Project catalogue (40 entries) ──────────────────────────────────────────
# (name, description, department, budget_range, duration_days_range, status_weight_index)
_PROJECT_TEMPLATES = [
    ("ERP System Modernisation",
     "Full migration from SAP legacy suite to cloud-native ERP platform.",
     "Information Technology", (800_000, 2_500_000), (365, 730), 1),
    ("Cloud Infrastructure Migration",
     "Lift-and-shift of on-premises data-centre workloads to AWS.",
     "Information Technology", (400_000, 1_200_000), (180, 400), 1),
    ("Cybersecurity Posture Assessment",
     "Independent red-team audit and remediation roadmap.",
     "Information Technology", (150_000, 500_000), (90, 180), 2),
    ("Zero-Trust Network Architecture",
     "Design and implement zero-trust segmentation across all business units.",
     "Information Technology", (600_000, 1_800_000), (270, 540), 1),
    ("Data Governance Framework",
     "Establish enterprise data catalogue, lineage tracking, and stewardship policies.",
     "Information Technology", (200_000, 700_000), (180, 365), 2),
    ("Annual Budget Reforecast",
     "Q3 reforecast incorporating macro-economic headwinds and capex revisions.",
     "Finance & Accounting", (50_000, 180_000), (60, 120), 3),
    ("IFRS 17 Compliance Implementation",
     "Re-architect financial reporting pipeline to meet IFRS 17 insurance contracts standard.",
     "Finance & Accounting", (1_000_000, 3_500_000), (540, 900), 1),
    ("Accounts Payable Automation",
     "Deploy AI-driven invoice processing to reduce manual touchpoints by 80%.",
     "Finance & Accounting", (250_000, 800_000), (180, 365), 2),
    ("Tax Digitalisation Programme",
     "Implement Making Tax Digital for VAT and corporate tax across all entities.",
     "Finance & Accounting", (300_000, 950_000), (270, 540), 1),
    ("Treasury Management System Upgrade",
     "Upgrade TMS to support real-time cash-pooling and multi-currency hedging.",
     "Finance & Accounting", (450_000, 1_100_000), (180, 400), 4),
    ("Global Talent Acquisition Platform",
     "Roll out AI-assisted recruitment platform across 12 countries.",
     "Human Resources", (200_000, 650_000), (180, 365), 1),
    ("Employee Wellbeing Initiative",
     "Design and launch mental-health support and flexible-working policy suite.",
     "Human Resources", (80_000, 250_000), (90, 270), 3),
    ("HR Core System Replacement",
     "Replace legacy HRIS with Workday across all business units.",
     "Human Resources", (900_000, 2_800_000), (540, 900), 4),
    ("Diversity & Inclusion Metrics Dashboard",
     "Build real-time D&I analytics reporting for executive leadership.",
     "Human Resources", (60_000, 200_000), (90, 180), 2),
    ("Performance Management Redesign",
     "Transition from annual appraisals to continuous feedback-loop model.",
     "Human Resources", (100_000, 350_000), (180, 365), 1),
    ("Supply Chain Resilience Programme",
     "Diversify suppliers and build 90-day buffer stock for critical components.",
     "Operations & Supply Chain", (500_000, 1_500_000), (270, 540), 1),
    ("Warehouse Automation Phase II",
     "Deploy autonomous mobile robots in distribution centres 4–7.",
     "Operations & Supply Chain", (1_200_000, 4_000_000), (365, 730), 4),
    ("Demand Forecasting AI Engine",
     "Build ML-driven demand signals to reduce excess inventory by 25%.",
     "Operations & Supply Chain", (350_000, 900_000), (180, 400), 1),
    ("Supplier Portal Modernisation",
     "Replace EDI-based supplier portal with real-time REST API integration hub.",
     "Operations & Supply Chain", (280_000, 750_000), (180, 365), 2),
    ("Logistics Carbon Footprint Tracking",
     "Instrument fleet and third-party logistics for Scope 3 emissions reporting.",
     "Operations & Supply Chain", (120_000, 400_000), (180, 365), 3),
    ("GDPR Compliance Refresh",
     "Annual data-mapping review and third-party processor agreements update.",
     "Legal & Compliance", (100_000, 350_000), (90, 180), 3),
    ("Anti-Bribery & Corruption Framework",
     "Roll out updated ABC policy, training, and monitoring controls globally.",
     "Legal & Compliance", (80_000, 280_000), (120, 270), 1),
    ("Contract Lifecycle Management System",
     "Deploy CLM platform to centralise contract authoring, approval, and renewals.",
     "Legal & Compliance", (400_000, 1_100_000), (270, 540), 1),
    ("Regulatory Change Management Programme",
     "Establish horizon-scanning process for emerging financial-services regulation.",
     "Legal & Compliance", (150_000, 500_000), (180, 365), 2),
    ("Intellectual Property Portfolio Audit",
     "Catalogue and value all patents, trademarks, and trade secrets.",
     "Legal & Compliance", (90_000, 300_000), (90, 180), 3),
    ("Next-Gen Product R&D Platform",
     "Build collaborative research environment integrating lab instruments with cloud data.",
     "Research & Development", (700_000, 2_200_000), (365, 730), 1),
    ("Clinical Trial Data Integrity System",
     "Implement validated data capture and audit-trail for Phase II/III trials.",
     "Research & Development", (500_000, 1_600_000), (270, 540), 4),
    ("Open Innovation Partner Network",
     "Establish joint IP agreements and co-development sandbox with 5 universities.",
     "Research & Development", (200_000, 600_000), (180, 365), 2),
    ("Prototype Accelerator Lab Setup",
     "Fit out rapid-prototyping facility with 3D printing and PCB fabrication.",
     "Research & Development", (600_000, 1_800_000), (270, 540), 1),
    ("AI Ethics Review Board",
     "Establish governance framework and bias-testing protocols for AI products.",
     "Research & Development", (60_000, 200_000), (90, 180), 3),
    ("Brand Refresh Programme",
     "Redesign visual identity, tone of voice, and brand guidelines globally.",
     "Marketing & Communications", (250_000, 800_000), (180, 365), 3),
    ("Customer Data Platform Deployment",
     "Unify 1st-party data across digital, CRM, and offline touchpoints.",
     "Marketing & Communications", (450_000, 1_300_000), (270, 540), 1),
    ("Account-Based Marketing Campaign",
     "Execute ABM across top 50 strategic accounts in EMEA and APAC.",
     "Marketing & Communications", (120_000, 400_000), (90, 270), 2),
    ("Marketing Attribution Model",
     "Build multi-touch attribution to optimise £4M annual media spend.",
     "Marketing & Communications", (150_000, 500_000), (180, 365), 2),
    ("Social Listening & Sentiment Analytics",
     "Deploy real-time social monitoring platform for brand and product mentions.",
     "Marketing & Communications", (80_000, 250_000), (90, 180), 3),
    ("Data Centre Decommission",
     "Shut down legacy Tier-2 data centres in Manchester and Dublin.",
     "Infrastructure & Facilities", (300_000, 900_000), (270, 540), 1),
    ("Building Energy Efficiency Retrofit",
     "Install solar panels, LED lighting, and smart HVAC across 8 offices.",
     "Infrastructure & Facilities", (500_000, 1_500_000), (270, 540), 3),
    ("Disaster Recovery Site Activation",
     "Commission secondary DR site with RTO < 4 h and RPO < 1 h.",
     "Infrastructure & Facilities", (400_000, 1_200_000), (180, 365), 4),
    ("Physical Security Upgrade",
     "Replace card-access systems and deploy AI-based CCTV analytics.",
     "Infrastructure & Facilities", (200_000, 650_000), (180, 365), 1),
    ("Corporate Travel Policy Overhaul",
     "Renegotiate travel contracts and deploy self-booking tool enterprise-wide.",
     "Infrastructure & Facilities", (40_000, 150_000), (60, 120), 3),
]

# Status distribution per index (0=Planning, 1=Active, 2=On Hold, 3=Completed, 4=At Risk)
_STATUS_CHOICES = [
    [("Planning", 0.60), ("Active", 0.40)],                     # 0
    [("Active", 0.65), ("At Risk", 0.20), ("On Hold", 0.15)],   # 1
    [("On Hold", 0.60), ("At Risk", 0.40)],                      # 2
    [("Completed", 0.80), ("Active", 0.20)],                     # 3
    [("At Risk", 0.70), ("Active", 0.30)],                       # 4
]

# ── Risk templates (title, description, category) ───────────────────────────
_RISK_TEMPLATES = [
    # Financial
    ("Budget Overrun", "Project spend exceeds approved budget due to scope creep or vendor price escalation.", "Financial"),
    ("Currency Fluctuation Exposure", "Adverse FX movements increase cost of offshore resources or licences.", "Financial"),
    ("Funding Withdrawal", "Sponsor withdraws funding following executive re-prioritisation.", "Financial"),
    ("Cost Estimation Inaccuracy", "Initial cost model understated complexity leading to material variance.", "Financial"),
    ("Payment Default by Vendor", "Key supplier becomes insolvent, requiring costly emergency replacement.", "Financial"),
    # Technical
    ("Integration Failure", "New system fails to integrate with existing ERP or middleware layer.", "Technical"),
    ("Data Migration Corruption", "Records are lost or corrupted during ETL pipeline execution.", "Technical"),
    ("Technology Obsolescence", "Chosen platform reaches end-of-life before project completes.", "Technical"),
    ("Performance Bottleneck", "System cannot sustain peak load, breaching SLA thresholds.", "Technical"),
    ("API Versioning Conflict", "Breaking changes in third-party API invalidate completed integration work.", "Technical"),
    # Operational
    ("Change Management Resistance", "End-users resist adoption, reducing realised business benefits.", "Operational"),
    ("Process Re-engineering Delay", "Current-state process mapping extends beyond planned duration.", "Operational"),
    ("Vendor Delivery Failure", "Third-party supplier misses critical milestone deliverable.", "Operational"),
    ("Knowledge Transfer Gap", "Insufficient documentation causes post-go-live support failure.", "Operational"),
    ("Business Continuity Disruption", "Parallel-run period impacts live production environment stability.", "Operational"),
    # Resource
    ("Key Person Dependency", "Single SME holds critical knowledge; departure halts progress.", "Resource"),
    ("Skill Shortage", "Specialist skills unavailable in labour market within required timeframe.", "Resource"),
    ("Resource Contention", "Shared resources pulled onto higher-priority project without backfill.", "Resource"),
    ("Contractor Non-Renewal", "Preferred contractor declines contract extension, creating delivery gap.", "Resource"),
    ("Team Burnout", "Sustained over-allocation drives attrition and reduced productivity.", "Resource"),
    # Schedule
    ("Dependency Delay", "Upstream deliverable slippage cascades into critical path activities.", "Schedule"),
    ("Regulatory Approval Lag", "Mandatory regulatory sign-off takes longer than planned.", "Schedule"),
    ("Scope Creep", "Undocumented change requests inflate schedule beyond baseline.", "Schedule"),
    ("Testing Phase Overrun", "Defect density in UAT exceeds tolerance, extending testing cycle.", "Schedule"),
    ("Late Infrastructure Provisioning", "Cloud or hardware environment not ready when development completes.", "Schedule"),
    # Security
    ("Ransomware Attack", "Malicious encryption of project artefacts and environments.", "Security"),
    ("Credential Compromise", "Phishing or brute-force exposes privileged service accounts.", "Security"),
    ("Insider Threat", "Disgruntled employee exfiltrates sensitive project IP.", "Security"),
    ("Misconfigured Cloud Permissions", "Overly permissive IAM policies expose sensitive data to internet.", "Security"),
    ("Supply Chain Software Compromise", "Malicious code injected into third-party dependency package.", "Security"),
    # Environmental
    ("Extreme Weather Disruption", "Flooding or storms prevent access to key facilities or data centres.", "Environmental"),
    ("Power Grid Instability", "Utility supply interruptions cause unplanned system downtime.", "Environmental"),
    ("Pandemic-Driven Workforce Reduction", "Public-health event reduces on-site team capacity materially.", "Environmental"),
    ("Natural Disaster Impact on Vendor", "Supplier's production facility destroyed by earthquake or fire.", "Environmental"),
    ("Regulatory Environmental Mandate", "New emissions legislation forces unplanned redesign of infrastructure.", "Environmental"),
    # Compliance
    ("Data Privacy Violation", "Personal data processed without lawful basis under GDPR/CCPA.", "Compliance"),
    ("Audit Finding – Material Weakness", "External auditor identifies control failure requiring urgent remediation.", "Compliance"),
    ("Licence Non-Compliance", "Software deployment exceeds contracted licence entitlements.", "Compliance"),
    ("Export Control Breach", "Technology or data transferred to restricted jurisdiction without authorisation.", "Compliance"),
    ("AML Regulatory Action", "Anti-money-laundering surveillance gap triggers regulatory investigation.", "Compliance"),
]

# ── Mitigation templates ─────────────────────────────────────────────────────
_MIT_TEMPLATES = [
    ("Engage contingency budget reserve", "Activate 10% contingency fund and re-baseline cost forecast with PMO approval."),
    ("Conduct root-cause analysis workshop", "Facilitated session with key stakeholders to identify and document contributing factors."),
    ("Escalate to Steering Committee", "Formally log issue and present remediation options at next governance meeting."),
    ("Deploy additional technical resources", "On-board two senior engineers from staff augmentation partner."),
    ("Implement automated regression testing", "Configure CI pipeline to execute full regression suite on every commit."),
    ("Enhance data backup and recovery", "Move to hourly incremental backups with off-site replication and quarterly DR tests."),
    ("Renegotiate vendor SLA", "Engage procurement to enforce penalty clauses and agree revised delivery schedule."),
    ("Conduct security penetration test", "Commission independent red-team assessment of affected system components."),
    ("Develop knowledge-transfer plan", "Shadow programme for three weeks followed by written runbook sign-off."),
    ("Revise project schedule baseline", "Re-plan critical path with buffer analysis and updated resource levelling."),
    ("Implement change-management programme", "Stakeholder engagement plan, comms calendar, and super-user training cohorts."),
    ("Apply for regulatory pre-approval", "Submit pre-consultation request to regulator to confirm compliance approach."),
    ("Activate business continuity plan", "Invoke BCP procedures including failover to secondary site and remote working."),
    ("Recruit specialist contractor", "Issue urgent procurement to approved vendor panel for niche skill set."),
    ("Rotate and vault service credentials", "Replace all shared secrets with certificate-based auth and store in Vault."),
    ("Conduct privacy impact assessment", "DPIA with DPO sign-off before processing commences."),
    ("Establish dual-sourcing for critical components", "Qualify secondary supplier and place split purchase order."),
    ("Implement cloud security controls", "Apply CIS Benchmark hardening, enable GuardDuty, and enforce MFA."),
    ("Extend sprint capacity with overtime authorisation", "Approve time-bound overtime budget to recover schedule float."),
    ("Update project risk register in JIRA", "Formalise risk log entries, assign owners, and schedule fortnightly reviews."),
]


# ── Helper utilities ─────────────────────────────────────────────────────────

def _fmt_project_id(n: int) -> str:
    return f"PRJ-{n:03d}"

def _fmt_risk_id(n: int) -> str:
    return f"RSK-{n:03d}"

def _fmt_mitigation_id(n: int) -> str:
    return f"MIT-{n:03d}"

def _rand_date(base: date, min_days: int, max_days: int) -> date:
    return base + timedelta(days=int(rng.integers(min_days, max_days + 1)))

def _past_date(base: date, min_days: int, max_days: int) -> date:
    return base - timedelta(days=int(rng.integers(min_days, max_days + 1)))


# ── Core generators ──────────────────────────────────────────────────────────

def _generate_projects(today: date) -> list[dict]:
    """Build 40 project records deterministically."""
    projects = []
    for i, (name, desc, dept, brange, drange, sw_idx) in enumerate(_PROJECT_TEMPLATES, start=1):
        pid = _fmt_project_id(i)
        start = _past_date(today, 30, 540)
        end   = start + timedelta(days=int(rng.integers(drange[0], drange[1] + 1)))
        budget = round(float(rng.integers(brange[0], brange[1])), -3)
        sw     = _STATUS_CHOICES[sw_idx]
        statuses, weights = zip(*sw)
        weights_arr = np.array(weights, dtype=float)
        weights_arr /= weights_arr.sum()
        status = str(rng.choice(list(statuses), p=weights_arr))
        priority_weights = np.array([0.20, 0.35, 0.30, 0.15])
        priority = str(rng.choice(PROJECT_PRIORITIES, p=priority_weights))
        pm = PROJECT_MANAGERS[i % len(PROJECT_MANAGERS)]
        projects.append({
            "project_id":               pid,
            "project_name":             name,
            "description":              desc,
            "department":               dept,
            "project_manager":          pm,
            "start_date":               start.isoformat(),
            "expected_completion_date": end.isoformat(),
            "budget":                   budget,
            "status":                   status,
            "priority":                 priority,
        })
    return projects


def _generate_risks(projects: list[dict], today: date) -> list[dict]:
    """Build 240 risks distributed across the 40 projects."""
    total_risks = 240
    n_projects  = len(projects)
    # Distribute risks: some projects get more risks (high-weight ones)
    base_count = total_risks // n_projects          # 6 per project
    extra_pool = total_risks - base_count * n_projects  # distribute remainder

    # Assign extra risks to the first `extra_pool` projects
    risk_counts = [base_count] * n_projects
    extra_indices = rng.choice(n_projects, size=extra_pool, replace=False)
    for idx in extra_indices:
        risk_counts[idx] += 1

    risks: list[dict] = []
    risk_num = 1
    cat_cycle = 0  # ensures all 8 categories appear

    for proj_idx, project in enumerate(projects):
        for _ in range(risk_counts[proj_idx]):
            # Cycle through categories to guarantee all 8 appear, then random
            if risk_num <= 8:
                category = RISK_CATEGORIES[(risk_num - 1) % 8]
            else:
                category = RISK_CATEGORIES[int(rng.integers(0, 8))]

            template = _RISK_TEMPLATES[int(rng.integers(0, len(_RISK_TEMPLATES)))]
            # Only use the template category if it matches, otherwise keep cycled cat
            if risk_num > 8:
                category = template[2]

            prob   = int(rng.integers(1, 6))
            impact = int(rng.integers(1, 6))
            score  = compute_risk_score(prob, impact)
            sev    = compute_severity(score)

            id_date  = _past_date(today, 10, 365)
            occ_date = _rand_date(today, 10, 365) if rng.random() > 0.2 else None

            status_weights = np.array([0.30, 0.25, 0.20, 0.15, 0.10])
            status = str(rng.choice(RISK_STATUSES, p=status_weights))
            owner  = RISK_OWNERS[int(rng.integers(0, len(RISK_OWNERS)))]

            risks.append({
                "risk_id":                 _fmt_risk_id(risk_num),
                "project_id":              project["project_id"],
                "title":                   template[0],
                "description":             template[1],
                "category":                category,
                "probability":             prob,
                "impact":                  impact,
                "risk_score":              score,
                "severity":                sev,
                "risk_owner":              owner,
                "identification_date":     id_date.isoformat(),
                "expected_occurrence_date": occ_date.isoformat() if occ_date else None,
                "status":                  status,
                "mitigation_strategy":     (
                    "Implement risk controls as outlined in the mitigation plan."
                    if status not in ("Closed",) else "Risk accepted and closed."
                ),
            })
            risk_num += 1

    return risks


def _generate_mitigations(risks: list[dict], today: date) -> list[dict]:
    """Build 130 mitigations distributed across risks, covering all 4 statuses."""
    total_mits = 130
    # Sample risks to attach mitigations to (some risks get 1 mitigation, some get 2)
    all_risk_ids = [r["risk_id"] for r in risks]
    # Shuffle deterministically
    perm = rng.permutation(len(all_risk_ids))
    shuffled_ids = [all_risk_ids[i] for i in perm]

    # Assign 2 mitigations to first 10 sampled risks, 1 to next 110
    assignments: list[str] = []
    for i, rid in enumerate(shuffled_ids):
        if len(assignments) >= total_mits:
            break
        count = 2 if i < 10 else 1
        for _ in range(count):
            if len(assignments) < total_mits:
                assignments.append(rid)

    # Guarantee all 4 statuses in the first 4 assignments
    forced_statuses = MITIGATION_STATUSES.copy()   # Pending, In Progress, Completed, Overdue
    mits: list[dict] = []
    risk_lookup = {r["risk_id"]: r for r in risks}

    for idx, rid in enumerate(assignments):
        risk = risk_lookup[rid]
        prob_orig   = risk["probability"]
        impact_orig = risk["impact"]

        # Effectiveness & residuals
        eff = int(rng.integers(10, 101))

        # Determine status
        if idx < 4:
            status = forced_statuses[idx]
        else:
            status = str(rng.choice(MITIGATION_STATUSES))

        # Determine deadline based on status
        if status == "Overdue":
            deadline = _past_date(today, 1, 90)   # past deadline
            progress = int(rng.integers(10, 80))
        elif status == "Completed":
            deadline = _past_date(today, 0, 60)
            progress = 100
        elif status == "In Progress":
            deadline = _rand_date(today, 10, 120)
            progress = int(rng.integers(20, 90))
        else:  # Pending
            deadline = _rand_date(today, 30, 180)
            progress = int(rng.integers(0, 20))

        # Reduce residuals based on effectiveness (higher eff → more reduction)
        reduction = max(0, int((eff / 100) * 2))  # 0–2 point reduction
        res_prob   = max(1, prob_orig   - reduction)
        res_impact = max(1, impact_orig - reduction)
        res_score  = compute_risk_score(res_prob, res_impact)

        template = _MIT_TEMPLATES[int(rng.integers(0, len(_MIT_TEMPLATES)))]
        assignee  = STAFF[int(rng.integers(0, len(STAFF)))]

        mits.append({
            "mitigation_id":        _fmt_mitigation_id(idx + 1),
            "risk_id":              rid,
            "action_title":         template[0],
            "assigned_to":          assignee,
            "deadline":             deadline.isoformat(),
            "progress":             progress,
            "status":               status,
            "effectiveness_score":  eff,
            "residual_probability": res_prob,
            "residual_impact":      res_impact,
            "residual_risk_score":  res_score,
            "notes": (
                f"Effectiveness estimated at {eff}%. "
                f"Residual score reduced from {risk['risk_score']} to {res_score}."
            ),
        })

    return mits


def _generate_risk_history(risks: list[dict], today: date) -> list[dict]:
    """Generate historical risk snapshots over the past 6 months."""
    history: list[dict] = []
    six_months_ago = today - timedelta(days=180)

    for risk in risks:
        # Each risk gets 2–5 historical entries
        n_entries = int(rng.integers(2, 6))
        # Spread dates evenly across the 6-month window
        for step in range(n_entries):
            days_offset = int((180 / (n_entries - 1)) * step) if n_entries > 1 else 0
            rec_date = six_months_ago + timedelta(days=days_offset)

            # Vary scores slightly around current values
            prob_hist   = max(1, min(5, risk["probability"]   + int(rng.integers(-1, 2))))
            impact_hist = max(1, min(5, risk["impact"]        + int(rng.integers(-1, 2))))
            score_hist  = compute_risk_score(prob_hist, impact_hist)
            sev_hist    = compute_severity(score_hist)

            if step == 0:
                note = "Initial risk identification and scoring."
            elif step == n_entries - 1:
                note = "Current snapshot recorded during regular review cycle."
            else:
                note = "Periodic review — score updated based on latest assessment."

            status_weights = np.array([0.30, 0.25, 0.20, 0.15, 0.10])
            hist_status = str(rng.choice(RISK_STATUSES, p=status_weights))

            history.append({
                "risk_id":      risk["risk_id"],
                "recorded_date": rec_date.isoformat(),
                "probability":  prob_hist,
                "impact":       impact_hist,
                "risk_score":   score_hist,
                "severity":     sev_hist,
                "status":       hist_status,
                "change_note":  note,
            })

    return history


# ── Database insertion helpers ───────────────────────────────────────────────

def _insert_projects(conn, projects: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO projects
           (project_id, project_name, description, department, project_manager,
            start_date, expected_completion_date, budget, status, priority)
           VALUES (:project_id, :project_name, :description, :department, :project_manager,
                   :start_date, :expected_completion_date, :budget, :status, :priority)""",
        projects,
    )


def _insert_risks(conn, risks: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO risks
           (risk_id, project_id, title, description, category,
            probability, impact, risk_score, severity,
            risk_owner, identification_date, expected_occurrence_date,
            status, mitigation_strategy)
           VALUES (:risk_id, :project_id, :title, :description, :category,
                   :probability, :impact, :risk_score, :severity,
                   :risk_owner, :identification_date, :expected_occurrence_date,
                   :status, :mitigation_strategy)""",
        risks,
    )


def _insert_mitigations(conn, mits: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO mitigations
           (mitigation_id, risk_id, action_title, assigned_to, deadline,
            progress, status, effectiveness_score,
            residual_probability, residual_impact, residual_risk_score, notes)
           VALUES (:mitigation_id, :risk_id, :action_title, :assigned_to, :deadline,
                   :progress, :status, :effectiveness_score,
                   :residual_probability, :residual_impact, :residual_risk_score, :notes)""",
        mits,
    )


def _insert_risk_history(conn, history: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO risk_history
           (risk_id, recorded_date, probability, impact, risk_score, severity, status, change_note)
           VALUES (:risk_id, :recorded_date, :probability, :impact,
                   :risk_score, :severity, :status, :change_note)""",
        history,
    )


# ── Public entry point ───────────────────────────────────────────────────────

def _seed_users() -> None:
    """Seed default admin and analyst demo accounts if the users table is empty."""
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count > 0:
            return
        conn.execute(
            """INSERT INTO users (username, full_name, email, password_hash, role)
               VALUES (?, ?, ?, ?, ?)""",
            ("admin", "System Administrator", "admin@prmams.local",
             hash_password("Admin@123"), "admin"),
        )
        conn.execute(
            """INSERT INTO users (username, full_name, email, password_hash, role)
               VALUES (?, ?, ?, ?, ?)""",
            ("analyst", "Risk Analyst", "analyst@prmams.local",
             hash_password("User@123"), "user"),
        )
        conn.commit()
    print("Demo users seeded: admin / analyst")


def seed_database(force: bool = False) -> None:
    """Populate the PRMAMS database with synthetic data.

    Parameters
    ----------
    force : bool
        If ``True``, drop all existing data and re-seed from scratch.
        If ``False`` (default), skip seeding when data already exists.
    """
    create_all_tables()

    # Always ensure demo users exist (idempotent)
    _seed_users()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT COUNT(*) FROM dataset_metadata WHERE source_type='synthetic'"
        ).fetchone()[0]

    if existing > 0 and not force:
        print("Seed data already present. Use force=True to re-seed.")
        return

    if force:
        with get_connection() as conn:
            conn.execute("DELETE FROM risk_history")
            conn.execute("DELETE FROM mitigations")
            conn.execute("DELETE FROM risks")
            conn.execute("DELETE FROM projects")
            conn.execute("DELETE FROM dataset_metadata")
            conn.commit()

    # Reset RNG to seed 42 so output is always identical
    global rng
    random.seed(42)
    rng = np.random.default_rng(42)

    today = date.today()
    projects  = _generate_projects(today)
    risks     = _generate_risks(projects, today)
    mits      = _generate_mitigations(risks, today)
    history   = _generate_risk_history(risks, today)

    record_counts = {
        "projects":     len(projects),
        "risks":        len(risks),
        "mitigations":  len(mits),
        "risk_history": len(history),
    }

    with get_connection() as conn:
        _insert_projects(conn, projects)
        _insert_risks(conn, risks)
        _insert_mitigations(conn, mits)
        _insert_risk_history(conn, history)
        conn.execute(
            """INSERT INTO dataset_metadata (source_type, label, seed, record_counts_json)
               VALUES ('synthetic', 'Synthetic Enterprise Portfolio Dataset', 42, ?)""",
            (json.dumps(record_counts),),
        )
        conn.commit()

    print(
        f"Seeding complete: {record_counts['projects']} projects, "
        f"{record_counts['risks']} risks, "
        f"{record_counts['mitigations']} mitigations, "
        f"{record_counts['risk_history']} history records."
    )


if __name__ == "__main__":
    seed_database()
