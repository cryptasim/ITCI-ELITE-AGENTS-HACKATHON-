"""
r5_jd_quality.py — R5: Job Description Quality Heuristic Check

Pure Python string analysis. NO AI, NO LLM, NO external calls (TC2).
Checks: minimum word count, required fields presence, specificity heuristics.

Severity: LOW
"""

import re
from agents.sova_agent.schema import (
    ExceptionRecord, RuleContext, RuleID, SORecord, Severity,
)
from agents.sova_agent.rule_engine.base_rule import BaseRule


class R5JDQualityRule(BaseRule):

    def __init__(self, config: dict):
        r5 = config.get("rules", {}).get("r5", {})
        self.min_word_count = r5.get("min_word_count", 50)
        self.specificity_ratio = r5.get("specificity_unique_word_ratio", 0.4)
        self.placeholder_keywords = [
            kw.upper() for kw in r5.get("placeholder_keywords", [
                "TBD", "TBC", "N/A", "NA", "TODO", "PLACEHOLDER",
            ])
        ]
        self.require_numeric_exp = r5.get("required_numeric_experience", True)

    @property
    def rule_id(self) -> RuleID:
        return RuleID.R5

    @property
    def rule_name(self) -> str:
        return "JD Quality Check"

    @property
    def severity(self) -> Severity:
        return Severity.LOW

    def evaluate(self, so_record: SORecord, context: RuleContext) -> list[ExceptionRecord]:
        # Primary field is Description; fallback to surrogate text
        text = self._get_jd_text(so_record)
        flags = {}

        # Check 1: Minimum word count
        words = text.split()
        word_count = len(words)
        if word_count < self.min_word_count:
            flags["word_count"] = f"Word count: {word_count} (min {self.min_word_count})"

        # Check 2: Required fields presence
        missing = self._check_required_fields(so_record)
        if missing:
            flags["missing_fields"] = f"Missing: {', '.join(missing)}"

        # Check 3: Specificity
        specificity_issues = self._check_specificity(text)
        if specificity_issues:
            flags.update(specificity_issues)

        if not flags:
            return []

        return [self._build_r5_exception(so_record, flags)]

    def _get_jd_text(self, so_record: SORecord) -> str:
        """Get description text; fall back to surrogate concatenation."""
        desc = so_record.description
        if desc and str(desc).strip() and str(desc).strip().upper() not in ("NONE", "NAN"):
            return str(desc).strip()

        # Surrogate: concatenate available fields
        parts = []
        for field in [
            so_record.job_title, so_record.primary_skill_set,
            so_record.secondary_skill_set, so_record.keywords,
            so_record.project_role, so_record.experience_range,
        ]:
            if field and str(field).strip() and str(field).strip().upper() not in ("NONE", "NAN"):
                parts.append(str(field).strip())
        return " ".join(parts)

    def _check_required_fields(self, so_record: SORecord) -> list[str]:
        """Check presence of required JD fields."""
        missing = []
        field_checks = {
            "Primary Skill Set": so_record.primary_skill_set,
            "Project Role": so_record.project_role,
            "Experience Range": so_record.experience_range,
        }
        for name, value in field_checks.items():
            if not value or str(value).strip() == "" or str(value).strip().upper() in ("NONE", "NAN"):
                missing.append(name)
        return missing

    def _check_specificity(self, text: str) -> dict:
        """Heuristic specificity checks."""
        issues = {}
        if not text:
            return issues

        words = text.lower().split()
        if len(words) > 5:
            unique_ratio = len(set(words)) / len(words)
            if unique_ratio < self.specificity_ratio:
                issues["low_specificity"] = (
                    f"Low unique word ratio: {unique_ratio:.2f} (min {self.specificity_ratio})"
                )

        # Check for numeric experience indicators
        if self.require_numeric_exp:
            exp_pattern = r'\d+\s*[\+\-]?\s*(?:years?|yrs?)'
            if not re.search(exp_pattern, text, re.IGNORECASE):
                issues["no_numeric_experience"] = "No numeric experience indicator found"

        # Check for placeholder text (word-boundary match to avoid false positives)
        for kw in self.placeholder_keywords:
            pattern = r'\b' + re.escape(kw) + r'\b'
            if re.search(pattern, text, re.IGNORECASE):
                issues["placeholder_text"] = f"Placeholder text detected: '{kw}'"
                break

        return issues

    def _build_r5_exception(self, so_record: SORecord, flags: dict) -> ExceptionRecord:
        flag_str = " | ".join(flags.values())
        return self._build_exception(
            so_record,
            f"JD quality issues: {flag_str}",
            description_quality_flag=flag_str,
        )
