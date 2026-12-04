"""
app/analytics/predictor.py
--------------------------
Risk Prediction Engine for PRMAMS.

Trains and compares a Decision Tree Classifier and a Random Forest Classifier
to predict whether a risk will escalate to High or Critical severity.

Target leakage prevention
--------------------------
The models deliberately do NOT receive probability or impact as features.
Those two values directly determine risk_score and severity via the formula
risk_score = probability * impact, so including them would let the model
trivially memorise the answer rather than learning anything useful.
Instead, only contextual/project-level attributes are used as features:
category, department, project priority, project budget, project status,
timeline span in days, and whether the risk has at least one active mitigation.

Adequacy guard
--------------
Scikit-learn models need enough data to generalise.  We require a minimum of
MIN_SAMPLES rows AND at least 2 distinct target classes (otherwise every
prediction would be trivially correct and meaningless).  When either condition
is not met the function returns  ml_available=False  with a plain-language
explanation rather than raising an exception or producing junk results.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from app.db.database import get_connection

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MIN_SAMPLES = 30          # Minimum rows required for ML
TARGET_HIGH_CRITICAL = {"High", "Critical"}  # Positive class

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _clean(v: Any) -> Any:
    """Return None for NaN / Inf floats so JSON serialisation never fails."""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _load_feature_dataframe(conn) -> pd.DataFrame:
    """Join risks with projects and mitigations to build the feature matrix.

    Returns a DataFrame with columns:
        risk_id, severity, category, department, priority, budget,
        project_status, timeline_days, has_active_mitigation
    """
    risks = pd.read_sql_query(
        """
        SELECT
            r.risk_id,
            r.project_id,
            r.category,
            r.severity,
            r.identification_date,
            r.expected_occurrence_date
        FROM risks r
        """,
        conn,
    )

    projects = pd.read_sql_query(
        """
        SELECT
            project_id,
            department,
            priority,
            budget,
            status AS project_status,
            start_date,
            expected_completion_date
        FROM projects
        """,
        conn,
    )

    mitigations = pd.read_sql_query(
        """
        SELECT
            risk_id,
            COUNT(*) AS mit_count,
            SUM(CASE WHEN status IN ('Pending','In Progress') THEN 1 ELSE 0 END) AS active_count
        FROM mitigations
        GROUP BY risk_id
        """,
        conn,
    )

    # Merge
    df = risks.merge(projects, on="project_id", how="left")
    df = df.merge(mitigations, on="risk_id", how="left")

    # Timeline span: days from start_date to expected_completion_date
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce")
    df["expected_completion_date"] = pd.to_datetime(
        df["expected_completion_date"], errors="coerce"
    )
    df["timeline_days"] = (
        df["expected_completion_date"] - df["start_date"]
    ).dt.days.fillna(0).clip(lower=0).astype(float)

    # Has active mitigation
    df["has_active_mitigation"] = (df["active_count"].fillna(0) > 0).astype(int)

    # Budget: fill missing with median
    median_budget = df["budget"].median()
    df["budget"] = df["budget"].fillna(median_budget if not math.isnan(float(median_budget)) else 0.0)

    return df[[
        "risk_id", "severity", "category", "department",
        "priority", "budget", "project_status",
        "timeline_days", "has_active_mitigation",
    ]]


def _encode_features(df: pd.DataFrame):
    """One-hot-encode categorical columns; return X (ndarray) and feature names."""
    categorical_cols = ["category", "department", "priority", "project_status"]
    numeric_cols = ["budget", "timeline_days", "has_active_mitigation"]

    # One-hot encode
    encoded = pd.get_dummies(df[categorical_cols], drop_first=False)
    numeric = df[numeric_cols].astype(float).fillna(0.0)

    X = pd.concat([numeric, encoded], axis=1)
    return X.values, X.columns.tolist()


def _build_target(df: pd.DataFrame) -> np.ndarray:
    """Return binary target: 1 if severity is High or Critical, 0 otherwise."""
    return (df["severity"].isin(TARGET_HIGH_CRITICAL)).astype(int).values


# ---------------------------------------------------------------------------
# Trend Analysis
# ---------------------------------------------------------------------------

def _compute_trend(conn) -> dict:
    """Compute portfolio average risk score trajectory from risk_history.

    Returns direction ('increasing' | 'decreasing' | 'stable' | 'insufficient_data'),
    slope, and monthly averages.
    """
    history = pd.read_sql_query(
        "SELECT recorded_date, risk_score FROM risk_history ORDER BY recorded_date",
        conn,
    )
    if len(history) < 2:
        return {
            "direction": "insufficient_data",
            "slope": None,
            "monthly_averages": [],
            "data_points": len(history),
        }

    history["recorded_date"] = pd.to_datetime(history["recorded_date"], errors="coerce")
    history = history.dropna(subset=["recorded_date"])

    monthly = (
        history.groupby(history["recorded_date"].dt.strftime("%Y-%m"))["risk_score"]
        .mean()
        .reset_index()
    )
    monthly.columns = ["month", "avg_score"]
    monthly = monthly.sort_values("month")

    if len(monthly) < 2:
        return {
            "direction": "insufficient_data",
            "slope": None,
            "monthly_averages": monthly.to_dict("records"),
            "data_points": len(history),
        }

    # Linear regression via numpy polyfit
    x = np.arange(len(monthly), dtype=float)
    y = monthly["avg_score"].values.astype(float)
    slope, _ = np.polyfit(x, y, 1)
    slope = _clean(round(float(slope), 4))

    if slope is None or abs(slope) < 0.05:
        direction = "stable"
    elif slope > 0:
        direction = "increasing"
    else:
        direction = "decreasing"

    return {
        "direction": direction,
        "slope": slope,
        "monthly_averages": [
            {"month": row["month"], "avg_score": _clean(round(float(row["avg_score"]), 2))}
            for _, row in monthly.iterrows()
        ],
        "data_points": len(history),
    }


# ---------------------------------------------------------------------------
# Main prediction function
# ---------------------------------------------------------------------------

def get_risk_predictions(conn=None) -> dict:
    """Train Decision Tree + Random Forest classifiers and return predictions.

    Returns a JSON-safe dict with:
    - ml_available (bool)
    - explanation (str, only when ml_available=False)
    - model_comparison (DT vs RF metrics)
    - feature_importances (top 10)
    - top_predicted_high_risk (risks most likely to escalate, with probabilities)
    - trend_analysis
    - input_features_summary
    - model_selection_rationale
    - limitations
    """
    # Import here so the module loads even if scikit-learn is absent
    try:
        from sklearn.tree import DecisionTreeClassifier
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.model_selection import train_test_split
        from sklearn.metrics import accuracy_score, f1_score
        from sklearn.preprocessing import label_binarize
    except ImportError:
        return {
            "ml_available": False,
            "explanation": "scikit-learn is not installed. Install it with: pip install scikit-learn",
        }

    _own = conn is None
    if _own:
        conn = get_connection()

    try:
        df = _load_feature_dataframe(conn)
        trend = _compute_trend(conn)
    finally:
        if _own:
            conn.close()

    n_rows = len(df)
    n_classes = df["severity"].isin(TARGET_HIGH_CRITICAL).value_counts().shape[0]

    # --- Adequacy guard ---
    if n_rows < MIN_SAMPLES:
        return {
            "ml_available": False,
            "explanation": (
                f"Insufficient data for ML: {n_rows} risks found, "
                f"but at least {MIN_SAMPLES} are required to train a reliable model. "
                f"Add more risks to the database and retry."
            ),
            "data_summary": {"total_risks": n_rows, "min_required": MIN_SAMPLES},
            "trend_analysis": trend,
        }

    target_values = (df["severity"].isin(TARGET_HIGH_CRITICAL)).astype(int)
    if target_values.nunique() < 2:
        return {
            "ml_available": False,
            "explanation": (
                "All risks belong to the same severity class. "
                "At least 2 target classes (Low/Medium vs High/Critical) are required for classification."
            ),
            "data_summary": {
                "total_risks": n_rows,
                "severity_distribution": df["severity"].value_counts().to_dict(),
            },
            "trend_analysis": trend,
        }

    # --- Feature engineering ---
    X, feature_names = _encode_features(df)
    y = _build_target(df)

    # Train/test split (80/20), stratified
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    # --- Train Decision Tree ---
    dt = DecisionTreeClassifier(max_depth=5, random_state=42)
    dt.fit(X_train, y_train)
    y_pred_dt = dt.predict(X_test)
    dt_acc = _clean(round(float(accuracy_score(y_test, y_pred_dt)), 4))
    dt_f1 = _clean(round(float(f1_score(y_test, y_pred_dt, average="weighted", zero_division=0)), 4))

    # --- Train Random Forest ---
    rf = RandomForestClassifier(
        n_estimators=50, max_depth=5, random_state=42, n_jobs=-1
    )
    rf.fit(X_train, y_train)
    y_pred_rf = rf.predict(X_test)
    rf_acc = _clean(round(float(accuracy_score(y_test, y_pred_rf)), 4))
    rf_f1 = _clean(round(float(f1_score(y_test, y_pred_rf, average="weighted", zero_division=0)), 4))

    # --- Model selection: pick higher weighted F1 ---
    if (rf_f1 or 0) >= (dt_f1 or 0):
        best_model = rf
        best_name = "Random Forest"
        rationale = (
            "Random Forest was selected as the primary model because it achieved equal or higher "
            "weighted F1 score than the Decision Tree. Random Forest aggregates multiple trees "
            "(ensemble learning) which reduces overfitting and improves generalisation on small datasets."
        )
    else:
        best_model = dt
        best_name = "Decision Tree"
        rationale = (
            "Decision Tree was selected as the primary model because it achieved a higher "
            "weighted F1 score than Random Forest in this evaluation. This can occur when the "
            "dataset is small and a single interpretable tree generalises better."
        )

    # --- Feature importances (top 10) ---
    importances = best_model.feature_importances_
    fi_pairs = sorted(
        zip(feature_names, importances.tolist()), key=lambda t: t[1], reverse=True
    )[:10]
    feature_importances = [
        {"feature": name, "importance": _clean(round(float(imp), 4))}
        for name, imp in fi_pairs
    ]

    # --- Top predicted high-risk items ---
    if hasattr(best_model, "predict_proba"):
        proba_all = best_model.predict_proba(X)
        # Column index for positive class (1 = High/Critical)
        pos_idx = list(best_model.classes_).index(1) if 1 in best_model.classes_ else -1
        if pos_idx >= 0:
            df = df.copy()
            df["escalation_probability"] = proba_all[:, pos_idx]
        else:
            df["escalation_probability"] = 0.0
    else:
        df["escalation_probability"] = best_model.predict(X).astype(float)

    top_risks_df = df.nlargest(10, "escalation_probability")
    top_predicted_high_risk = [
        {
            "risk_id": row["risk_id"],
            "current_severity": row["severity"],
            "escalation_probability": _clean(round(float(row["escalation_probability"]), 4)),
            "category": row["category"],
            "department": row["department"],
        }
        for _, row in top_risks_df.iterrows()
    ]

    # --- Input features summary ---
    sev_dist = df["severity"].value_counts().to_dict()
    cat_dist = df["category"].value_counts().to_dict()
    input_features_summary = {
        "total_risks": n_rows,
        "features_used": [
            "category", "department", "priority", "project_status",
            "budget", "timeline_days", "has_active_mitigation",
        ],
        "features_excluded_reason": (
            "probability and impact were excluded because they directly compute "
            "risk_score = probability × impact, which in turn determines severity. "
            "Including them would cause target leakage — the model would memorise "
            "the formula rather than learning meaningful patterns."
        ),
        "severity_distribution": {k: int(v) for k, v in sev_dist.items()},
        "category_distribution": {k: int(v) for k, v in cat_dist.items()},
        "train_size": len(X_train),
        "test_size": len(X_test),
    }

    # --- Limitations ---
    limitations = [
        f"Dataset size is {n_rows} risks — predictions are more reliable with 100+ records.",
        "Models are retrained on every request; there is no model persistence layer yet.",
        "max_depth=5 is applied to both models to limit overfitting on small datasets.",
        "No temporal cross-validation is used; the train/test split is random.",
        (
            "If the database was seeded with synthetic data, the patterns learned may not "
            "reflect real-world risk dynamics — treat predictions as indicative only."
        ),
        "Class imbalance (many Low/Medium vs few High/Critical) may bias the model toward the majority class.",
    ]

    return {
        "ml_available": True,
        "model_comparison": {
            "decision_tree": {
                "accuracy": dt_acc,
                "weighted_f1": dt_f1,
                "train_size": len(X_train),
                "test_size": len(X_test),
            },
            "random_forest": {
                "accuracy": rf_acc,
                "weighted_f1": rf_f1,
                "train_size": len(X_train),
                "test_size": len(X_test),
            },
            "best_model": best_name,
        },
        "feature_importances": feature_importances,
        "top_predicted_high_risk": top_predicted_high_risk,
        "trend_analysis": trend,
        "model_selection_rationale": rationale,
        "input_features_summary": input_features_summary,
        "limitations": limitations,
    }
