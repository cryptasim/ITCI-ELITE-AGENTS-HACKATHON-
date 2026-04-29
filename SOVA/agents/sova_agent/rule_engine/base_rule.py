"""
base_rule.py — Abstract Base Class for All SOVA Rules

Enforces the contract that every rule is stateless, deterministic,
and returns a list of zero or more ExceptionRecord objects.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from agents.sova_agent.schema import (
    ExceptionRecord,
    RuleContext,
    RuleID,
    SORecord,
    Severity,
)


class BaseRule(ABC):
    """
    Abstract base class that every rule inherits from.
    Rules are stateless, deterministic, and never modify so_record or context.
    """

    @property
    @abstractmethod
    def rule_id(self) -> RuleID:
        """The unique identifier for this rule."""
        ...

    @property
    @abstractmethod
    def rule_name(self) -> str:
        """Human-readable name for this rule."""
        ...

    @property
    @abstractmethod
    def severity(self) -> Severity:
        """Default severity level for exceptions from this rule."""
        ...

    @abstractmethod
    def evaluate(
        self, so_record: SORecord, context: RuleContext
    ) -> list[ExceptionRecord]:
        """
        Evaluate a single SO record against this rule.
        Returns an empty list if no exception, or one ExceptionRecord
        per violation found. A rule never modifies so_record or context.
        """
        ...

    def is_skippable(self, context: RuleContext) -> bool:
        """
        Check whether this rule's required reference data is present.
        Override in subclasses that depend on reference data.
        Default: not skippable.
        """
        return False

    def _build_exception(
        self,
        so_record: SORecord,
        reason: str,
        **extra_fields,
    ) -> ExceptionRecord:
        """
        Protected helper used by all rules. Populates all common fields
        and leaves rule-specific fields to the caller via extra_fields.
        Ensures every exception row always has the full output schema populated.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        exception = ExceptionRecord(
            # Identification
            so_id=str(so_record.so_id) if so_record.so_id else "N/A",
            so_number=str(so_record.so_number) if so_record.so_number else "N/A",
            project_code=str(so_record.project_code) if so_record.project_code else "N/A",
            customer_name=str(so_record.customer_name) if so_record.customer_name else "N/A",
            status=str(so_record.status) if so_record.status else "N/A",
            # Rule metadata
            rule_id=self.rule_id.value,
            rule_name=self.rule_name,
            severity=self.severity.value,
            exception_reason=reason,
            # Run metadata
            run_date=now,
        )

        # Apply rule-specific extra fields
        for field_name, field_value in extra_fields.items():
            if hasattr(exception, field_name):
                setattr(exception, field_name, str(field_value) if field_value is not None else "N/A")

        return exception

    @staticmethod
    def _safe_str(value) -> str:
        """Convert a value to string safely, returning 'N/A' for None/NaN."""
        if value is None:
            return "N/A"
        s = str(value)
        if s.lower() in ("none", "nan", "nat", ""):
            return "N/A"
        return s

    @staticmethod
    def _format_date(dt: Optional[datetime]) -> str:
        """Format a datetime for output, or return 'N/A'."""
        if dt is None:
            return "N/A"
        try:
            return dt.strftime("%Y-%m-%d")
        except (ValueError, AttributeError):
            return "N/A"
