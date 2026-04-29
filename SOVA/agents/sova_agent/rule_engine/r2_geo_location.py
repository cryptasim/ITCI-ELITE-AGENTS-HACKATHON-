"""
r2_geo_location.py — R2: Geo Location Consistency Check

Validates the logical consistency of the triple:
  (Hiring Geolocation, Onsite/Offshore, Work Location Country)
against a policy map of valid combinations.

Severity: MEDIUM
"""

from agents.sova_agent.schema import (
    ExceptionRecord,
    RuleContext,
    RuleID,
    SORecord,
    Severity,
)
from agents.sova_agent.rule_engine.base_rule import BaseRule


class R2GeoLocationRule(BaseRule):
    """
    Geo Location Consistency Check.
    Validates the SO's (hiring_geo, onsite_offshore, work_country)
    triple against the geo policy map.
    """

    @property
    def rule_id(self) -> RuleID:
        return RuleID.R2

    @property
    def rule_name(self) -> str:
        return "Geo Location Consistency Check"

    @property
    def severity(self) -> Severity:
        return Severity.MEDIUM

    def is_skippable(self, context: RuleContext) -> bool:
        """Returns True if geo policy map is not available."""
        return context.geo_policy is None

    def evaluate(
        self, so_record: SORecord, context: RuleContext
    ) -> list[ExceptionRecord]:
        """
        Extract the normalized triple and check membership in the
        geo policy valid set. Flag if the combination is not found.
        """
        if context.geo_policy is None:
            return []

        hiring_geo = self._normalize(so_record.hiring_geolocation)
        onsite_offshore = self._normalize(so_record.onsite_offshore)
        work_country = self._normalize(so_record.work_location_country)

        # Skip if any field is missing — cannot evaluate
        if not hiring_geo or not onsite_offshore or not work_country:
            return []

        triple = (hiring_geo, onsite_offshore, work_country)

        if not self._lookup_geo_policy(triple, context.geo_policy):
            return [self._build_r2_exception(
                so_record, hiring_geo, onsite_offshore, work_country
            )]

        return []

    def _lookup_geo_policy(
        self, triple: tuple, geo_policy_map: frozenset
    ) -> bool:
        """
        Returns True if the triple is a valid combination per the policy.
        The policy map is a frozenset of tuples for fast membership testing.
        """
        return triple in geo_policy_map

    def _build_r2_exception(
        self,
        so_record: SORecord,
        hiring_geo: str,
        onsite_offshore: str,
        work_country: str,
    ) -> ExceptionRecord:
        """
        Populate the exception with actual values of all three fields
        so the RM can immediately see what combination was invalid.
        """
        reason = (
            f"Invalid geo combination: Hiring Geolocation='{hiring_geo}', "
            f"Onsite/Offshore='{onsite_offshore}', "
            f"Work Location Country='{work_country}' "
            f"does not match any approved policy triple."
        )
        return self._build_exception(
            so_record,
            reason,
            hiring_geolocation=hiring_geo,
            onsite_offshore=onsite_offshore,
            work_location_country=work_country,
        )

    @staticmethod
    def _normalize(value) -> str:
        """Normalize a string value for comparison."""
        if value is None:
            return ""
        s = str(value).strip().upper()
        if s.lower() in ("none", "nan", "nat", ""):
            return ""
        return s
