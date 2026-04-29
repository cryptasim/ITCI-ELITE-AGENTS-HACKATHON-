"""
ingestion.py — Data Ingestion Engine for SOVA Agent

Entry point for all data. No business logic — only loading, structural
validation, and rejection of obviously bad rows.
"""

import logging
from typing import Optional

import pandas as pd

from agents.sova_agent.schema import (
    COLUMN_MAP,
    DATE_COLUMNS,
    MANDATORY_SO_COLUMNS,
    MandatoryColumnMissingError,
)
from agents.sova_agent.logger import SOVALogger


class DataIngestionEngine:
    """
    Handles all data loading, structural validation, and row-level rejection.
    Does not contain any business rule logic.
    """

    def __init__(self):
        self.logger = SOVALogger.get_logger("ingestion")
        self.warnings: list[dict] = []

    # ──────────────────────────────────────────────
    # SO Data Loading
    # ──────────────────────────────────────────────

    def load_so_data(self, filepath: str) -> pd.DataFrame:
        """
        Read the SO Excel file using openpyxl engine via pandas.
        After loading, validates mandatory columns.
        Does NOT rename columns (TC4 compliance).
        Returns the raw DataFrame with original column names intact.
        """
        self.logger.info(f"Loading SO data from: {filepath}")
        try:
            df = pd.read_excel(filepath, engine="openpyxl")
        except FileNotFoundError:
            raise FileNotFoundError(f"SO data file not found: {filepath}")
        except Exception as e:
            raise RuntimeError(f"Failed to read SO data file: {e}")

        self.logger.info(f"Loaded {len(df)} rows with {len(df.columns)} columns")
        self.logger.info(f"Columns found: {list(df.columns)}")

        # Validate mandatory columns exist
        self.validate_mandatory_columns(df, MANDATORY_SO_COLUMNS)

        return df

    # ──────────────────────────────────────────────
    # RIS Data Loading
    # ──────────────────────────────────────────────

    def load_ris_data(self, filepath: str) -> Optional[pd.DataFrame]:
        """
        Load RIS (supporting) data. Missing fields here do not halt
        the run but are logged.
        """
        self.logger.info(f"Loading RIS data from: {filepath}")
        try:
            df = pd.read_excel(filepath, engine="openpyxl")
            self.logger.info(f"Loaded {len(df)} RIS rows")
            return df
        except FileNotFoundError:
            self.logger.warning(f"RIS data file not found: {filepath} — proceeding without RIS data")
            return None
        except Exception as e:
            self.logger.warning(f"Failed to read RIS file: {e} — proceeding without RIS data")
            return None

    # ──────────────────────────────────────────────
    # Reference File Loading (TC5 — Graceful Degradation)
    # ──────────────────────────────────────────────

    def load_reference_files(self, config: dict) -> dict:
        """
        Load all three reference files (cluster map, currency map, geo policy).
        Each file loaded individually inside a try/except block.
        If a file is missing or unreadable:
          - Logs warn_rule_skipped for the affected rule(s)
          - Sets that map to None in returned dict
        This is the sole enforcement point for TC5.
        """
        ref_maps = {
            "cluster_map": None,
            "currency_map": None,
            "geo_policy": None,
        }

        inputs_config = config.get("inputs", {})

        # ── Cluster Map (R3) ──
        cluster_path = inputs_config.get("cluster_map", "")
        try:
            ref_maps["cluster_map"] = pd.read_csv(cluster_path)
            self.logger.info(
                f"Loaded cluster map: {len(ref_maps['cluster_map'])} rows from {cluster_path}"
            )
        except Exception as e:
            warning = SOVALogger.warn_rule_skipped(
                self.logger, "R3",
                f"Cluster map file not available ({cluster_path}): {e}"
            )
            self.warnings.append(warning)

        # ── Currency Map (R4) ──
        currency_path = inputs_config.get("currency_map", "")
        try:
            ref_maps["currency_map"] = pd.read_csv(currency_path)
            self.logger.info(
                f"Loaded currency map: {len(ref_maps['currency_map'])} rows from {currency_path}"
            )
        except Exception as e:
            warning = SOVALogger.warn_rule_skipped(
                self.logger, "R4",
                f"Currency map file not available ({currency_path}): {e}"
            )
            self.warnings.append(warning)

        # ── Geo Policy (R2) ──
        geo_path = inputs_config.get("geo_policy", "")
        try:
            ref_maps["geo_policy"] = pd.read_csv(geo_path)
            self.logger.info(
                f"Loaded geo policy: {len(ref_maps['geo_policy'])} rows from {geo_path}"
            )
        except Exception as e:
            warning = SOVALogger.warn_rule_skipped(
                self.logger, "R2",
                f"Geo policy file not available ({geo_path}): {e}"
            )
            self.warnings.append(warning)

        return ref_maps

    # ──────────────────────────────────────────────
    # Validation
    # ──────────────────────────────────────────────

    def validate_mandatory_columns(
        self, df: pd.DataFrame, required_cols: list[str]
    ) -> None:
        """
        Check that every column in required_cols exists in the DataFrame.
        If any column is absent, raises MandatoryColumnMissingError
        with the list of missing columns. Sole enforcement point for
        Section 3.3's "halt and raise" requirement.
        """
        existing_cols = set(df.columns)
        missing = [col for col in required_cols if col not in existing_cols]
        if missing:
            self.logger.error(f"Mandatory columns missing: {missing}")
            raise MandatoryColumnMissingError(missing)
        self.logger.info("All mandatory columns validated successfully")

    # ──────────────────────────────────────────────
    # Row-Level Rejection
    # ──────────────────────────────────────────────

    def reject_null_so_ids(
        self, df: pd.DataFrame
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Split the DataFrame into valid rows (non-null SO ID) and
        rejected rows (null SO ID). Both are returned. The orchestrator
        logs the rejected rows and proceeds with only valid rows.
        """
        so_id_col = "SO ID"
        mask_valid = df[so_id_col].notna() & (df[so_id_col].astype(str).str.strip() != "")
        valid_df = df[mask_valid].copy()
        rejected_df = df[~mask_valid].copy()

        if len(rejected_df) > 0:
            self.logger.warning(
                f"Rejected {len(rejected_df)} rows with null/empty SO ID"
            )
            for idx in rejected_df.index:
                warning = SOVALogger.log_rejected_row(
                    self.logger, None, f"Null or empty SO ID at row index {idx}"
                )
                self.warnings.append(warning)

        self.logger.info(
            f"SO ID validation: {len(valid_df)} valid, {len(rejected_df)} rejected"
        )
        return valid_df, rejected_df

    def parse_date_fields(
        self, df: pd.DataFrame, date_cols: Optional[list[str]] = None
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Attempts pd.to_datetime() coercion on each date column with errors='coerce'.
        Rows where R1-critical date columns fail to parse are moved to an excluded
        set and logged. These rows are excluded from R1 only — they still flow
        through R2–R5.

        Returns (clean_df with parsed dates, excluded_df for R1).
        """
        if date_cols is None:
            date_cols = DATE_COLUMNS

        # Filter to only columns that exist in the DataFrame
        existing_date_cols = [col for col in date_cols if col in df.columns]

        # Parse all date columns with coerce
        for col in existing_date_cols:
            df[col] = pd.to_datetime(df[col], errors="coerce")

        # R1-critical columns: both must be parseable for R1 evaluation
        r1_critical = ["Expected Billing Start Date"]
        # Also need the request date field (whichever is configured)
        r1_date_cols = [c for c in r1_critical if c in df.columns]

        # Rows excluded from R1: any R1-critical date is NaT after coercion
        if r1_date_cols:
            r1_mask_invalid = df[r1_date_cols].isna().any(axis=1)
            excluded_df = df[r1_mask_invalid].copy()
            clean_df = df.copy()  # All rows still flow through R2-R5

            if len(excluded_df) > 0:
                self.logger.warning(
                    f"Excluded {len(excluded_df)} rows from R1 due to unparseable dates"
                )
                for idx in excluded_df.index:
                    so_id = str(df.at[idx, "SO ID"]) if pd.notna(df.at[idx, "SO ID"]) else None
                    for col in r1_date_cols:
                        if pd.isna(excluded_df.at[idx, col]):
                            warning = SOVALogger.log_date_parse_exclusion(
                                self.logger, so_id, col
                            )
                            self.warnings.append(warning)
        else:
            clean_df = df.copy()
            excluded_df = pd.DataFrame()

        return clean_df, excluded_df
