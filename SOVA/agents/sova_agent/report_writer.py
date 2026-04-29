"""
report_writer.py — Excel Report Generation for SOVA Agent

Produces the final Excel output using openpyxl for full control
over column ordering and cell formatting.
"""

import os
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from agents.sova_agent.schema import ExceptionRecord, OUTPUT_COLUMNS
from agents.sova_agent.logger import SOVALogger


# Severity color map
SEVERITY_FILLS = {
    "HIGH": PatternFill(start_color="FF4444", end_color="FF4444", fill_type="solid"),
    "MEDIUM": PatternFill(start_color="FFA500", end_color="FFA500", fill_type="solid"),
    "LOW": PatternFill(start_color="4CAF50", end_color="4CAF50", fill_type="solid"),
}

HEADER_FILL = PatternFill(start_color="1A237E", end_color="1A237E", fill_type="solid")
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
DATA_FONT = Font(name="Calibri", size=10)
THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)

# Mapping from output column name to ExceptionRecord field name
COLUMN_TO_FIELD = {
    "SO ID": "so_id",
    "SO Number": "so_number",
    "Project Code": "project_code",
    "Customer Name": "customer_name",
    "Status": "status",
    "Rule ID": "rule_id",
    "Rule Name": "rule_name",
    "Severity": "severity",
    "Exception Reason": "exception_reason",
    "Recommended Action": "recommended_action",
    "Validity Indicator": "validity_indicator",
    "SO Creation Date": "so_creation_date",
    "SO Submission Date": "so_submission_date",
    "Expected Billing Start Date": "expected_billing_start_date",
    "Date Gap (Days)": "date_gap_days",
    "Hiring Geolocation": "hiring_geolocation",
    "Onsite/Offshore": "onsite_offshore",
    "Work Location Country": "work_location_country",
    "SO Cluster Group": "so_cluster_group",
    "Manager Cluster Group": "manager_cluster_group",
    "PSID of Hiring Manager": "psid_hiring_manager",
    "Budgetted CTC Range Currency": "budgetted_ctc_range_currency",
    "Recommended Currency": "recommended_currency",
    "Description Quality Flag": "description_quality_flag",
    "Run Date": "run_date",
}


class ReportWriter:

    def __init__(self):
        self.logger = SOVALogger.get_logger("report_writer")

    def write_report(
        self, exceptions: list[ExceptionRecord], output_dir: str
    ) -> str:
        """
        Create workbook, write SOVA_Exceptions sheet, apply formatting, save.
        Returns the full file path.
        """
        os.makedirs(output_dir, exist_ok=True)
        filepath = self._timestamp_filename(output_dir)

        wb = Workbook()
        ws = wb.active
        ws.title = "SOVA_Exceptions"

        self._apply_schema(ws, exceptions)
        self._apply_formatting(ws)

        wb.save(filepath)
        self.logger.info(f"Report written: {filepath} ({len(exceptions)} rows)")
        return filepath

    def _apply_schema(self, ws, exceptions: list[ExceptionRecord]) -> None:
        """
        Write header row and exception rows. Column ordering enforced by
        OUTPUT_COLUMNS list. None → "N/A" at write time.
        """
        # Header row
        for col_idx, col_name in enumerate(OUTPUT_COLUMNS, 1):
            ws.cell(row=1, column=col_idx, value=col_name)

        # Data rows
        for row_idx, exc in enumerate(exceptions, 2):
            for col_idx, col_name in enumerate(OUTPUT_COLUMNS, 1):
                field_name = COLUMN_TO_FIELD.get(col_name, "")
                value = getattr(exc, field_name, "N/A") if field_name else "N/A"
                # None → "N/A" substitution (the only place this occurs)
                if value is None or str(value).strip() == "":
                    value = "N/A"
                ws.cell(row=row_idx, column=col_idx, value=str(value))

    def _apply_formatting(self, ws) -> None:
        """
        Apply formatting: bold header, auto-width, severity color coding.
        Cosmetic only — does not affect data.
        """
        # Header formatting
        for col_idx in range(1, len(OUTPUT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = THIN_BORDER

        # Find severity column index
        severity_col = None
        for idx, name in enumerate(OUTPUT_COLUMNS, 1):
            if name == "Severity":
                severity_col = idx
                break

        # Data row formatting
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(OUTPUT_COLUMNS)):
            for cell in row:
                cell.font = DATA_FONT
                cell.border = THIN_BORDER
                cell.alignment = Alignment(vertical="center", wrap_text=True)

            # Severity color coding
            if severity_col and row:
                sev_cell = row[severity_col - 1]
                sev_value = str(sev_cell.value).upper()
                if sev_value in SEVERITY_FILLS:
                    sev_cell.fill = SEVERITY_FILLS[sev_value]
                    sev_cell.font = Font(name="Calibri", bold=True, color="FFFFFF", size=10)

        # Auto-column width
        for col_idx in range(1, len(OUTPUT_COLUMNS) + 1):
            max_len = 0
            col_letter = get_column_letter(col_idx)
            for row in ws.iter_rows(min_col=col_idx, max_col=col_idx):
                for cell in row:
                    if cell.value:
                        max_len = max(max_len, len(str(cell.value)))
            ws.column_dimensions[col_letter].width = min(max_len + 4, 50)

        # Freeze top row
        ws.freeze_panes = "A2"

    def _timestamp_filename(self, output_dir: str) -> str:
        """Generate timestamped file path."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        return os.path.join(output_dir, f"SOVA_ValidityReport_{ts}.xlsx")
