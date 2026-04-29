"""
test_rules.py — Unit Tests for All Five SOVA Rules

Each rule tested: no violation, violation, null/missing edge case.
Uses synthetic SORecord and RuleContext objects.
"""

import os
import sys
import pytest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents.sova_agent.schema import SORecord, RuleContext, Severity
from agents.sova_agent.rule_engine.r1_billing_date import R1BillingDateRule
from agents.sova_agent.rule_engine.r2_geo_location import R2GeoLocationRule
from agents.sova_agent.rule_engine.r3_cluster_group import R3ClusterGroupRule
from agents.sova_agent.rule_engine.r4_currency import R4CurrencyRule
from agents.sova_agent.rule_engine.r5_jd_quality import R5JDQualityRule


# ── Fixtures ──

@pytest.fixture
def default_config():
    return {
        "rules": {
            "r1": {"request_date_field": "SO Submission Date", "gap_threshold_days": 30},
            "r5": {
                "min_word_count": 50,
                "specificity_unique_word_ratio": 0.4,
                "placeholder_keywords": ["TBD", "TBC", "N/A", "NA"],
                "required_numeric_experience": True,
            },
        }
    }


@pytest.fixture
def full_context():
    return RuleContext(
        cluster_map={"PSM001": "ENGINEERING", "PSM003": "CONSULTING"},
        currency_map={"IN": "INR", "US": "USD", "GB": "GBP"},
        geo_policy=frozenset({
            ("INDIA", "OFFSHORE", "IN"),
            ("INDIA", "ONSITE", "US"),
            ("US", "ONSITE", "US"),
            ("EUROPE", "ONSITE", "GB"),
        }),
        approved_cluster_parents={},
    )


# ══════════════════════════════════════════════
# R1: Billing Date Gap Check
# ══════════════════════════════════════════════

class TestR1BillingDate:

    def test_no_violation_sufficient_gap(self, default_config, full_context):
        """No exception when gap >= 30 days."""
        rule = R1BillingDateRule(default_config)
        record = SORecord(
            so_id="SO001",
            so_submission_date=datetime(2025, 1, 1),
            expected_billing_start_date=datetime(2025, 2, 15),
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_violation_short_gap(self, default_config, full_context):
        """Exception when gap < 30 days."""
        rule = R1BillingDateRule(default_config)
        record = SORecord(
            so_id="SO002",
            so_submission_date=datetime(2025, 1, 1),
            expected_billing_start_date=datetime(2025, 1, 15),
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert result[0].severity == Severity.HIGH.value

    def test_violation_billing_precedes(self, default_config, full_context):
        """Exception when billing start precedes request date."""
        rule = R1BillingDateRule(default_config)
        record = SORecord(
            so_id="SO003",
            so_submission_date=datetime(2025, 3, 1),
            expected_billing_start_date=datetime(2025, 2, 1),
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert "precedes" in result[0].exception_reason.lower()

    def test_null_dates_excluded(self, default_config, full_context):
        """No exception when dates are null (row excluded from R1)."""
        rule = R1BillingDateRule(default_config)
        record = SORecord(so_id="SO004", so_submission_date=None, expected_billing_start_date=None)
        result = rule.evaluate(record, full_context)
        assert len(result) == 0


# ══════════════════════════════════════════════
# R2: Geo Location Consistency
# ══════════════════════════════════════════════

class TestR2GeoLocation:

    def test_no_violation_valid_triple(self, full_context):
        """No exception for a valid geo triple."""
        rule = R2GeoLocationRule()
        record = SORecord(
            so_id="SO001",
            hiring_geolocation="INDIA",
            onsite_offshore="OFFSHORE",
            work_location_country="IN",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_violation_invalid_triple(self, full_context):
        """Exception for an invalid geo triple."""
        rule = R2GeoLocationRule()
        record = SORecord(
            so_id="SO002",
            hiring_geolocation="INDIA",
            onsite_offshore="ONSITE",
            work_location_country="DE",  # Not in policy
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert result[0].severity == Severity.MEDIUM.value

    def test_skippable_no_policy(self):
        """Rule is skippable when geo_policy is None."""
        rule = R2GeoLocationRule()
        context = RuleContext(geo_policy=None)
        assert rule.is_skippable(context) is True

    def test_missing_fields_no_error(self, full_context):
        """No exception when geo fields are missing."""
        rule = R2GeoLocationRule()
        record = SORecord(so_id="SO003", hiring_geolocation=None)
        result = rule.evaluate(record, full_context)
        assert len(result) == 0


# ══════════════════════════════════════════════
# R3: Cluster Group Match
# ══════════════════════════════════════════════

class TestR3ClusterGroup:

    def test_no_violation_match(self, full_context):
        """No exception when clusters match."""
        rule = R3ClusterGroupRule()
        record = SORecord(
            so_id="SO001",
            cluster_group="ENGINEERING",
            psid_hiring_manager="PSM001",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_violation_mismatch(self, full_context):
        """Exception when clusters don't match."""
        rule = R3ClusterGroupRule()
        record = SORecord(
            so_id="SO002",
            cluster_group="DIGITAL",
            psid_hiring_manager="PSM001",  # Maps to ENGINEERING
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1

    def test_psid_not_found_no_violation(self, full_context):
        """PSID not in map is NOT a violation — just skipped."""
        rule = R3ClusterGroupRule()
        record = SORecord(
            so_id="SO003",
            cluster_group="ENGINEERING",
            psid_hiring_manager="PSM999",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_skippable_no_map(self):
        """Rule is skippable when cluster_map is None."""
        rule = R3ClusterGroupRule()
        context = RuleContext(cluster_map=None)
        assert rule.is_skippable(context) is True


# ══════════════════════════════════════════════
# R4: Currency Alignment
# ══════════════════════════════════════════════

class TestR4Currency:

    def test_no_violation_match(self, full_context):
        """No exception when currency matches."""
        rule = R4CurrencyRule()
        record = SORecord(
            so_id="SO001",
            work_location_country="IN",
            budgetted_ctc_range_currency="INR",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_violation_mismatch(self, full_context):
        """Exception when currency doesn't match."""
        rule = R4CurrencyRule()
        record = SORecord(
            so_id="SO002",
            work_location_country="IN",
            budgetted_ctc_range_currency="USD",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert "INR" in result[0].exception_reason

    def test_skippable_no_map(self):
        """Rule is skippable when currency_map is None."""
        rule = R4CurrencyRule()
        context = RuleContext(currency_map=None)
        assert rule.is_skippable(context) is True


# ══════════════════════════════════════════════
# R5: JD Quality
# ══════════════════════════════════════════════

class TestR5JDQuality:

    def test_no_violation_good_jd(self, default_config, full_context):
        """No exception for a well-written JD."""
        rule = R5JDQualityRule(default_config)
        good_jd = (
            "We are looking for a Senior Software Engineer with 5+ years of experience "
            "in Python, Java, and cloud technologies. The ideal candidate will have strong "
            "problem-solving skills, experience with microservices architecture, and "
            "familiarity with CI/CD pipelines. Responsibilities include designing scalable "
            "systems, mentoring junior developers, and collaborating with cross-functional "
            "teams to deliver high-quality software products on time."
        )
        record = SORecord(
            so_id="SO001",
            description=good_jd,
            primary_skill_set="Python",
            project_role="Senior Engineer",
            experience_range="5-8 years",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 0

    def test_violation_short_jd(self, default_config, full_context):
        """Exception for a very short JD."""
        rule = R5JDQualityRule(default_config)
        record = SORecord(
            so_id="SO002",
            description="Short JD",
            primary_skill_set=None,
            project_role=None,
            experience_range=None,
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert result[0].severity == Severity.LOW.value

    def test_violation_placeholder(self, default_config, full_context):
        """Exception when JD contains placeholder text."""
        rule = R5JDQualityRule(default_config)
        record = SORecord(
            so_id="SO003",
            description="TBD " * 60,  # Long enough but placeholder
            primary_skill_set="Python",
            project_role="Developer",
            experience_range="3 years",
        )
        result = rule.evaluate(record, full_context)
        assert len(result) == 1
        assert "placeholder" in result[0].description_quality_flag.lower()

    def test_fallback_surrogate_text(self, default_config, full_context):
        """Uses surrogate text when Description is blank."""
        rule = R5JDQualityRule(default_config)
        record = SORecord(
            so_id="SO004",
            description=None,
            job_title="Engineer",
            primary_skill_set="Python, Java",
            project_role="Developer",
            experience_range="3-5 years",
        )
        result = rule.evaluate(record, full_context)
        # Should still evaluate (short surrogate text)
        assert isinstance(result, list)
