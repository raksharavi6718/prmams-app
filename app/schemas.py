"""
app/schemas.py
--------------
Pydantic v2 request / response models for PRMAMS.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Shared literals
# ---------------------------------------------------------------------------

PROJECT_STATUSES  = {"Planning", "Active", "On Hold", "Completed", "At Risk"}
PROJECT_PRIORITIES = {"Low", "Medium", "High", "Critical"}
RISK_CATEGORIES   = {
    "Financial", "Technical", "Operational", "Resource",
    "Schedule", "Security", "Environmental", "Compliance",
}
RISK_STATUSES     = {"Open", "Monitoring", "Mitigated", "Closed", "Escalated"}
SEVERITY_LABELS   = {"Low", "Medium", "High", "Critical"}
MIT_STATUSES      = {"Pending", "In Progress", "Completed", "Overdue"}


# ===========================================================================
# Project schemas
# ===========================================================================

class ProjectCreate(BaseModel):
    """Fields required when creating a new project."""
    project_name:             str
    description:              Optional[str] = None
    department:               str
    project_manager:          str
    start_date:               date
    expected_completion_date: date
    budget:                   float = Field(gt=0)
    status:                   str
    priority:                 str

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in PROJECT_STATUSES:
            raise ValueError(f"status must be one of {sorted(PROJECT_STATUSES)}")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        if v not in PROJECT_PRIORITIES:
            raise ValueError(f"priority must be one of {sorted(PROJECT_PRIORITIES)}")
        return v


class ProjectUpdate(BaseModel):
    """All fields optional for PATCH-style PUT."""
    project_name:             Optional[str]   = None
    description:              Optional[str]   = None
    department:               Optional[str]   = None
    project_manager:          Optional[str]   = None
    start_date:               Optional[date]  = None
    expected_completion_date: Optional[date]  = None
    budget:                   Optional[float] = Field(default=None, gt=0)
    status:                   Optional[str]   = None
    priority:                 Optional[str]   = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in PROJECT_STATUSES:
            raise ValueError(f"status must be one of {sorted(PROJECT_STATUSES)}")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in PROJECT_PRIORITIES:
            raise ValueError(f"priority must be one of {sorted(PROJECT_PRIORITIES)}")
        return v


# ===========================================================================
# Risk schemas
# ===========================================================================

class RiskCreate(BaseModel):
    """Fields required when creating a new risk."""
    project_id:               str
    title:                    str
    description:              Optional[str] = None
    category:                 str
    probability:              int = Field(ge=1, le=5)
    impact:                   int = Field(ge=1, le=5)
    risk_owner:               str
    identification_date:      date
    expected_occurrence_date: Optional[date] = None
    status:                   str
    mitigation_strategy:      Optional[str] = None

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in RISK_CATEGORIES:
            raise ValueError(f"category must be one of {sorted(RISK_CATEGORIES)}")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in RISK_STATUSES:
            raise ValueError(f"status must be one of {sorted(RISK_STATUSES)}")
        return v


class RiskUpdate(BaseModel):
    """All fields optional for PATCH-style PUT."""
    title:                    Optional[str]  = None
    description:              Optional[str]  = None
    category:                 Optional[str]  = None
    probability:              Optional[int]  = Field(default=None, ge=1, le=5)
    impact:                   Optional[int]  = Field(default=None, ge=1, le=5)
    risk_owner:               Optional[str]  = None
    identification_date:      Optional[date] = None
    expected_occurrence_date: Optional[date] = None
    status:                   Optional[str]  = None
    mitigation_strategy:      Optional[str]  = None

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in RISK_CATEGORIES:
            raise ValueError(f"category must be one of {sorted(RISK_CATEGORIES)}")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in RISK_STATUSES:
            raise ValueError(f"status must be one of {sorted(RISK_STATUSES)}")
        return v


# ===========================================================================
# Mitigation schemas
# ===========================================================================

class MitigationCreate(BaseModel):
    """Fields required when creating a new mitigation."""
    risk_id:             str
    action_title:        str
    assigned_to:         str
    deadline:            date
    progress:            int = Field(default=0, ge=0, le=100)
    status:              str
    effectiveness_score: int = Field(default=0, ge=0, le=100)
    notes:               Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in MIT_STATUSES:
            raise ValueError(f"status must be one of {sorted(MIT_STATUSES)}")
        return v


class MitigationUpdate(BaseModel):
    """All fields optional for PATCH-style PUT."""
    action_title:        Optional[str]  = None
    assigned_to:         Optional[str]  = None
    deadline:            Optional[date] = None
    progress:            Optional[int]  = Field(default=None, ge=0, le=100)
    status:              Optional[str]  = None
    effectiveness_score: Optional[int]  = Field(default=None, ge=0, le=100)
    notes:               Optional[str]  = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in MIT_STATUSES:
            raise ValueError(f"status must be one of {sorted(MIT_STATUSES)}")
        return v
