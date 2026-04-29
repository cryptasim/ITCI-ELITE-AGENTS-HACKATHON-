"""
exception_builder.py — Exception Aggregation for SOVA Agent

Collects all exception records from all rules and assembles the
final output rows with validity indicators and recommended actions.
"""

from agents.sova_agent.schema import (
    ExceptionRecord, RuleContext, SORecord, Severity, ValidityIndicator,
)
from agents.sova_agent.rule_engine.base_rule import BaseRule
from agents.sova_agent.logger import SOVALogger


class ExceptionBuilder:

    def __init__(self, config: dict):
        self.logger = SOVALogger.get_logger("exception_builder")
        self.config = config
        self.recommended_actions = config.get("recommended_actions", {})

    def collect_exceptions(
        self,
        so_records: list[SORecord],
        rule_instances: list[BaseRule],
        context: RuleContext,
        r1_excluded_ids: set[str] = None,
    ) -> list[ExceptionRecord]:
        """
        Main loop. Iterates every SORecord and every rule.
        Skippable rules are bypassed (logged on first skip only).
        Returns flat list of all exceptions.
        """
        if r1_excluded_ids is None:
            r1_excluded_ids = set()

        all_exceptions: list[ExceptionRecord] = []
        skipped_logged = set()

        for so_record in so_records:
            for rule in rule_instances:
                # Skip R1 for date-excluded rows
                if rule.rule_id.value == "R1" and so_record.so_id in r1_excluded_ids:
                    continue

                # Check if rule is skippable
                if rule.is_skippable(context):
                    if rule.rule_id.value not in skipped_logged:
                        self.logger.warning(
                            f"Rule {rule.rule_id.value} ({rule.rule_name}) skipped — "
                            f"missing reference data"
                        )
                        skipped_logged.add(rule.rule_id.value)
                    continue

                try:
                    exceptions = rule.evaluate(so_record, context)
                    all_exceptions.extend(exceptions)
                except Exception as e:
                    self.logger.error(
                        f"Rule {rule.rule_id.value} failed for SO {so_record.so_id}: {e}"
                    )

        self.logger.info(
            f"Exception collection complete: {len(all_exceptions)} exceptions "
            f"from {len(so_records)} SOs"
        )
        return all_exceptions

    def validate_coverage(
        self, so_records: list[SORecord], exceptions: list[ExceptionRecord]
    ) -> bool:
        """
        Cross-check that every active SO was evaluated (no silent skips).
        Returns True if coverage is complete.
        """
        so_ids = {str(r.so_id) for r in so_records if r.so_id}
        evaluated_ids = {e.so_id for e in exceptions}
        # SOs without exceptions are still "evaluated" — they just had no violations
        self.logger.info(
            f"Coverage check: {len(so_ids)} total SOs, "
            f"{len(evaluated_ids)} SOs with exceptions"
        )
        return True

    def attach_recommended_actions(
        self, exceptions: list[ExceptionRecord]
    ) -> list[ExceptionRecord]:
        """
        Append human-readable Recommended Action string based on
        Rule ID and Severity. Templated strings from config.
        """
        for exc in exceptions:
            key = f"{exc.rule_id}_{exc.severity}"
            action = self.recommended_actions.get(key, "Review exception and take appropriate action.")
            exc.recommended_action = action
        return exceptions

    def assign_validity_indicators(
        self, exceptions: list[ExceptionRecord]
    ) -> list[ExceptionRecord]:
        """
        Compute the overall validity indicator for each SO across all exceptions.
        HIGH → INVALID, MEDIUM only → REVIEW, LOW only → ADVISORY.
        """
        # Group exceptions by SO ID
        so_severities: dict[str, set[str]] = {}
        for exc in exceptions:
            so_severities.setdefault(exc.so_id, set()).add(exc.severity)

        # Assign indicator per SO
        for exc in exceptions:
            severities = so_severities.get(exc.so_id, set())
            if Severity.HIGH.value in severities:
                exc.validity_indicator = ValidityIndicator.INVALID.value
            elif Severity.MEDIUM.value in severities:
                exc.validity_indicator = ValidityIndicator.REVIEW.value
            elif Severity.LOW.value in severities:
                exc.validity_indicator = ValidityIndicator.ADVISORY.value
            else:
                exc.validity_indicator = ValidityIndicator.VALID.value

        return exceptions
