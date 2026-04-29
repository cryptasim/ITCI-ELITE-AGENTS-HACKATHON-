-- ──────────────────────────────────────────────
-- SOVA Agent — PostgreSQL DDL
-- All tables use IF NOT EXISTS for idempotent execution.
-- ──────────────────────────────────────────────

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ── Run Log: one row per agent run ──
CREATE TABLE IF NOT EXISTS sova_run_log (
    run_id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_timestamp   TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    input_file      TEXT NOT NULL,
    so_count        INTEGER NOT NULL DEFAULT 0,
    exception_count INTEGER NOT NULL DEFAULT 0,
    rules_skipped   JSONB DEFAULT '[]'::jsonb,
    output_file     TEXT,
    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'SUCCESS', 'PARTIAL', 'FAILED'))
);

-- ── Exceptions: one row per flagged exception ──
CREATE TABLE IF NOT EXISTS sova_exceptions (
    exception_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_id              UUID NOT NULL REFERENCES sova_run_log(run_id) ON DELETE CASCADE,
    so_id               TEXT,
    so_number           TEXT,
    project_code        TEXT,
    customer_name       TEXT,
    status              TEXT,
    rule_id             VARCHAR(10),
    rule_name           TEXT,
    severity            VARCHAR(10),
    exception_reason    TEXT,
    recommended_action  TEXT,
    validity_indicator  VARCHAR(20),
    run_date            TEXT,
    created_at          TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sova_exceptions_run_id ON sova_exceptions(run_id);
CREATE INDEX IF NOT EXISTS idx_sova_exceptions_so_id ON sova_exceptions(so_id);
CREATE INDEX IF NOT EXISTS idx_sova_exceptions_severity ON sova_exceptions(severity);

-- ── Warnings: rule-skip and rejection warnings ──
CREATE TABLE IF NOT EXISTS sova_warnings (
    warning_id    UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_id        UUID NOT NULL REFERENCES sova_run_log(run_id) ON DELETE CASCADE,
    warning_type  VARCHAR(30),
    rule_id       VARCHAR(10),
    so_id         TEXT,
    message       TEXT,
    timestamp     TEXT,
    created_at    TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sova_warnings_run_id ON sova_warnings(run_id);

-- ── Config Snapshots: JSON snapshot per run for reproducibility ──
CREATE TABLE IF NOT EXISTS sova_config_snapshots (
    snapshot_id  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_id       UUID NOT NULL REFERENCES sova_run_log(run_id) ON DELETE CASCADE,
    config_json  JSONB NOT NULL,
    created_at   TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
