"""
normalizer.py — Data Normalizer for SOVA Agent

Takes clean DataFrames from ingestion and produces consistent, rule-ready data.
All normalization is non-destructive — original fields are preserved;
normalized versions are added as new columns with a _norm suffix.
"""

import logging
from typing import Optional

import pandas as pd

from agents.sova_agent.schema import (
    COLUMN_MAP,
    RuleContext,
    SORecord,
)
from agents.sova_agent.logger import SOVALogger


class DataNormalizer:
    """
    Normalizes ingested data for consistent rule evaluation.
    Non-destructive: original fields preserved, normalized versions
    added with _norm suffix.
    """

    def __init__(self, config: dict):
        self.logger = SOVALogger.get_logger("normalizer")
        self.config = config
        self.location_aliases = config.get("location_aliases", {})

    # ──────────────────────────────────────────────
    # Date Normalization
    # ──────────────────────────────────────────────

    def normalize_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Convert all date columns to timezone-naive UTC datetime objects.
        Ensures all date arithmetic downstream is in the same time zone.
        """
        date_cols = [
            "SO Creation Date",
            "SO Submission Date",
            "Expected Billing Start Date",
            "SO Start Date",
            "SO End Date",
        ]
        for col in date_cols:
            if col in df.columns:
                # Remove timezone info if present (make naive UTC)
                if hasattr(df[col], "dt") and df[col].dt.tz is not None:
                    df[col] = df[col].dt.tz_localize(None)
        self.logger.info("Date fields normalized to timezone-naive UTC")
        return df

    # ──────────────────────────────────────────────
    # Location Normalization (R2)
    # ──────────────────────────────────────────────

    def standardize_location_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Strip whitespace, uppercase, and resolve known aliases for
        country/city/geo fields. Prevents false positives in R2.
        """
        location_cols = [
            "Hiring Geolocation",
            "Work Location Country",
            "Work Location City",
            "Onsite/Offshore",
        ]
        for col in location_cols:
            if col in df.columns:
                norm_col = f"{col}_norm"
                df[norm_col] = (
                    df[col]
                    .astype(str)
                    .str.strip()
                    .str.upper()
                )
                # Replace NaN-strings
                df.loc[df[col].isna(), norm_col] = None

        # Resolve country aliases for Work Location Country
        wlc_norm = "Work Location Country_norm"
        if wlc_norm in df.columns:
            df[wlc_norm] = df[wlc_norm].map(
                lambda x: self.location_aliases.get(x, x) if x else None
            )

        self.logger.info("Location fields standardized")
        return df

    # ──────────────────────────────────────────────
    # Cluster Normalization (R3)
    # ──────────────────────────────────────────────

    def standardize_cluster_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize casing and spacing for ClusterGroup values.
        """
        col = "Cluster Group"
        if col in df.columns:
            norm_col = f"{col}_norm"
            df[norm_col] = (
                df[col]
                .astype(str)
                .str.strip()
                .str.upper()
            )
            df.loc[df[col].isna(), norm_col] = None

        self.logger.info("Cluster fields standardized")
        return df

    # ──────────────────────────────────────────────
    # Currency Normalization (R4)
    # ──────────────────────────────────────────────

    def standardize_currency_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Uppercase currency codes, strip whitespace.
        """
        col = "Budgetted CTC Range Currency"
        if col in df.columns:
            norm_col = f"{col}_norm"
            df[norm_col] = (
                df[col]
                .astype(str)
                .str.strip()
                .str.upper()
            )
            df.loc[df[col].isna(), norm_col] = None

        self.logger.info("Currency fields standardized")
        return df

    # ──────────────────────────────────────────────
    # Build Rule Context
    # ──────────────────────────────────────────────

    def build_rule_context(
        self,
        ref_maps: dict,
        ris_df: Optional[pd.DataFrame],
    ) -> RuleContext:
        """
        Assemble the RuleContext dataclass. Converts each reference CSV
        into an indexed lookup structure for O(1) lookups during rule evaluation.
        """
        context = RuleContext()

        # ── Cluster Map: {psid_upper: cluster_group_upper} ──
        cluster_df = ref_maps.get("cluster_map")
        if cluster_df is not None:
            try:
                # Expect columns: PSID, ClusterGroup (or similar)
                psid_col = self._find_column(cluster_df, ["PSID", "psid", "Psid", "PSID of Hiring Manager"])
                cluster_col = self._find_column(cluster_df, ["ClusterGroup", "Cluster Group", "cluster_group", "Cluster"])
                if psid_col and cluster_col:
                    context.cluster_map = {
                        str(row[psid_col]).strip().upper(): str(row[cluster_col]).strip().upper()
                        for _, row in cluster_df.iterrows()
                        if pd.notna(row[psid_col]) and pd.notna(row[cluster_col])
                    }
                    self.logger.info(f"Cluster map built: {len(context.cluster_map)} entries")
                else:
                    self.logger.warning("Cluster map loaded but required columns not found")
            except Exception as e:
                self.logger.warning(f"Failed to build cluster map lookup: {e}")

        # ── Currency Map: {country_upper: currency_upper} ──
        currency_df = ref_maps.get("currency_map")
        if currency_df is not None:
            try:
                country_col = self._find_column(currency_df, ["Country", "country", "Work Location Country"])
                currency_col = self._find_column(currency_df, ["Currency", "currency", "Approved Currency", "Recommended Currency"])
                if country_col and currency_col:
                    context.currency_map = {
                        str(row[country_col]).strip().upper(): str(row[currency_col]).strip().upper()
                        for _, row in currency_df.iterrows()
                        if pd.notna(row[country_col]) and pd.notna(row[currency_col])
                    }
                    self.logger.info(f"Currency map built: {len(context.currency_map)} entries")
                else:
                    self.logger.warning("Currency map loaded but required columns not found")
            except Exception as e:
                self.logger.warning(f"Failed to build currency map lookup: {e}")

        # ── Geo Policy: frozenset of (hiring_geo, onsite_offshore, work_country) ──
        geo_df = ref_maps.get("geo_policy")
        if geo_df is not None:
            try:
                geo_col = self._find_column(geo_df, ["HiringGeo", "Hiring Geolocation", "hiring_geo", "Hiring Geo"])
                oo_col = self._find_column(geo_df, ["OnsiteOffshore", "Onsite/Offshore", "onsite_offshore", "Onsite Offshore"])
                wlc_col = self._find_column(geo_df, ["WorkLocationCountry", "Work Location Country", "work_location_country", "Work Country"])
                if geo_col and oo_col and wlc_col:
                    triples = set()
                    for _, row in geo_df.iterrows():
                        if all(pd.notna(row[c]) for c in [geo_col, oo_col, wlc_col]):
                            triples.add((
                                str(row[geo_col]).strip().upper(),
                                str(row[oo_col]).strip().upper(),
                                str(row[wlc_col]).strip().upper(),
                            ))
                    context.geo_policy = frozenset(triples)
                    self.logger.info(f"Geo policy built: {len(context.geo_policy)} valid triples")
                else:
                    self.logger.warning("Geo policy loaded but required columns not found")
            except Exception as e:
                self.logger.warning(f"Failed to build geo policy lookup: {e}")

        # ── RIS Lookup: {so_id: ris_record_dict} ──
        if ris_df is not None:
            try:
                ris_id_col = self._find_column(ris_df, ["SO ID", "so_id", "SOID"])
                if ris_id_col:
                    context.ris_lookup = {
                        str(row[ris_id_col]).strip(): row.to_dict()
                        for _, row in ris_df.iterrows()
                        if pd.notna(row[ris_id_col])
                    }
                    self.logger.info(f"RIS lookup built: {len(context.ris_lookup)} entries")
            except Exception as e:
                self.logger.warning(f"Failed to build RIS lookup: {e}")

        # ── Approved Cluster Parents ──
        rules_config = self.config.get("rules", {}).get("r3", {})
        context.approved_cluster_parents = rules_config.get("approved_parents", {})

        return context

    # ──────────────────────────────────────────────
    # DataFrame → SORecord Conversion
    # ──────────────────────────────────────────────

    @staticmethod
    def df_to_so_records(df: pd.DataFrame) -> list[SORecord]:
        """
        Convert a DataFrame to a list of SORecord objects for rule evaluation.
        """
        records = []
        for _, row in df.iterrows():
            record = SORecord()
            for logical_name, excel_name in COLUMN_MAP.items():
                if excel_name in df.columns:
                    value = row[excel_name]
                    # Handle NaN/NaT → None
                    if pd.isna(value):
                        value = None
                    elif logical_name in ("positions",) and value is not None:
                        try:
                            value = int(value)
                        except (ValueError, TypeError):
                            value = None
                    elif logical_name in ("budgetted_ctc_min", "budgetted_ctc_max") and value is not None:
                        try:
                            value = float(value)
                        except (ValueError, TypeError):
                            value = None
                    setattr(record, logical_name, value)
            records.append(record)
        return records

    # ──────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────

    @staticmethod
    def _find_column(df: pd.DataFrame, candidates: list[str]) -> Optional[str]:
        """
        Find the first column name from candidates that exists in the DataFrame.
        """
        for col in candidates:
            if col in df.columns:
                return col
        return None
