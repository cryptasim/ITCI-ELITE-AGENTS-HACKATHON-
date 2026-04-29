"""
agent.py — SOVA Orchestrator (Top-Level Controller)

Owns the full run lifecycle. All other modules are instantiated
and called from here. Single entry point: run(config_path).
"""

import os
import sys
import uuid
from datetime import datetime, timezone

import yaml

from agents.sova_agent.schema import (
    DATE_COLUMNS,
    MandatoryColumnMissingError,
    RunMetadata,
)
from agents.sova_agent.logger import SOVALogger
from agents.sova_agent.ingestion import DataIngestionEngine
from agents.sova_agent.normalizer import DataNormalizer
from agents.sova_agent.exception_builder import ExceptionBuilder
from agents.sova_agent.report_writer import ReportWriter
from agents.sova_agent.db_manager import DBManager
from agents.sova_agent.alert import AlertDispatcher
from agents.sova_agent.rule_engine import (
    R1BillingDateRule,
    R2GeoLocationRule,
    R3ClusterGroupRule,
    R4CurrencyRule,
    R5JDQualityRule,
)


class SOVAOrchestrator:
    """Top-level controller for the SOVA agent."""

    def __init__(self, config_path: str = "config/config.yaml"):
        self.config_path = config_path
        self.config: dict = {}
        self.logger = None
        self.run_metadata = RunMetadata()
        self.all_warnings: list[dict] = []

    def run(self, config_path: str = None) -> int:
        """
        Single public entry point. Full 20-step run lifecycle.
        Returns 0 (success) or 1 (partial/failure).
        """
        if config_path:
            self.config_path = config_path

        try:
            # ── Step 1: Load config ──
            self.config = self._load_config(self.config_path)

            # ── Step 2: Initialize logger ──
            log_config = self.config.get("logging", {})
            SOVALogger.configure(
                output_dir=log_config.get("output_dir", "logs"),
                level=log_config.get("level", "INFO"),
            )
            self.logger = SOVALogger.get_logger("orchestrator")
            self.logger.info("=" * 60)
            self.logger.info("SOVA AGENT — Starting Run")
            self.logger.info("=" * 60)

            # Initialize run metadata
            self.run_metadata.run_id = str(uuid.uuid4())
            self.run_metadata.run_timestamp = datetime.now(timezone.utc)
            self.run_metadata.config_snapshot = self.config

            # ── Step 3: Initialize DB Manager ──
            db_manager = DBManager(self.config)
            db_manager.create_schema()

            # ── Step 4: Load SO data ──
            ingestion = DataIngestionEngine()
            inputs = self.config.get("inputs", {})
            so_filepath = inputs.get("so_file", "")
            self.run_metadata.input_file = so_filepath

            try:
                so_df = ingestion.load_so_data(so_filepath)
            except MandatoryColumnMissingError as e:
                self.logger.error(f"FATAL: {e}")
                self.run_metadata.status = "FAILED"
                db_manager.persist_run_log(self.run_metadata)
                return 1
            except (FileNotFoundError, RuntimeError) as e:
                self.logger.error(f"FATAL: {e}")
                self.run_metadata.status = "FAILED"
                db_manager.persist_run_log(self.run_metadata)
                return 1

            # ── Step 5: Load RIS data ──
            ris_df = ingestion.load_ris_data(inputs.get("ris_file", ""))

            # ── Step 6: Load reference files ──
            ref_maps = ingestion.load_reference_files(self.config)
            self.all_warnings.extend(ingestion.warnings)

            # ── Step 7: Reject null SO IDs ──
            so_df, rejected_df = ingestion.reject_null_so_ids(so_df)
            self.run_metadata.rejected_rows = len(rejected_df)

            # ── Step 8: Parse date fields ──
            so_df, r1_excluded_df = ingestion.parse_date_fields(so_df, DATE_COLUMNS)
            self.run_metadata.excluded_date_rows = len(r1_excluded_df)
            self.all_warnings.extend(ingestion.warnings[len(self.all_warnings):])

            # ── Step 9: Normalize fields ──
            normalizer = DataNormalizer(self.config)
            so_df = normalizer.normalize_dates(so_df)
            so_df = normalizer.standardize_location_fields(so_df)
            so_df = normalizer.standardize_cluster_fields(so_df)
            so_df = normalizer.standardize_currency_fields(so_df)

            # ── Step 10: Build rule context ──
            context = normalizer.build_rule_context(ref_maps, ris_df)

            # ── Step 11: Convert to SORecords ──
            so_records = normalizer.df_to_so_records(so_df)
            self.run_metadata.so_count = len(so_records)
            self.logger.info(f"Prepared {len(so_records)} SO records for evaluation")

            # Build set of R1-excluded SO IDs
            r1_excluded_ids = set()
            if len(r1_excluded_df) > 0 and "SO ID" in r1_excluded_df.columns:
                r1_excluded_ids = {
                    str(sid) for sid in r1_excluded_df["SO ID"].dropna()
                }

            # ── Step 12: Instantiate rules ──
            rules = [
                R1BillingDateRule(self.config),
                R2GeoLocationRule(),
                R3ClusterGroupRule(),
                R4CurrencyRule(),
                R5JDQualityRule(self.config),
            ]

            # ── Step 13: Check skippable rules ──
            for rule in rules:
                if rule.is_skippable(context):
                    skip_info = {
                        "rule_id": rule.rule_id.value,
                        "message": f"{rule.rule_name} skipped — missing reference data",
                    }
                    self.run_metadata.rules_skipped.append(skip_info)

            # ── Step 14: Collect exceptions ──
            builder = ExceptionBuilder(self.config)
            exceptions = builder.collect_exceptions(
                so_records, rules, context, r1_excluded_ids
            )

            # ── Step 15: Validate coverage ──
            builder.validate_coverage(so_records, exceptions)

            # ── Step 16: Attach recommended actions ──
            exceptions = builder.attach_recommended_actions(exceptions)

            # ── Step 17: Assign validity indicators ──
            exceptions = builder.assign_validity_indicators(exceptions)

            self.run_metadata.exception_count = len(exceptions)

            # ── Step 18: Write report ──
            writer = ReportWriter()
            output_dir = self.config.get("output", {}).get("directory", "output")
            report_path = writer.write_report(exceptions, output_dir)
            self.run_metadata.output_file = report_path

            # ── Step 19: Persist to database ──
            run_id = db_manager.persist_run_log(self.run_metadata)
            db_manager.persist_exceptions(run_id, exceptions)
            db_manager.persist_warnings(run_id, self.all_warnings)
            db_manager.persist_config_snapshot(run_id, self.config)

            # ── Step 20: Dispatch alerts ──
            alerter = AlertDispatcher(self.config)
            alerter.dispatch_alerts(exceptions, self.run_metadata)

            # ── Step 21: Log summary ──
            self.run_metadata.status = (
                "PARTIAL" if self.run_metadata.rules_skipped else "SUCCESS"
            )
            SOVALogger.log_run_summary(self.logger, self.run_metadata)

            db_manager.close()
            return 0

        except Exception as e:
            if self.logger:
                self.logger.error(f"FATAL: Unhandled exception: {e}", exc_info=True)
            else:
                print(f"FATAL: {e}")
            self.run_metadata.status = "FAILED"
            return 1

    def _load_config(self, config_path: str) -> dict:
        """Read config.yaml using PyYAML."""
        abs_path = os.path.abspath(config_path)
        with open(abs_path, "r") as f:
            return yaml.safe_load(f)


# ── CLI Entry Point ──
def main():
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config/config.yaml"
    agent = SOVAOrchestrator(config_path)
    exit_code = agent.run()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
