"""
db_manager.py — PostgreSQL Persistence Layer for SOVA Agent

All PostgreSQL interactions. Connection string from env or config.
Gracefully degrades if DB is unavailable.
"""

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from agents.sova_agent.schema import ExceptionRecord, RunMetadata, OUTPUT_COLUMNS
from agents.sova_agent.logger import SOVALogger

# DDL file path relative to project root
DDL_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "schema", "sova_ddl.sql")


class DBManager:

    def __init__(self, config: dict):
        self.logger = SOVALogger.get_logger("db_manager")
        self.config = config.get("database", {})
        self._conn = None

    def get_connection(self):
        """
        Build and return a psycopg2 connection from externalized config.
        Password comes from env var, never hardcoded.
        Returns None if connection fails (graceful degradation).
        """
        if self._conn is not None:
            return self._conn

        try:
            import psycopg2
        except ImportError:
            self.logger.warning("psycopg2 not installed — database persistence disabled")
            return None

        password_env = self.config.get("password_env_var", "SOVA_DB_PASSWORD")
        password = os.environ.get(password_env, "")

        try:
            self._conn = psycopg2.connect(
                host=self.config.get("host", "localhost"),
                port=self.config.get("port", 5432),
                dbname=self.config.get("dbname", "sova_db"),
                user=self.config.get("user", "sova_user"),
                password=password,
            )
            self._conn.autocommit = False
            self.logger.info("Database connection established")
            return self._conn
        except Exception as e:
            self.logger.warning(f"Database connection failed: {e} — persistence disabled")
            return None

    def create_schema(self) -> bool:
        """Execute DDL from sova_ddl.sql. Uses IF NOT EXISTS for safety."""
        conn = self.get_connection()
        if conn is None:
            return False

        try:
            ddl_path = os.path.abspath(DDL_FILE)
            with open(ddl_path, "r") as f:
                ddl_sql = f.read()

            with conn.cursor() as cur:
                cur.execute(ddl_sql)
            conn.commit()
            self.logger.info("Database schema created/verified")
            return True
        except FileNotFoundError:
            self.logger.warning(f"DDL file not found: {DDL_FILE}")
            return False
        except Exception as e:
            self.logger.error(f"Schema creation failed: {e}")
            conn.rollback()
            return False

    def persist_run_log(self, run_metadata: RunMetadata) -> Optional[str]:
        """Insert one row into sova_run_log. Returns run_id."""
        conn = self.get_connection()
        if conn is None:
            return run_metadata.run_id

        run_id = run_metadata.run_id or str(uuid.uuid4())
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sova_run_log
                        (run_id, run_timestamp, input_file, so_count,
                         exception_count, rules_skipped, output_file, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        run_id,
                        run_metadata.run_timestamp or datetime.now(timezone.utc),
                        run_metadata.input_file,
                        run_metadata.so_count,
                        run_metadata.exception_count,
                        json.dumps(run_metadata.rules_skipped),
                        run_metadata.output_file,
                        run_metadata.status,
                    ),
                )
            conn.commit()
            self.logger.info(f"Run log persisted: {run_id}")
            return run_id
        except Exception as e:
            self.logger.error(f"Failed to persist run log: {e}")
            conn.rollback()
            return run_id

    def persist_exceptions(
        self, run_id: str, exceptions: list[ExceptionRecord]
    ) -> bool:
        """Bulk insert exceptions. Single transaction — all or none."""
        conn = self.get_connection()
        if conn is None or not exceptions:
            return False

        try:
            with conn.cursor() as cur:
                for exc in exceptions:
                    exc_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO sova_exceptions
                            (exception_id, run_id, so_id, so_number, project_code,
                             customer_name, status, rule_id, rule_name, severity,
                             exception_reason, recommended_action, validity_indicator,
                             run_date)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        (
                            exc_id, run_id, exc.so_id, exc.so_number,
                            exc.project_code, exc.customer_name, exc.status,
                            exc.rule_id, exc.rule_name, exc.severity,
                            exc.exception_reason, exc.recommended_action,
                            exc.validity_indicator, exc.run_date,
                        ),
                    )
            conn.commit()
            self.logger.info(f"Persisted {len(exceptions)} exceptions for run {run_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to persist exceptions: {e}")
            conn.rollback()
            return False

    def persist_warnings(self, run_id: str, warnings: list[dict]) -> bool:
        """Insert all warning records from the run."""
        conn = self.get_connection()
        if conn is None or not warnings:
            return False

        try:
            with conn.cursor() as cur:
                for w in warnings:
                    cur.execute(
                        """
                        INSERT INTO sova_warnings
                            (warning_id, run_id, warning_type, rule_id,
                             so_id, message, timestamp)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            str(uuid.uuid4()), run_id,
                            w.get("warning_type"), w.get("rule_id"),
                            w.get("so_id"), w.get("message"),
                            w.get("timestamp"),
                        ),
                    )
            conn.commit()
            self.logger.info(f"Persisted {len(warnings)} warnings for run {run_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to persist warnings: {e}")
            conn.rollback()
            return False

    def persist_config_snapshot(self, run_id: str, config: dict) -> bool:
        """Store a JSON snapshot of the config for reproducibility."""
        conn = self.get_connection()
        if conn is None:
            return False

        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sova_config_snapshots (snapshot_id, run_id, config_json)
                    VALUES (%s, %s, %s)
                    """,
                    (str(uuid.uuid4()), run_id, json.dumps(config, default=str)),
                )
            conn.commit()
            return True
        except Exception as e:
            self.logger.error(f"Failed to persist config snapshot: {e}")
            conn.rollback()
            return False

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None
            self.logger.info("Database connection closed")
