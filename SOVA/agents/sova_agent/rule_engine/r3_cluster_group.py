"""
r3_cluster_group.py — R3: Cluster Group Match Check

Validates that the SO's ClusterGroup matches the hiring manager's
cluster group as determined by PSID lookup in the cluster map.

PSID not found in the map → config warning, NOT a rule violation.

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
from agents.sova_agent.logger import SOVALogger


class R3ClusterGroupRule(BaseRule):
    """
    Cluster Group Match Check.
    Compares SO's ClusterGroup against the manager's cluster from PSID lookup.
    """

    def __init__(self):
        self.logger = SOVALogger.get_logger("rule.r3")

    @property
    def rule_id(self) -> RuleID:
        return RuleID.R3

    @property
    def rule_name(self) -> str:
        return "Cluster Group Match Check"

    @property
    def severity(self) -> Severity:
        return Severity.MEDIUM

    def is_skippable(self, context: RuleContext) -> bool:
        """Returns True if cluster_map is None. Graceful degradation point for R3."""
        return context.cluster_map is None

    def evaluate(
        self, so_record: SORecord, context: RuleContext
    ) -> list[ExceptionRecord]:
        """
        Look up the PSID of Hiring Manager in the cluster map.
        If not found → log config warning, return empty (NOT a violation).
        If found → compare manager's cluster against SO's ClusterGroup.
        """
        if context.cluster_map is None:
            return []

        psid = so_record.psid_hiring_manager
        if not psid or str(psid).strip().upper() in ("NONE", "NAN", ""):
            return []

        psid_key = str(psid).strip().upper()
        so_cluster = str(so_record.cluster_group).strip().upper() if so_record.cluster_group else ""

        if not so_cluster or so_cluster in ("NONE", "NAN"):
            return []

        # Look up manager's cluster group
        manager_cluster = context.cluster_map.get(psid_key)

        if manager_cluster is None:
            # PSID not found — NOT a violation, just a config warning
            self.logger.info(
                f"PSID '{psid_key}' not found in cluster map for SO {so_record.so_id} — skipping R3"
            )
            return []

        # Check match (exact or approved parent)
        if self._is_approved_match(
            so_cluster, manager_cluster, context.approved_cluster_parents or {}
        ):
            return []

        return [self._build_r3_exception(so_record, so_cluster, manager_cluster)]

    def _is_approved_match(
        self,
        so_cluster: str,
        manager_cluster: str,
        approved_parents: dict,
    ) -> bool:
        """
        Check both exact match and parent category match.
        The approved_parents mapping is loaded from config, never hardcoded.
        """
        # Exact match
        if so_cluster == manager_cluster:
            return True

        # Parent category match
        so_parent = approved_parents.get(so_cluster, "").upper()
        mgr_parent = approved_parents.get(manager_cluster, "").upper()

        if so_parent and so_parent == manager_cluster:
            return True
        if mgr_parent and mgr_parent == so_cluster:
            return True
        if so_parent and mgr_parent and so_parent == mgr_parent:
            return True

        return False

    def _build_r3_exception(
        self,
        so_record: SORecord,
        so_cluster: str,
        manager_cluster: str,
    ) -> ExceptionRecord:
        """
        Populate both SO ClusterGroup and Manager ClusterGroup columns.
        """
        reason = (
            f"Cluster group mismatch: SO ClusterGroup='{so_cluster}' "
            f"does not match Manager ClusterGroup='{manager_cluster}' "
            f"(PSID: {so_record.psid_hiring_manager})."
        )
        return self._build_exception(
            so_record,
            reason,
            so_cluster_group=so_cluster,
            manager_cluster_group=manager_cluster,
            psid_hiring_manager=self._safe_str(so_record.psid_hiring_manager),
        )
