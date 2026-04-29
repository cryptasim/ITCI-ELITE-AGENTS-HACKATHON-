"""
schema.py — Data Contracts for SOVA Agent

All dataclasses, enums, and custom exceptions used across the codebase.
No business logic lives here — only pure data structure definitions.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────

class Severity(Enum):
    """Exception severity levels."""
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class RuleID(Enum):
    """Identifiers for each validation rule. No magic strings anywhere."""
    R1 = "R1"
    R2 = "R2"
    R3 = "R3"
    R4 = "R4"
    R5 = "R5"


class ValidityIndicator(Enum):
    """Overall SO validity indicator computed across all exception severities."""
    INVALID = "INVALID"      # Any HIGH severity exception
    REVIEW = "REVIEW"        # Only MEDIUM severity exceptions
    ADVISORY = "ADVISORY"    # Only LOW severity exceptions
    VALID = "VALID"          # No exceptions


# ──────────────────────────────────────────────
# Custom Exceptions
# ──────────────────────────────────────────────

class MandatoryColumnMissingError(Exception):
    """Raised when required columns are absent from the input DataFrame."""

    def __init__(self, missing_columns: list[str]):
        self.missing_columns = missing_columns
        super().__init__(
            f"Mandatory columns missing from input: {', '.join(missing_columns)}"
        )


class DatabaseConnectionError(Exception):
    """Raised when PostgreSQL connection cannot be established."""
    pass


# ──────────────────────────────────────────────
# SORecord — One clean, normalized SO row
# ──────────────────────────────────────────────

@dataclass
class SORecord:
    """
    Represents one clean, normalized Service Order row after ingestion.
    Fields map directly to the spec's "Key SO Fields by Rule" table.
    All date fields are Optional[datetime], strings Optional[str],
    numerics Optional[float]. Ingestion must handle nulls — nothing
    downstream makes assumptions.
    """

    # ── Identification ──
    so_id: Optional[str] = None
    so_number: Optional[str] = None
    project_code: Optional[str] = None
    customer_name: Optional[str] = None
    status: Optional[str] = None

    # ── Dates (R1) ──
    so_creation_date: Optional[datetime] = None
    so_submission_date: Optional[datetime] = None
    expected_billing_start_date: Optional[datetime] = None
    so_start_date: Optional[datetime] = None
    so_end_date: Optional[datetime] = None

    # ── Geo / Location (R2) ──
    hiring_geolocation: Optional[str] = None
    onsite_offshore: Optional[str] = None
    work_location_country: Optional[str] = None
    work_location_city: Optional[str] = None

    # ── Cluster (R3) ──
    cluster_group: Optional[str] = None
    psid_hiring_manager: Optional[str] = None
    hiring_manager_name: Optional[str] = None

    # ── Currency (R4) ──
    budgetted_ctc_range_currency: Optional[str] = None
    budgetted_ctc_min: Optional[float] = None
    budgetted_ctc_max: Optional[float] = None

    # ── JD Quality (R5) ──
    description: Optional[str] = None
    job_title: Optional[str] = None
    primary_skill_set: Optional[str] = None
    secondary_skill_set: Optional[str] = None
    keywords: Optional[str] = None
    project_role: Optional[str] = None
    experience_range: Optional[str] = None

    # ── Additional context ──
    department: Optional[str] = None
    band: Optional[str] = None
    positions: Optional[int] = None


# ──────────────────────────────────────────────
# RuleContext — Evaluation context for all rules
# ──────────────────────────────────────────────

@dataclass
class RuleContext:
    """
    Built once per run and passed into every rule's evaluate() call.
    Holds the three reference maps (cluster, currency, geo) plus RIS lookup.
    Rules do not reach outside this context — they are fully deterministic
    given an SORecord and a RuleContext.
    """

    # {psid: cluster_group} — O(1) lookup
    cluster_map: Optional[dict[str, str]] = None

    # {country_upper: approved_currency} — O(1) lookup
    currency_map: Optional[dict[str, str]] = None

    # frozenset of (hiring_geo, onsite_offshore, work_location_country) tuples
    geo_policy: Optional[frozenset] = None

    # {so_id: ris_record_dict} — RIS lookup
    ris_lookup: Optional[dict[str, dict]] = None

    # Approved parent cluster group matches: {child_cluster: parent_cluster}
    approved_cluster_parents: Optional[dict[str, str]] = None


# ──────────────────────────────────────────────
# ExceptionRecord — One flagged exception
# ──────────────────────────────────────────────

@dataclass
class ExceptionRecord:
    """
    Canonical representation of one flagged exception.
    Carries every field required by Section 6.2's Output Schema.
    Every field that doesn't apply to a rule is set to "N/A".
    """

    # ── Identification (always populated) ──
    so_id: str = "N/A"
    so_number: str = "N/A"
    project_code: str = "N/A"
    customer_name: str = "N/A"
    status: str = "N/A"

    # ── Rule metadata ──
    rule_id: str = "N/A"
    rule_name: str = "N/A"
    severity: str = "N/A"
    exception_reason: str = "N/A"
    recommended_action: str = "N/A"
    validity_indicator: str = "N/A"

    # ── R1 fields ──
    so_creation_date: str = "N/A"
    so_submission_date: str = "N/A"
    expected_billing_start_date: str = "N/A"
    date_gap_days: str = "N/A"

    # ── R2 fields ──
    hiring_geolocation: str = "N/A"
    onsite_offshore: str = "N/A"
    work_location_country: str = "N/A"

    # ── R3 fields ──
    so_cluster_group: str = "N/A"
    manager_cluster_group: str = "N/A"
    psid_hiring_manager: str = "N/A"

    # ── R4 fields ──
    budgetted_ctc_range_currency: str = "N/A"
    recommended_currency: str = "N/A"

    # ── R5 fields ──
    description_quality_flag: str = "N/A"

    # ── Run metadata ──
    run_date: str = "N/A"


# ──────────────────────────────────────────────
# RunMetadata — Run-level statistics
# ──────────────────────────────────────────────

@dataclass
class RunMetadata:
    """
    Captures run-level statistics for logging and persistence.
    Feeds both the database and the run log.
    """

    run_id: str = ""
    run_timestamp: Optional[datetime] = None
    input_file: str = ""
    so_count: int = 0
    exception_count: int = 0
    rules_skipped: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    rejected_rows: int = 0
    excluded_date_rows: int = 0
    output_file: str = ""
    status: str = "PENDING"  # PENDING, SUCCESS, PARTIAL, FAILED
    config_snapshot: Optional[dict] = None


# ──────────────────────────────────────────────
# Column Name Constants
# ──────────────────────────────────────────────

# These map logical field names to actual Excel column names.
# Updated from actual SO file headers — TC4 compliance (no renaming).
COLUMN_MAP = {
    "so_id": "SO ID",
    "so_number": "SO Number",
    "project_code": "Project Code",
    "customer_name": "Customer Name",
    "status": "Status",
    "so_creation_date": "SO Creation Date",
    "so_submission_date": "SO Submission Date",
    "expected_billing_start_date": "Expected Billing Start Date",
    "so_start_date": "SO Start Date",
    "so_end_date": "SO End Date",
    "hiring_geolocation": "Hiring Geolocation",
    "onsite_offshore": "Onsite/Offshore",
    "work_location_country": "Work Location Country",
    "work_location_city": "Work Location City",
    "cluster_group": "Cluster Group",
    "psid_hiring_manager": "PSID of Hiring Manager",
    "hiring_manager_name": "Hiring Manager Name",
    "budgetted_ctc_range_currency": "Budgetted CTC Range Currency",
    "budgetted_ctc_min": "Budgetted CTC Min",
    "budgetted_ctc_max": "Budgetted CTC Max",
    "description": "Description",
    "job_title": "Job Title",
    "primary_skill_set": "Primary Skill Set",
    "secondary_skill_set": "Secondary Skill Set",
    "keywords": "Keywords",
    "project_role": "Project Role",
    "experience_range": "Experience Range",
    "department": "Department",
    "band": "Band",
    "positions": "Positions",
}

# Reverse map: Excel column name → logical field name
REVERSE_COLUMN_MAP = {v: k for k, v in COLUMN_MAP.items()}

# Mandatory columns that must be present in SO input file
MANDATORY_SO_COLUMNS = [
    "SO ID",
    "SO Creation Date",
    "Expected Billing Start Date",
    "Hiring Geolocation",
    "Onsite/Offshore",
    "Work Location Country",
    "Cluster Group",
    "PSID of Hiring Manager",
    "Budgetted CTC Range Currency",
    "Description",
]

# Date columns for parsing
DATE_COLUMNS = [
    "SO Creation Date",
    "SO Submission Date",
    "Expected Billing Start Date",
    "SO Start Date",
    "SO End Date",
]

# Output schema column order — fixed, enforced at write time
OUTPUT_COLUMNS = [
    "SO ID",
    "SO Number",
    "Project Code",
    "Customer Name",
    "Status",
    "Rule ID",
    "Rule Name",
    "Severity",
    "Exception Reason",
    "Recommended Action",
    "Validity Indicator",
    "SO Creation Date",
    "SO Submission Date",
    "Expected Billing Start Date",
    "Date Gap (Days)",
    "Hiring Geolocation",
    "Onsite/Offshore",
    "Work Location Country",
    "SO Cluster Group",
    "Manager Cluster Group",
    "PSID of Hiring Manager",
    "Budgetted CTC Range Currency",
    "Recommended Currency",
    "Description Quality Flag",
    "Run Date",
]
