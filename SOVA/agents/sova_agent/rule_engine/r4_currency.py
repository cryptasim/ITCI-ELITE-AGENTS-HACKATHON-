"""
r4_currency.py — R4: Currency-to-Work-Location Alignment Check

Validates that the Budgetted CTC Range Currency aligns with the
recommended currency for the SO's Work Location Country.
Advisory only — never overwrites actual values.

Severity: MEDIUM
"""

from agents.sova_agent.schema import (
    ExceptionRecord, RuleContext, RuleID, SORecord, Severity,
)
from agents.sova_agent.rule_engine.base_rule import BaseRule


class R4CurrencyRule(BaseRule):

    @property
    def rule_id(self) -> RuleID:
        return RuleID.R4

    @property
    def rule_name(self) -> str:
        return "Currency Alignment Check"

    @property
    def severity(self) -> Severity:
        return Severity.MEDIUM

    def is_skippable(self, context: RuleContext) -> bool:
        return context.currency_map is None

    def evaluate(self, so_record: SORecord, context: RuleContext) -> list[ExceptionRecord]:
        if context.currency_map is None:
            return []

        work_country = self._norm(so_record.work_location_country)
        actual_currency = self._norm(so_record.budgetted_ctc_range_currency)

        if not work_country or not actual_currency:
            return []

        recommended = context.currency_map.get(work_country)
        if recommended is None or actual_currency == recommended:
            return []

        reason = (
            f"Currency mismatch: Budgetted CTC Currency='{actual_currency}' "
            f"does not match recommended='{recommended}' "
            f"for Work Location Country='{work_country}'."
        )
        return [self._build_exception(
            so_record, reason,
            budgetted_ctc_range_currency=actual_currency,
            recommended_currency=recommended,
            work_location_country=self._safe_str(so_record.work_location_country),
        )]

    @staticmethod
    def _norm(value) -> str:
        if value is None:
            return ""
        s = str(value).strip().upper()
        return "" if s in ("NONE", "NAN", "NAT", "") else s
