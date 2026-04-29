"""
test_report.py — Unit Tests for Report Writer

Tests output file creation, sheet naming, column order, and no blank cells.
"""

import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents.sova_agent.schema import ExceptionRecord, OUTPUT_COLUMNS
from agents.sova_agent.report_writer import ReportWriter


@pytest.fixture
def sample_exceptions():
    return [
        ExceptionRecord(
            so_id="SO001", rule_id="R1", rule_name="Billing Date Gap Check",
            severity="HIGH", exception_reason="Gap too short",
            validity_indicator="INVALID", date_gap_days="15",
            so_creation_date="2025-01-01", expected_billing_start_date="2025-01-16",
        ),
        ExceptionRecord(
            so_id="SO002", rule_id="R4", rule_name="Currency Alignment Check",
            severity="MEDIUM", exception_reason="Currency mismatch",
            validity_indicator="REVIEW", budgetted_ctc_range_currency="USD",
            recommended_currency="INR",
        ),
        ExceptionRecord(
            so_id="SO003", rule_id="R5", rule_name="JD Quality Check",
            severity="LOW", exception_reason="Short JD",
            validity_indicator="ADVISORY", description_quality_flag="Word count: 5",
        ),
    ]


@pytest.fixture
def writer():
    return ReportWriter()


class TestReportWriter:

    def test_creates_output_file(self, writer, sample_exceptions, tmp_path):
        """Report file is created successfully."""
        output_dir = str(tmp_path)
        filepath = writer.write_report(sample_exceptions, output_dir)
        assert os.path.exists(filepath)
        assert filepath.endswith(".xlsx")

    def test_sheet_name(self, writer, sample_exceptions, tmp_path):
        """Sheet is named exactly SOVA_Exceptions."""
        from openpyxl import load_workbook
        filepath = writer.write_report(sample_exceptions, str(tmp_path))
        wb = load_workbook(filepath)
        assert "SOVA_Exceptions" in wb.sheetnames

    def test_column_order(self, writer, sample_exceptions, tmp_path):
        """Columns match the fixed OUTPUT_COLUMNS order."""
        from openpyxl import load_workbook
        filepath = writer.write_report(sample_exceptions, str(tmp_path))
        wb = load_workbook(filepath)
        ws = wb["SOVA_Exceptions"]
        header_row = [cell.value for cell in ws[1]]
        assert header_row == OUTPUT_COLUMNS

    def test_no_blank_cells(self, writer, sample_exceptions, tmp_path):
        """No cell value is blank — all nulls are 'N/A'."""
        from openpyxl import load_workbook
        filepath = writer.write_report(sample_exceptions, str(tmp_path))
        wb = load_workbook(filepath)
        ws = wb["SOVA_Exceptions"]
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(OUTPUT_COLUMNS)):
            for cell in row:
                assert cell.value is not None, f"Blank cell at {cell.coordinate}"
                assert str(cell.value).strip() != "", f"Empty string at {cell.coordinate}"

    def test_severity_count(self, writer, sample_exceptions, tmp_path):
        """Correct number of data rows written."""
        from openpyxl import load_workbook
        filepath = writer.write_report(sample_exceptions, str(tmp_path))
        wb = load_workbook(filepath)
        ws = wb["SOVA_Exceptions"]
        data_rows = ws.max_row - 1  # Exclude header
        assert data_rows == len(sample_exceptions)

    def test_empty_exceptions(self, writer, tmp_path):
        """Report can be generated with zero exceptions."""
        filepath = writer.write_report([], str(tmp_path))
        assert os.path.exists(filepath)
