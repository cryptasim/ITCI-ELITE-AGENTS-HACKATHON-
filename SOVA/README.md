# SOVA Agent — Service Order Validity Agent

> **An intelligent, rule-based validation engine** that evaluates Service Order (SO) data against 5 business rules, generates exception reports, persists audit trails, and dispatches alerts.

---

## Architecture

```
agents/sova_agent/
├── agent.py              ← Orchestrator (20-step lifecycle)
├── schema.py             ← Data contracts, enums, constants
├── ingestion.py          ← Data loading + validation
├── normalizer.py         ← Field normalization + context building
├── exception_builder.py  ← Exception aggregation + validity indicators
├── report_writer.py      ← Excel output generation
├── db_manager.py         ← PostgreSQL persistence layer
├── alert.py              ← Alert/notification dispatcher
├── logger.py             ← Structured logging wrapper
└── rule_engine/
    ├── base_rule.py      ← Abstract base class for all rules
    ├── r1_billing_date.py    ← R1: Billing Date Gap (HIGH)
    ├── r2_geo_location.py    ← R2: Geo Consistency (MEDIUM)
    ├── r3_cluster_group.py   ← R3: Cluster Match (MEDIUM)
    ├── r4_currency.py        ← R4: Currency Alignment (MEDIUM)
    └── r5_jd_quality.py      ← R5: JD Quality Heuristics (LOW)
```

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure

Edit `config/config.yaml` to set:
- Input file paths (SO data, RIS data)
- Rule thresholds (R1 gap days, R5 word count)
- Database connection (or leave defaults for file-only mode)
- Output directory

### 3. Run the Agent

```bash
# CLI
python -m agents.sova_agent.agent

# With custom config
python -m agents.sova_agent.agent path/to/config.yaml
```

### 4. Run Tests

```bash
pytest tests/ -v
```

### 5. API (Optional)

```bash
uvicorn api:app --reload --port 8000
```

## Validation Rules

| Rule | Name | Severity | Description |
|------|------|----------|-------------|
| R1 | Billing Date Gap | HIGH | Flags SOs where billing start < 30 days from request or precedes it |
| R2 | Geo Location | MEDIUM | Validates (HiringGeo, Onsite/Offshore, WorkCountry) against policy |
| R3 | Cluster Group | MEDIUM | Checks SO cluster matches hiring manager's cluster via PSID |
| R4 | Currency | MEDIUM | Validates budgeted currency matches work location country |
| R5 | JD Quality | LOW | Heuristic checks: word count, required fields, specificity |

## Key Design Constraints

| ID | Constraint | Enforcement |
|----|-----------|-------------|
| TC1 | Read-Only | No write to source data |
| TC2 | No AI/LLM | R5 uses pure Python string analysis |
| TC3 | Configurable refs | All maps from config.yaml paths |
| TC4 | Input format lock | Original column names preserved |
| TC5 | Graceful degradation | Missing ref files → rule skipped with warning |
| FC1 | Advisory only | Never modifies SO data |
| FC2 | Rule fidelity | Isolated rules, config-driven thresholds |
| FC3 | Schema compliance | Fixed column order, None→"N/A" |

## Output

- **Excel Report**: `output/SOVA_ValidityReport_YYYYMMDD_HHMMSS.xlsx`
  - Sheet: `SOVA_Exceptions`
  - Severity color coding (Red/Amber/Green)
  - All 25 columns per Section 6.2
- **Alert File**: `output/SOVA_Alert_YYYYMMDD_HHMMSS.json`
- **Logs**: `logs/sova_run_YYYYMMDD_HHMMSS.log`

## Configuration Reference

See `config/config.yaml` for all configurable parameters including:
- `rules.r1.request_date_field` — Toggle between SO Creation/Submission Date
- `rules.r1.gap_threshold_days` — Default: 30
- `rules.r5.min_word_count` — Default: 50
- `rules.r5.placeholder_keywords` — List of flagged terms
- `database.*` — PostgreSQL connection (password via env var)
