"""
alert.py — Alert/Notification Dispatcher for SOVA Agent

Produces structured alert payloads routed to file or email.
Default channel is file (JSON) — no external service calls (TC2).
"""

import json
import os
import smtplib
from datetime import datetime, timezone
from email.mime.text import MIMEText
from typing import Optional

from agents.sova_agent.schema import ExceptionRecord, RunMetadata, Severity
from agents.sova_agent.logger import SOVALogger


class AlertDispatcher:

    def __init__(self, config: dict):
        self.logger = SOVALogger.get_logger("alert")
        self.config = config
        self.alert_channel = config.get("output", {}).get("alert_channel", "file")

    def dispatch_alerts(
        self,
        exceptions: list[ExceptionRecord],
        run_metadata: RunMetadata,
    ) -> Optional[str]:
        """
        Filter exceptions by severity, format payload, route to channel.
        Returns the alert file path (if file channel) or None.
        """
        payload = self._format_alert_payload(exceptions, run_metadata)

        if self.alert_channel == "email":
            smtp_config = self.config.get("alert", {}).get("smtp", {})
            if smtp_config:
                self._send_email_alert(payload, smtp_config)
            else:
                self.logger.warning("Email alert configured but SMTP settings missing — falling back to file")
                return self._write_alert_to_file(payload, self.config.get("output", {}).get("directory", "output"))
        else:
            output_dir = self.config.get("output", {}).get("directory", "output")
            return self._write_alert_to_file(payload, output_dir)

        return None

    def _format_alert_payload(
        self, exceptions: list[ExceptionRecord], run_metadata: RunMetadata
    ) -> dict:
        """
        Produce structured alert payload: run summary, exception counts,
        HIGH severity SO IDs, output file path, recommended next actions.
        """
        # Count by severity
        severity_counts = {}
        high_so_ids = []
        for exc in exceptions:
            sev = exc.severity
            severity_counts[sev] = severity_counts.get(sev, 0) + 1
            if sev == Severity.HIGH.value:
                high_so_ids.append(exc.so_id)

        # Deduplicate
        high_so_ids = sorted(set(high_so_ids))

        # Group by rule
        rule_counts = {}
        for exc in exceptions:
            rule_counts[exc.rule_id] = rule_counts.get(exc.rule_id, 0) + 1

        payload = {
            "alert_timestamp": datetime.now(timezone.utc).isoformat(),
            "run_summary": {
                "run_id": run_metadata.run_id,
                "run_timestamp": str(run_metadata.run_timestamp),
                "input_file": run_metadata.input_file,
                "total_so_evaluated": run_metadata.so_count,
                "total_exceptions": run_metadata.exception_count,
                "status": run_metadata.status,
            },
            "exception_summary": {
                "by_severity": severity_counts,
                "by_rule": rule_counts,
                "high_severity_so_ids": high_so_ids,
            },
            "output_file": run_metadata.output_file,
            "recommended_actions": [
                "Review all HIGH severity exceptions immediately",
                "Verify MEDIUM severity exceptions with respective RMs",
                "Address LOW severity JD quality issues before next review cycle",
            ],
        }
        return payload

    def _write_alert_to_file(self, payload: dict, output_dir: str) -> str:
        """Write alert as JSON file alongside the Excel report."""
        os.makedirs(output_dir, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(output_dir, f"SOVA_Alert_{ts}.json")

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, default=str)

        self.logger.info(f"Alert written to: {filepath}")
        return filepath

    def _send_email_alert(self, payload: dict, smtp_config: dict) -> None:
        """Optional email channel. Only called if SMTP config is present."""
        try:
            password_env = smtp_config.get("password_env_var", "SOVA_SMTP_PASSWORD")
            password = os.environ.get(password_env, "")

            subject = (
                f"SOVA Alert: {payload['run_summary']['total_exceptions']} "
                f"exceptions found — Run {payload['run_summary']['run_id']}"
            )
            body = json.dumps(payload, indent=2, default=str)

            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"] = smtp_config.get("from_address", "sova@example.com")
            msg["To"] = ", ".join(smtp_config.get("to_addresses", []))

            with smtplib.SMTP(smtp_config.get("host"), smtp_config.get("port", 587)) as server:
                server.starttls()
                server.login(smtp_config.get("username", ""), password)
                server.send_message(msg)

            self.logger.info("Email alert sent successfully")
        except Exception as e:
            self.logger.error(f"Failed to send email alert: {e}")
