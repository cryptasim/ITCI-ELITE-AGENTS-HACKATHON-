"""
r1_billing_date.py — R1: Billing Date Gap Check

Flags SOs where the gap between the request date and the Expected Billing
Start Date is less than a configurable threshold (default 30 days), or
where the billing start date precedes the request date.

Severity: HIGH
"""

from typing import Optional

from agents.sova_agent.schema import (
    ExceptionRecord,
    RuleContext,
    RuleID,
    SORecord,
    Severity,
)
from agents.sova_agent.rule_engine.base_rule import BaseRule


class R1BillingDateRule(BaseRule):
    """
    Billing Date Gap Check.
    Configurable request date field (SO Creation Date or SO Submission Date).
    """

    def __init__(self, config: dict):
        r1_config = config.get("rules", {}).get("r1", {})
        self.request_date_field = r1_config.get("request_date_field", "SO Submission Date")
        self.gap_threshold_days = r1_config.get("gap_threshold_days", 30)

    @property
    def rule_id(self) -> RuleID:
        return RuleID.R1

    @property
    def rule_name(self) -> str:
        return "Billing Date Gap Check"

    @property
    def severity(self) -> Severity:
        return Severity.HIGH

    def evaluate(
        self, so_record: SORecord, context: RuleContext
    ) -> list[ExceptionRecord]:
        """
        Core logic:
        1. Get Expected Billing Start Date and the configurable request date field
        2. Compute delta in calendar days
        3. Flag if gap < threshold OR billing precedes request date
        """
        billing_start = so_record.expected_billing_start_date

        # Determine request date based on config
        if self.request_date_field == "SO Creation Date":
            request_date = so_record.so_creation_date
        else:
            request_date = so_record.so_submission_date

        # Compute gap
        gap_days = self._compute_date_gap(billing_start, request_date)

        # If either date is null, row was already excluded from R1 by ingestion
        if gap_days is None:
            return []

        exceptions = []

        if gap_days < 0:
            # Billing start date PRECEDES the request date
            reason = (
                f"Billing start date precedes SO request date by "
                f"{abs(gap_days)} day(s). Expected Billing Start Date "
                f"({self._format_date(billing_start)}) is before "
                f"{self.request_date_field} ({self._format_date(request_date)})."
            )
            exceptions.append(self._build_r1_exception(so_record, gap_days, reason))

        elif gap_days < self.gap_threshold_days:
            # Gap is below threshold
            reason = (
                f"Billing start date is {gap_days} day(s) from request date — "
                f"below {self.gap_threshold_days}-day threshold. "
                f"Expected Billing Start Date ({self._format_date(billing_start)}), "
                f"{self.request_date_field} ({self._format_date(request_date)})."
            )
            exceptions.append(self._build_r1_exception(so_record, gap_days, reason))

        return exceptions

    def _compute_date_gap(self, billing_start, request_date) -> Optional[int]:
        """
        Compute the signed integer day difference between billing start
        and request date. Returns None if either date is null.
        """
        if billing_start is None or request_date is None:
            return None
        try:
            delta = billing_start - request_date
            return delta.days
        except (TypeError, AttributeError):
            return None

    def _build_r1_exception(
        self, so_record: SORecord, gap_days: int, reason: str
    ) -> ExceptionRecord:
        """
        Construct the ExceptionRecord with R1-specific fields.
        """
        return self._build_exception(
            so_record,
            reason,
            so_creation_date=self._format_date(so_record.so_creation_date),
            so_submission_date=self._format_date(so_record.so_submission_date),
            expected_billing_start_date=self._format_date(so_record.expected_billing_start_date),
            date_gap_days=str(gap_days),
        )
