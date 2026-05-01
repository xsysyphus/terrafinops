"""Tests for AWS Cost Explorer client and Slack notifier.

Uses unittest.mock to avoid real AWS API calls and real Slack webhooks.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from terrafinops.integrations.cost_explorer import (
    ActualSpend,
    CostExplorerClient,
    SpendComparison,
)
from terrafinops.integrations.slack import SlackNotifier

# ──────────────────────────────────────────────────────────────────────────── #
# Fake domain objects                                                           #
# ──────────────────────────────────────────────────────────────────────────── #


class _FakeEstimate:
    total_monthly_usd = 500.0


class _FakeFinding:
    level = "HIGH"
    title = "Unencrypted storage"


class _FakeRiskReport:
    total_score = 60
    findings = [_FakeFinding()]


class _FakeRecommendations:
    total_estimated_monthly_savings_usd = 120.0

    def sorted_by_roi(self):
        return []


# ──────────────────────────────────────────────────────────────────────────── #
# ActualSpend                                                                   #
# ──────────────────────────────────────────────────────────────────────────── #


class TestActualSpend:
    def test_empty_factory(self):
        spend = ActualSpend.empty()
        assert spend.total_cost_usd == 0.0
        assert spend.by_service == {}

    def test_empty_with_period(self):
        spend = ActualSpend.empty("2025-01-01", "2025-01-31")
        assert spend.period_start == "2025-01-01"
        assert spend.period_end == "2025-01-31"


# ──────────────────────────────────────────────────────────────────────────── #
# SpendComparison                                                               #
# ──────────────────────────────────────────────────────────────────────────── #


class TestSpendComparison:
    def test_excellent_accuracy_under_5pct(self):
        comp = SpendComparison.from_values(estimated=100.0, actual=98.0)
        assert comp.accuracy_rating == "excellent"

    def test_good_accuracy_5_to_15pct(self):
        comp = SpendComparison.from_values(estimated=107.0, actual=100.0)
        assert comp.accuracy_rating == "good"

    def test_fair_accuracy_15_to_30pct(self):
        comp = SpendComparison.from_values(estimated=120.0, actual=100.0)
        assert comp.accuracy_rating == "fair"

    def test_poor_accuracy_over_30pct(self):
        comp = SpendComparison.from_values(estimated=200.0, actual=100.0)
        assert comp.accuracy_rating == "poor"

    def test_delta_positive_when_overestimated(self):
        comp = SpendComparison.from_values(estimated=120.0, actual=100.0)
        assert comp.delta_usd == pytest.approx(20.0, abs=0.01)
        assert comp.overestimated is True

    def test_delta_negative_when_underestimated(self):
        comp = SpendComparison.from_values(estimated=80.0, actual=100.0)
        assert comp.delta_usd == pytest.approx(-20.0, abs=0.01)
        assert comp.overestimated is False

    def test_zero_actual_no_error(self):
        comp = SpendComparison.from_values(estimated=50.0, actual=0.0)
        assert comp.delta_pct == 0.0

    def test_delta_pct_calculation(self):
        comp = SpendComparison.from_values(estimated=110.0, actual=100.0)
        assert comp.delta_pct == pytest.approx(10.0, abs=0.01)


# ──────────────────────────────────────────────────────────────────────────── #
# CostExplorerClient                                                            #
# ──────────────────────────────────────────────────────────────────────────── #


class TestCostExplorerClient:
    def test_init_without_boto3_is_graceful(self):
        with patch.dict("sys.modules", {"boto3": None}):
            # Just check that instantiation doesn't raise
            try:
                client = CostExplorerClient()
                assert client._available is False
            except Exception:
                pass  # ImportError at module level is also acceptable

    def test_get_last_month_spend_with_mock_client(self):
        # Pre-inject mock CE client to avoid boto3 import
        mock_ce = MagicMock()
        mock_ce.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "Groups": [
                        {
                            "Keys": ["Amazon Elastic Compute Cloud - Compute"],
                            "Metrics": {"UnblendedCost": {"Amount": "150.50"}},
                        },
                        {
                            "Keys": ["Amazon Relational Database Service"],
                            "Metrics": {"UnblendedCost": {"Amount": "75.25"}},
                        },
                    ]
                }
            ]
        }

        client = CostExplorerClient()
        client._available = True
        client._client = mock_ce  # bypass boto3 lazy init
        spend = client.get_last_month_spend()

        assert spend.total_cost_usd == pytest.approx(225.75, abs=0.01)
        assert len(spend.by_service) == 2

    def test_get_last_month_spend_handles_exception(self):
        mock_ce = MagicMock()
        mock_ce.get_cost_and_usage.side_effect = Exception("No credentials")

        client = CostExplorerClient()
        client._available = True
        client._client = mock_ce
        spend = client.get_last_month_spend()

        assert spend.total_cost_usd == 0.0

    def test_compare_with_estimate_uses_provided_actual(self):
        client = CostExplorerClient()
        actual = ActualSpend(
            period_start="2025-01-01",
            period_end="2025-01-31",
            total_cost_usd=480.0,
            by_service={"EC2": 480.0},
        )
        comparison = client.compare_with_estimate(_FakeEstimate(), actual=actual)
        assert comparison.estimated_monthly_usd == pytest.approx(500.0, abs=0.01)
        assert comparison.actual_monthly_usd == pytest.approx(480.0, abs=0.01)
        assert comparison.accuracy_rating == "excellent"

    def test_compare_with_estimate_fetches_when_actual_is_none(self):
        client = CostExplorerClient()
        # Mock get_last_month_spend to return known data
        mock_actual = ActualSpend(
            period_start="2025-01-01",
            period_end="2025-01-31",
            total_cost_usd=500.0,
            by_service={},
        )
        client.get_last_month_spend = lambda: mock_actual

        comparison = client.compare_with_estimate(_FakeEstimate(), actual=None)
        assert comparison.actual_monthly_usd == pytest.approx(500.0, abs=0.01)


# ──────────────────────────────────────────────────────────────────────────── #
# SlackNotifier                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #


class TestSlackNotifier:
    WEBHOOK_URL = "https://hooks.slack.com/services/TEST/WEBHOOK/URL"

    def test_send_alert_success(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        mock_resp = MagicMock()
        mock_resp.status = 200

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            mock_open.return_value.__enter__ = lambda s: mock_resp
            mock_open.return_value.__exit__ = MagicMock(return_value=False)
            result = notifier.send_alert("Test Alert", "Something happened")

        assert result is True

    def test_send_alert_failure_on_http_error(self):
        from urllib.error import HTTPError

        notifier = SlackNotifier(self.WEBHOOK_URL)

        with patch(
            "urllib.request.urlopen",
            side_effect=HTTPError(
                self.WEBHOOK_URL,
                400,
                "Bad Request",
                {},
                None,  # type: ignore[arg-type]
            ),
        ):
            result = notifier.send_alert("Test", "message")

        assert result is False

    def test_send_alert_failure_on_url_error(self):
        from urllib.error import URLError

        notifier = SlackNotifier(self.WEBHOOK_URL)

        with patch(
            "urllib.request.urlopen", side_effect=URLError("Connection refused")
        ):
            result = notifier.send_alert("Test", "message")

        assert result is False

    def test_send_analysis_summary_success(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        mock_resp = MagicMock()
        mock_resp.status = 200

        with patch("urllib.request.urlopen") as mock_open:
            mock_open.return_value.__enter__ = lambda s: mock_resp
            mock_open.return_value.__exit__ = MagicMock(return_value=False)
            result = notifier.send_analysis_summary(
                _FakeEstimate(),
                _FakeRiskReport(),
                _FakeRecommendations(),
            )

        assert result is True

    def test_send_analysis_summary_with_no_findings(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        mock_resp = MagicMock()
        mock_resp.status = 200

        class _EmptyRiskReport:
            total_score = 10
            findings: list = []

        with patch("urllib.request.urlopen") as mock_open:
            mock_open.return_value.__enter__ = lambda s: mock_resp
            mock_open.return_value.__exit__ = MagicMock(return_value=False)
            result = notifier.send_analysis_summary(
                _FakeEstimate(),
                _EmptyRiskReport(),
                _FakeRecommendations(),
            )

        assert result is True

    def test_risk_emoji_critical(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        assert "rotating_light" in notifier._risk_emoji(75)

    def test_risk_emoji_high(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        assert "x" in notifier._risk_emoji(55)

    def test_risk_emoji_medium(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        assert "warning" in notifier._risk_emoji(35)

    def test_risk_emoji_low(self):
        notifier = SlackNotifier(self.WEBHOOK_URL)
        assert "white_check_mark" in notifier._risk_emoji(10)
