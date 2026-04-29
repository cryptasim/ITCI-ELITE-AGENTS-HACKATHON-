"""
test_ingestion.py — Unit Tests for Data Ingestion Engine

Tests mandatory column validation, null SO ID rejection, and date parsing.
"""

import os
import pytest
import pandas as pd
from datetime import datetime
from openpyxl import Workbook

# Ensure project root is on path
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents.sova_agent.ingestion import DataIngestionEngine
from agents.sova_agent.schema import MandatoryColumnMissingError, MANDATORY_SO_COLUMNS


@pytest.fixture
def engine():
    return DataIngestionEngine()


@pytest.fixture
def sample_so_df():
    """Create a sample SO DataFrame with all mandatory columns."""
    return pd.DataFrame({
        "SO ID": ["SO001", "SO002", "SO003", None, "SO005"],
        "SO Number": ["SN001", "SN002", "SN003", "SN004", "SN005"],
        "Project Code": ["P01", "P02", "P03", "P04", "P05"],
        "Customer Name": ["Cust A", "Cust B", "Cust C", "Cust D", "Cust E"],
        "Status": ["Active", "Active", "Active", "Active", "Active"],
        "SO Creation Date": ["2025-01-01", "2025-02-01", "invalid-date", "2025-04-01", "2025-05-01"],
        "SO Submission Date": ["2025-01-02", "2025-02-02", "2025-03-02", "2025-04-02", "2025-05-02"],
        "Expected Billing Start Date": ["2025-01-10", "2025-02-05", "2025-03-15", "2025-04-10", None],
        "Hiring Geolocation": ["INDIA", "US", "EUROPE", "APAC", "INDIA"],
        "Onsite/Offshore": ["OFFSHORE", "ONSITE", "ONSITE", "ONSITE", "OFFSHORE"],
        "Work Location Country": ["IN", "US", "GB", "SG", "IN"],
        "Cluster Group": ["ENGINEERING", "CONSULTING", "DIGITAL", "INFRA", "BPO"],
        "PSID of Hiring Manager": ["PSM001", "PSM003", "PSM004", "PSM005", "PSM006"],
        "Budgetted CTC Range Currency": ["INR", "USD", "GBP", "SGD", "INR"],
        "Description": ["A detailed JD", "Short", "Another JD", "TBD", "Full JD text with details"],
    })


@pytest.fixture
def sample_xlsx(tmp_path, sample_so_df):
    """Write sample data to an actual Excel file."""
    filepath = os.path.join(str(tmp_path), "test_so.xlsx")
    sample_so_df.to_excel(filepath, index=False, engine="openpyxl")
    return filepath


class TestValidateMandatoryColumns:

    def test_all_columns_present(self, engine, sample_so_df):
        """No exception when all mandatory columns exist."""
        engine.validate_mandatory_columns(sample_so_df, MANDATORY_SO_COLUMNS)

    def test_missing_columns_raises(self, engine):
        """MandatoryColumnMissingError raised when columns are missing."""
        df = pd.DataFrame({"SO ID": [1], "Status": ["Active"]})
        with pytest.raises(MandatoryColumnMissingError) as exc_info:
            engine.validate_mandatory_columns(df, MANDATORY_SO_COLUMNS)
        assert len(exc_info.value.missing_columns) > 0


class TestRejectNullSOIDs:

    def test_splits_correctly(self, engine, sample_so_df):
        """Rows with null SO ID are rejected."""
        valid, rejected = engine.reject_null_so_ids(sample_so_df)
        assert len(rejected) == 1  # One null SO ID
        assert len(valid) == 4
        assert None not in valid["SO ID"].values

    def test_all_valid(self, engine):
        """No rejections when all SO IDs are present."""
        df = pd.DataFrame({"SO ID": ["A", "B", "C"]})
        valid, rejected = engine.reject_null_so_ids(df)
        assert len(valid) == 3
        assert len(rejected) == 0


class TestParseDateFields:

    def test_parses_valid_dates(self, engine, sample_so_df):
        """Valid dates are parsed successfully."""
        clean_df, excluded = engine.parse_date_fields(sample_so_df)
        assert len(clean_df) == 5  # All rows remain (R2-R5 still use them)

    def test_identifies_unparseable(self, engine, sample_so_df):
        """Rows with unparseable R1-critical dates are identified."""
        clean_df, excluded = engine.parse_date_fields(sample_so_df)
        # Row with None Expected Billing Start Date should be excluded from R1
        assert len(excluded) >= 1


class TestLoadSOData:

    def test_loads_valid_file(self, engine, sample_xlsx):
        """Successfully loads a valid Excel file."""
        df = engine.load_so_data(sample_xlsx)
        assert len(df) == 5
        assert "SO ID" in df.columns

    def test_missing_file_raises(self, engine):
        """FileNotFoundError for nonexistent file."""
        with pytest.raises(FileNotFoundError):
            engine.load_so_data("/nonexistent/path.xlsx")


class TestLoadReferenceFiles:

    def test_missing_files_graceful(self, engine):
        """Missing reference files return None without crashing (TC5)."""
        config = {
            "inputs": {
                "cluster_map": "/nonexistent/cluster.csv",
                "currency_map": "/nonexistent/currency.csv",
                "geo_policy": "/nonexistent/geo.csv",
            }
        }
        ref_maps = engine.load_reference_files(config)
        assert ref_maps["cluster_map"] is None
        assert ref_maps["currency_map"] is None
        assert ref_maps["geo_policy"] is None
        assert len(engine.warnings) == 3  # One warning per missing file
