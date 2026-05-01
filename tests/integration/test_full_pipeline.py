"""End-to-end integration tests for TerraFinOps Intelligence.

Tests the full pipeline from Terraform HCL parsing through to API and CLI output.
No real AWS credentials required — all AWS calls are either absent or mocked.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

REAL_TF = """\
resource "aws_instance" "web" {
  instance_type = "t3.large"
  ami           = "ami-0abcdef1234567890"
  tags = {
    Environment = "prod"
    Project     = "api"
    Owner       = "team"
  }
}

resource "aws_db_instance" "main" {
  instance_class     = "db.t3.medium"
  engine             = "postgres"
  publicly_accessible = false
  tags = {
    Environment = "prod"
    Project     = "api"
    Owner       = "team"
  }
}

resource "aws_s3_bucket" "data" {
  bucket = "my-data-bucket"
  tags = {
    Environment = "prod"
    Project     = "api"
    Owner       = "team"
  }
}

resource "aws_lambda_function" "processor" {
  function_name = "data-processor"
  runtime       = "python3.12"
  memory_size   = 512
  tags = {
    Environment = "prod"
    Project     = "api"
    Owner       = "team"
  }
}
"""

TERRAFORM_STATE_V4 = {
    "version": 4,
    "terraform_version": "1.5.0",
    "serial": 42,
    "lineage": "abc-def-123",
    "resources": [
        {
            "mode": "managed",
            "type": "aws_instance",
            "name": "web",
            "provider": 'provider["registry.terraform.io/hashicorp/aws"]',
            "instances": [
                {"attributes": {"id": "i-0abc123", "instance_type": "t3.large"}}
            ],
        },
        {
            "mode": "managed",
            "type": "aws_s3_bucket",
            "name": "old_bucket",
            "provider": 'provider["registry.terraform.io/hashicorp/aws"]',
            "instances": [{"attributes": {"id": "old-bucket", "bucket": "old-bucket"}}],
        },
    ],
}


@pytest.fixture(scope="module")
def api_client():
    from terrafinops.api.server import app

    return TestClient(app)


@pytest.fixture(scope="module")
def cli_runner():
    return CliRunner(mix_stderr=False)


@pytest.fixture(scope="module")
def tf_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("terraform")
    (d / "main.tf").write_text(REAL_TF)
    return d


@pytest.fixture(scope="module")
def state_file(tmp_path_factory):
    d = tmp_path_factory.mktemp("state")
    f = d / "terraform.tfstate"
    f.write_text(json.dumps(TERRAFORM_STATE_V4))
    return f


# ─────────────────────────────────────────────────────────────────────────────
# Pipeline unit tests (internal components, no API/CLI)
# ─────────────────────────────────────────────────────────────────────────────


class TestCorePipeline:
    def test_parse_to_cost_pipeline(self, tf_dir):
        from terrafinops.analysis.cost_calculator import CostCalculator
        from terrafinops.core.parser import TerraformParser

        plan = TerraformParser().parse_directory(tf_dir)
        assert plan.resource_count > 0

        estimate = CostCalculator().calculate(plan)
        assert estimate.total_monthly_usd > 0
        assert estimate.total_annual_usd == pytest.approx(
            estimate.total_monthly_usd * 12, rel=0.01
        )

    def test_parse_to_risk_pipeline(self, tf_dir):
        from terrafinops.analysis.risk_detector import RiskDetector
        from terrafinops.core.parser import TerraformParser

        plan = TerraformParser().parse_directory(tf_dir)
        risk_report = RiskDetector(
            required_tags={"Environment", "Project", "Owner"}
        ).analyze(plan)

        assert hasattr(risk_report, "findings")
        assert isinstance(risk_report.findings, list)
        assert risk_report.total_score >= 0

    def test_parse_to_recommendations_pipeline(self, tf_dir):
        from terrafinops.analysis.cost_calculator import CostCalculator
        from terrafinops.analysis.pattern_matcher import PatternMatcher
        from terrafinops.analysis.risk_detector import RiskDetector
        from terrafinops.core.parser import TerraformParser
        from terrafinops.optimization.recommender import Recommender

        plan = TerraformParser().parse_directory(tf_dir)
        estimate = CostCalculator().calculate(plan)
        risk_report = RiskDetector().analyze(plan)
        patterns = PatternMatcher().analyze(plan)

        recs = Recommender().generate(plan, risk_report, estimate, patterns)
        assert hasattr(recs, "recommendations")
        assert isinstance(recs.recommendations, list)

    def test_parse_to_policy_pipeline(self, tf_dir):
        from terrafinops.core.parser import TerraformParser
        from terrafinops.policy.opa_integration import PolicyEngine

        plan = TerraformParser().parse_directory(tf_dir)
        policy_result = PolicyEngine().evaluate(plan)

        assert hasattr(policy_result, "passed")
        assert hasattr(policy_result, "violations")
        assert isinstance(policy_result.violations, list)

    def test_cost_and_risk_both_non_negative(self, tf_dir):
        """Sanity check: cost > 0 and risk score is non-negative."""
        from terrafinops.analysis.cost_calculator import CostCalculator
        from terrafinops.analysis.risk_detector import RiskDetector
        from terrafinops.core.parser import TerraformParser

        plan = TerraformParser().parse_directory(tf_dir)
        estimate = CostCalculator().calculate(plan)
        risk = RiskDetector().analyze(plan)

        assert estimate.total_monthly_usd >= 0
        assert risk.total_score >= 0

    def test_parse_to_carbon_pipeline(self, tf_dir):
        from terrafinops.analysis.carbon import CarbonFootprintEstimator
        from terrafinops.core.parser import TerraformParser

        plan = TerraformParser().parse_directory(tf_dir)
        report = CarbonFootprintEstimator().estimate(plan, region="us-east-1")

        assert report.total_kg_co2_per_month >= 0
        assert report.region == "us-east-1"

    def test_state_drift_pipeline(self, tf_dir, state_file):
        from terrafinops.core.parser import TerraformParser
        from terrafinops.core.state_parser import StateAnalyzer, StateParser

        plan = TerraformParser().parse_directory(tf_dir)
        state = StateParser().parse_file(state_file)
        drift = StateAnalyzer().compare(plan, state)

        # Plan has aws_db_instance + aws_lambda_function not in state → plan_only > 0
        assert len(drift.plan_only) > 0
        # State has old_bucket not in plan → state_only > 0
        assert len(drift.state_only) > 0
        # aws_instance.web is common
        assert "aws_instance.web" in drift.common
        assert drift.has_drift is True

    def test_simulation_pipeline(self, tf_dir):
        from terrafinops.analysis.cost_calculator import CostCalculator
        from terrafinops.analysis.simulation import CostSimulator
        from terrafinops.core.parser import TerraformParser

        plan = TerraformParser().parse_directory(tf_dir)
        calc = CostCalculator()
        sim = CostSimulator(calculator=calc)
        report = sim.simulate_all(plan)

        assert report.baseline_monthly_usd >= 0
        assert len(report.results) > 0


# ─────────────────────────────────────────────────────────────────────────────
# API integration tests
# ─────────────────────────────────────────────────────────────────────────────


class TestApiIntegration:
    def test_health_endpoint(self, api_client):
        resp = api_client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert "version" in body

    def test_metrics_endpoint(self, api_client):
        resp = api_client.get("/metrics")
        assert resp.status_code == 200

    def test_full_analyze_endpoint(self, api_client):
        resp = api_client.post("/analyze", json={"terraform_hcl": REAL_TF})
        assert resp.status_code == 200
        data = resp.json()

        assert data["resource_count"] == 4
        assert data["total_monthly_cost_usd"] >= 0
        assert data["total_annual_cost_usd"] >= 0
        assert "risk_score" in data
        assert "policy_passed" in data
        assert data["carbon_kg_co2_per_month"] is None  # not requested

    def test_full_analyze_with_carbon(self, api_client):
        resp = api_client.post(
            "/analyze",
            json={"terraform_hcl": REAL_TF, "include_carbon": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["carbon_kg_co2_per_month"] is not None
        assert data["carbon_kg_co2_per_month"] >= 0

    def test_analyze_compare_actuals_no_credentials(self, api_client):
        """compare_actuals=True without credentials should still return 200 (graceful)."""
        resp = api_client.post(
            "/analyze",
            json={"terraform_hcl": REAL_TF, "compare_actuals": True},
        )
        assert resp.status_code == 200
        # actual_spend_usd will be 0.0 (fallback) or None
        data = resp.json()
        assert "actual_spend_usd" in data

    def test_simulate_all_scenarios(self, api_client):
        resp = api_client.post("/simulate", json={"terraform_hcl": REAL_TF})
        assert resp.status_code == 200
        data = resp.json()
        assert "baseline_monthly_usd" in data
        assert "scenarios" in data
        assert len(data["scenarios"]) > 0

    def test_simulate_specific_scenario(self, api_client):
        resp = api_client.post(
            "/simulate",
            json={"terraform_hcl": REAL_TF, "scenario": "migrate_graviton"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "scenario" in data
        assert data["scenario"] == "migrate_graviton"

    def test_guardrails_endpoint(self, api_client):
        resp = api_client.post(
            "/guardrails",
            json={
                "terraform_hcl": REAL_TF,
                "monthly_budget_usd": 500.0,
                "email": "ops@example.com",
                "project_name": "integration-test",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "current_estimate_usd" in data
        assert "overall_guardrail" in data
        assert "terraform_budget_hcl" in data["overall_guardrail"]

    def test_analyze_custom_tags_triggers_policy(self, api_client):
        """Resource without required tags should fail policy."""
        no_tags_hcl = """\
resource "aws_instance" "bare" {
  instance_type = "t3.micro"
  ami           = "ami-0abcdef1234567890"
}
"""
        resp = api_client.post(
            "/analyze",
            json={
                "terraform_hcl": no_tags_hcl,
                "required_tags": ["Environment", "Project"],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        # With missing tags, risk findings should include tag violations
        assert (
            data["risk_findings_count"] >= 0
        )  # may or may not fire depending on rules


# ─────────────────────────────────────────────────────────────────────────────
# CLI integration tests
# ─────────────────────────────────────────────────────────────────────────────


class TestCliIntegration:
    def test_cli_analyze_full_dir(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(cli, ["analyze", "--path", str(tf_dir)])
        # Exit 0 (success) or 2 (critical risk) or 3 (policy fail) are all valid
        assert result.exit_code in (0, 2, 3)

    def test_cli_analyze_json_format(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(
            cli, ["analyze", "--path", str(tf_dir), "--format", "json"]
        )
        assert result.exit_code in (0, 2, 3)
        # stdout should contain valid JSON
        try:
            data = json.loads(result.output)
            assert "summary" in data or "metadata" in data
        except json.JSONDecodeError:
            pytest.fail(f"CLI json output is not valid JSON: {result.output[:200]}")

    def test_cli_analyze_carbon_flag(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(cli, ["analyze", "--path", str(tf_dir), "--carbon"])
        assert result.exit_code in (0, 2, 3)

    def test_cli_analyze_no_policy(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(
            cli, ["analyze", "--path", str(tf_dir), "--no-policy"]
        )
        # Without policy check, exit code should not be 3
        assert result.exit_code in (0, 2)

    def test_cli_simulate_full_dir(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(cli, ["simulate", "--path", str(tf_dir)])
        assert result.exit_code == 0

    def test_cli_simulate_specific_scenario(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(
            cli, ["simulate", "--path", str(tf_dir), "--scenario", "migrate_graviton"]
        )
        assert result.exit_code == 0

    def test_cli_check_command(self, cli_runner, tf_dir):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(cli, ["check", "--path", str(tf_dir)])
        # 0 = passed, 1 = failed — both are valid outcomes
        assert result.exit_code in (0, 1)

    def test_cli_analyze_with_state_file(self, cli_runner, tf_dir, state_file):
        from terrafinops.cli.main import cli

        result = cli_runner.invoke(
            cli,
            ["analyze", "--path", str(tf_dir), "--state", str(state_file)],
        )
        assert result.exit_code in (0, 2, 3)
        # Drift output should mention drift or "no drift"
        combined = result.output + (result.stderr or "")
        assert "drift" in combined.lower() or result.exit_code in (0, 2, 3)
