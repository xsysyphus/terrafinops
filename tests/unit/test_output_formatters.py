"""Tests for Rich CLI output formatters.

Uses monkeypatch to replace the module-level console singleton with a
no-color console that writes to a StringIO buffer for assertion.
"""

from __future__ import annotations

import io
import json

import pytest

import terrafinops.cli.output_formatters as fmt

# ──────────────────────────────────────────────────────────────────────────── #
# Fixtures                                                                      #
# ──────────────────────────────────────────────────────────────────────────── #


@pytest.fixture(autouse=True)
def capture_console(monkeypatch):
    """Replace the module-level Rich console with a no-color StringIO console."""
    buf = io.StringIO()
    from rich.console import Console

    mock_console = Console(
        file=buf,
        force_terminal=True,
        no_color=True,
        highlight=False,
        width=120,
    )
    monkeypatch.setattr(fmt, "console", mock_console)
    return buf


def _output(capture_console) -> str:
    return capture_console.getvalue()


# ──────────────────────────────────────────────────────────────────────────── #
# Fake domain objects                                                           #
# ──────────────────────────────────────────────────────────────────────────── #


class _FakeResourceCost:
    resource_name = "web-server"
    resource_type = "aws_instance"
    monthly_cost_usd = 100.0
    annual_cost_usd = 1200.0
    confidence = "high"


class _FakeCostEstimate:
    total_monthly_usd = 500.0
    total_annual_usd = 6000.0
    region = "us-east-1"
    resource_costs = [_FakeResourceCost()]
    top_cost_drivers = [_FakeResourceCost()]
    uncosted_resources: list = []
    by_category = {"Compute": 300.0, "Database": 200.0}


class _FakeRiskFinding:
    def __init__(self):
        from terrafinops.analysis.risk_detector import RiskCategory, RiskLevel

        self.level = RiskLevel.MEDIUM
        self.risk_score = 40
        self.rule_id = "RULE-001"
        self.resource_id = "aws_instance.web"
        self.title = "Overprovisioned EC2 instance"
        self.estimated_monthly_waste_usd = 50.0
        self.category = RiskCategory.OVERPROVISIONING


class _FakeRiskReport:
    total_score = 45
    critical_count = 0
    high_count = 0
    estimated_monthly_waste_usd = 50.0

    @property
    def findings(self):
        return [_FakeRiskFinding()]


class _FakeRecommendation:
    def __init__(self):
        from terrafinops.optimization.recommender import RecommendationPriority

        self.priority = RecommendationPriority.P2
        self.title = "Migrate to Graviton"
        self.description = "Use m6g for ~20% savings"
        self.action = "Change instance_type to m6g.xlarge"
        self.estimated_monthly_savings_usd = 150.0
        self.annual_savings_usd = 1800.0
        self.effort = "hours"
        self.terraform_snippet = None


class _FakeRecommendationReport:
    total_estimated_monthly_savings_usd = 150.0
    recommendations = [_FakeRecommendation()]

    def sorted_by_roi(self):
        return self.recommendations


class _FakeViolation:
    severity = "deny"
    resource_id = "aws_db_instance.mydb"
    rule_name = "no_public_rds"
    message = "RDS must not be publicly accessible"


class _FakePolicyResultPassed:
    passed = True
    policies_evaluated = 4
    deny_count = 0
    warn_count = 0
    violations: list = []


class _FakePolicyResultFailed:
    passed = False
    policies_evaluated = 4
    deny_count = 1
    warn_count = 0
    violations = [_FakeViolation()]


class _FakeCarbonEstimate:
    resource_id = "aws_instance.web"
    resource_type = "aws_instance"
    kg_co2_per_month = 5.23
    estimated_watts = 12.5


class _FakeCarbonReport:
    total_kg_co2_per_month = 15.5
    total_kg_co2_per_year = 186.0
    region = "us-east-1"
    carbon_intensity_g_kwh = 386.0
    equivalent_car_km_per_year = 887.0
    equivalent_flights_nyc_la = 0.5
    top_emitters = [_FakeCarbonEstimate()]


class _FakeSimulationResult:
    def __init__(self, saving=True):
        self.scenario_name = "Migrate to Graviton" if saving else "Traffic Growth 2x"
        self.projected_monthly_usd = 400.0 if saving else 600.0
        self.delta_usd = -100.0 if saving else 100.0
        self.delta_pct = -20.0 if saving else 20.0
        self.annual_savings_usd = 1200.0 if saving else 0.0
        self.is_saving = saving
        self.implementation_effort = "low"


class _FakeSimulationReport:
    baseline_monthly_usd = 500.0

    @property
    def results(self):
        return [_FakeSimulationResult(saving=True), _FakeSimulationResult(saving=False)]

    @property
    def best_saving(self):
        return _FakeSimulationResult(saving=True)


# ──────────────────────────────────────────────────────────────────────────── #
# Tests                                                                         #
# ──────────────────────────────────────────────────────────────────────────── #


class TestPrintBanner:
    def test_outputs_product_name(self, capture_console):
        fmt.print_banner()
        assert "TerraFinOps" in _output(capture_console)

    def test_output_is_non_empty(self, capture_console):
        fmt.print_banner()
        assert len(_output(capture_console)) > 0


class TestPrintCostSummary:
    def test_shows_monthly_total(self, capture_console):
        fmt.print_cost_summary(_FakeCostEstimate())
        assert "500" in _output(capture_console)

    def test_shows_category_names(self, capture_console):
        fmt.print_cost_summary(_FakeCostEstimate())
        assert "Compute" in _output(capture_console)

    def test_shows_region(self, capture_console):
        fmt.print_cost_summary(_FakeCostEstimate())
        assert "us-east-1" in _output(capture_console)

    def test_shows_resource_name(self, capture_console):
        fmt.print_cost_summary(_FakeCostEstimate())
        assert "web-server" in _output(capture_console)


class TestPrintRiskSummary:
    def test_shows_risk_score(self, capture_console):
        fmt.print_risk_summary(_FakeRiskReport())
        assert "45" in _output(capture_console)

    def test_shows_total_findings_count(self, capture_console):
        fmt.print_risk_summary(_FakeRiskReport())
        # 1 finding created by _FakeRiskReport
        assert "1" in _output(capture_console)

    def test_shows_rule_id(self, capture_console):
        fmt.print_risk_summary(_FakeRiskReport())
        assert "RULE-001" in _output(capture_console)


class TestPrintRecommendations:
    def test_shows_recommendation_title(self, capture_console):
        fmt.print_recommendations(_FakeRecommendationReport())
        assert "Graviton" in _output(capture_console)

    def test_shows_savings_amount(self, capture_console):
        fmt.print_recommendations(_FakeRecommendationReport())
        assert "150" in _output(capture_console)


class TestPrintPolicyResults:
    def test_passed_shows_pass_indicator(self, capture_console):
        fmt.print_policy_results(_FakePolicyResultPassed())
        assert "PASSED" in _output(capture_console)

    def test_failed_shows_fail_indicator(self, capture_console):
        fmt.print_policy_results(_FakePolicyResultFailed())
        assert "FAILED" in _output(capture_console)

    def test_violation_rule_name_shown(self, capture_console):
        fmt.print_policy_results(_FakePolicyResultFailed())
        assert "no_public_rds" in _output(capture_console)


class TestPrintCarbonReport:
    def test_shows_monthly_co2(self, capture_console):
        fmt.print_carbon_report(_FakeCarbonReport())
        # 15.50 should appear somewhere
        assert "15" in _output(capture_console)

    def test_shows_region(self, capture_console):
        fmt.print_carbon_report(_FakeCarbonReport())
        assert "us-east-1" in _output(capture_console)

    def test_shows_top_emitter(self, capture_console):
        fmt.print_carbon_report(_FakeCarbonReport())
        assert "web" in _output(capture_console)


class TestPrintSimulationReport:
    def test_shows_baseline(self, capture_console):
        fmt.print_simulation_report(_FakeSimulationReport())
        assert "500" in _output(capture_console)

    def test_shows_scenario_name(self, capture_console):
        fmt.print_simulation_report(_FakeSimulationReport())
        assert "Graviton" in _output(capture_console)


class TestPrintJsonOutput:
    def test_outputs_valid_json(self, capsys):
        data = {"monthly_cost": 500.0, "region": "us-east-1"}
        fmt.print_json_output(data)
        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert parsed["monthly_cost"] == 500.0

    def test_serializes_non_json_types_via_default_str(self, capsys):
        from pathlib import Path

        data = {"path": Path("/tmp/test")}
        fmt.print_json_output(data)
        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert "/tmp/test" in parsed["path"]
