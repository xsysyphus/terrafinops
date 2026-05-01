"""Smoke tests for Prometheus metrics module.

Tests work whether or not prometheus_client is installed.
All record_* functions are no-ops if prometheus_client is unavailable.
"""

from __future__ import annotations

import terrafinops.utils.metrics as metrics_module
from terrafinops.utils.metrics import (
    _init_metrics,
    analysis_timer,
    get_metrics_output,
    record_analysis,
    record_carbon,
    record_ml_results,
)


# ──────────────────────────────────────────────────────────────────────────── #
# Fake domain objects (duck-typed — no real imports needed)                     #
# ──────────────────────────────────────────────────────────────────────────── #

class _FakeEstimate:
    total_monthly_usd = 500.0
    by_category = {"Compute": 300.0, "Database": 200.0}


class _FakeRiskReport:
    total_score = 45
    findings = []


class _FakeRecommendations:
    total_estimated_monthly_savings_usd = 100.0

    def sorted_by_roi(self):
        return []


class _FakeCarbonReport:
    total_kg_co2_per_month = 15.5


class _FakeClassification:
    label = "overprovisioned"


class _FakeAnomaly:
    is_anomaly = True


# ──────────────────────────────────────────────────────────────────────────── #
# get_metrics_output                                                            #
# ──────────────────────────────────────────────────────────────────────────── #

class TestGetMetricsOutput:
    def test_returns_bytes_and_string(self):
        content, ct = get_metrics_output()
        assert isinstance(content, bytes)
        assert isinstance(ct, str)

    def test_content_type_is_non_empty(self):
        _, ct = get_metrics_output()
        assert len(ct) > 0

    def test_content_is_non_empty(self):
        content, _ = get_metrics_output()
        assert len(content) > 0


# ──────────────────────────────────────────────────────────────────────────── #
# _init_metrics                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #

class TestInitMetrics:
    def test_returns_bool(self):
        result = _init_metrics()
        assert isinstance(result, bool)

    def test_is_idempotent(self):
        """Calling twice should not raise and should return same value."""
        first = _init_metrics()
        second = _init_metrics()
        assert first == second


# ──────────────────────────────────────────────────────────────────────────── #
# record_analysis                                                               #
# ──────────────────────────────────────────────────────────────────────────── #

class TestRecordAnalysis:
    def test_does_not_raise(self):
        record_analysis(_FakeEstimate(), _FakeRiskReport())

    def test_with_recommendations_does_not_raise(self):
        record_analysis(_FakeEstimate(), _FakeRiskReport(), _FakeRecommendations())

    def test_with_none_recommendations_does_not_raise(self):
        record_analysis(_FakeEstimate(), _FakeRiskReport(), recommendations=None)

    def test_with_custom_region_and_provider(self):
        record_analysis(
            _FakeEstimate(),
            _FakeRiskReport(),
            region="eu-west-1",
            provider="aws",
        )

    def test_with_findings_does_not_raise(self):
        class _FindingWithLevel:
            level = "HIGH"

        class _ReportWithFindings:
            total_score = 80
            findings = [_FindingWithLevel(), _FindingWithLevel()]

        record_analysis(_FakeEstimate(), _ReportWithFindings())


# ──────────────────────────────────────────────────────────────────────────── #
# record_ml_results                                                             #
# ──────────────────────────────────────────────────────────────────────────── #

class TestRecordMlResults:
    def test_empty_lists_do_not_raise(self):
        record_ml_results([], [])

    def test_with_classifications_does_not_raise(self):
        record_ml_results(
            [_FakeClassification(), _FakeClassification()],
            [_FakeAnomaly()],
        )


# ──────────────────────────────────────────────────────────────────────────── #
# record_carbon                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #

class TestRecordCarbon:
    def test_does_not_raise(self):
        record_carbon(_FakeCarbonReport())

    def test_with_custom_region_does_not_raise(self):
        record_carbon(_FakeCarbonReport(), region="eu-north-1")


# ──────────────────────────────────────────────────────────────────────────── #
# analysis_timer                                                                #
# ──────────────────────────────────────────────────────────────────────────── #

class TestAnalysisTimer:
    def test_context_manager_does_not_raise(self):
        with analysis_timer():
            pass

    def test_context_manager_allows_inner_code(self):
        result = []
        with analysis_timer():
            result.append(42)
        assert result == [42]

    def test_exception_propagates_through_timer(self):
        import pytest

        with pytest.raises(ValueError, match="test error"):
            with analysis_timer():
                raise ValueError("test error")
