"""
logger.py — Structured Logging Wrapper for SOVA Agent

Wraps Python's logging module with a fixed schema so every log line
is parseable. Provides factory method and domain-specific log helpers.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Optional


class SOVALogger:
    """
    Structured logging wrapper for the SOVA agent.
    Every log line follows: [TIMESTAMP] [LEVEL] [MODULE] [SO_ID] MESSAGE
    """

    _loggers: dict[str, logging.Logger] = {}
    _output_dir: str = "logs"
    _log_level: int = logging.INFO

    @classmethod
    def configure(cls, output_dir: str = "logs", level: str = "INFO") -> None:
        """Configure the global logging settings."""
        cls._output_dir = output_dir
        cls._log_level = getattr(logging, level.upper(), logging.INFO)
        os.makedirs(cls._output_dir, exist_ok=True)

    @classmethod
    def get_logger(cls, name: str) -> logging.Logger:
        """
        Factory method. Returns a logger configured with two handlers:
        - StreamHandler for console output
        - FileHandler writing to a timestamped .log file

        Format: [TIMESTAMP] [LEVEL] [MODULE] MESSAGE
        """
        if name in cls._loggers:
            return cls._loggers[name]

        logger = logging.getLogger(f"sova.{name}")
        logger.setLevel(cls._log_level)

        # Prevent duplicate handlers on repeated calls
        if logger.handlers:
            cls._loggers[name] = logger
            return logger

        formatter = logging.Formatter(
            fmt="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(cls._log_level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        # File handler — timestamped log file
        os.makedirs(cls._output_dir, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        log_file = os.path.join(cls._output_dir, f"sova_run_{timestamp}.log")
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(cls._log_level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        cls._loggers[name] = logger
        return logger

    @staticmethod
    def warn_rule_skipped(
        logger: logging.Logger,
        rule_id: str,
        reason: str,
    ) -> dict:
        """
        Emit a WARNING when a rule is skipped due to missing reference data.
        Returns a warning dict for persistence. Satisfies TC5 (Graceful Degradation).
        """
        msg = f"[RULE_SKIPPED] Rule {rule_id} skipped: {reason}"
        logger.warning(msg)
        return {
            "warning_type": "RULE_SKIPPED",
            "rule_id": rule_id,
            "so_id": None,
            "message": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def log_rejected_row(
        logger: logging.Logger,
        so_id: Optional[str],
        reason: str,
    ) -> dict:
        """
        Emit a WARNING for rows rejected during ingestion (null SO ID, etc.).
        Returns a warning dict for persistence.
        """
        display_id = so_id if so_id else "<NULL>"
        msg = f"[ROW_REJECTED] SO {display_id}: {reason}"
        logger.warning(msg)
        return {
            "warning_type": "ROW_REJECTED",
            "rule_id": None,
            "so_id": so_id,
            "message": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def log_date_parse_exclusion(
        logger: logging.Logger,
        so_id: Optional[str],
        column: str,
    ) -> dict:
        """
        Emit a WARNING for rows excluded from R1 due to unparseable dates.
        Returns a warning dict for persistence.
        """
        display_id = so_id if so_id else "<NULL>"
        msg = f"[DATE_EXCLUDED] SO {display_id}: Unparseable date in '{column}' — excluded from R1"
        logger.warning(msg)
        return {
            "warning_type": "DATE_EXCLUDED",
            "rule_id": "R1",
            "so_id": so_id,
            "message": f"Unparseable date in column '{column}'",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def log_run_summary(logger: logging.Logger, run_metadata) -> None:
        """
        Emit an INFO summary at the end of each run with counts.
        """
        logger.info("=" * 60)
        logger.info("SOVA AGENT RUN SUMMARY")
        logger.info("=" * 60)
        logger.info(f"  Run ID:             {run_metadata.run_id}")
        logger.info(f"  Run Timestamp:      {run_metadata.run_timestamp}")
        logger.info(f"  Input File:         {run_metadata.input_file}")
        logger.info(f"  SO Records:         {run_metadata.so_count}")
        logger.info(f"  Rejected Rows:      {run_metadata.rejected_rows}")
        logger.info(f"  Date Exclusions:    {run_metadata.excluded_date_rows}")
        logger.info(f"  Exceptions Found:   {run_metadata.exception_count}")
        logger.info(f"  Rules Skipped:      {len(run_metadata.rules_skipped)}")
        if run_metadata.rules_skipped:
            for skip in run_metadata.rules_skipped:
                logger.info(f"    - {skip['rule_id']}: {skip['message']}")
        logger.info(f"  Output File:        {run_metadata.output_file}")
        logger.info(f"  Status:             {run_metadata.status}")
        logger.info("=" * 60)
