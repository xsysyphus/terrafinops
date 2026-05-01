"""FastAPI integration tests for TerraFinOps Intelligence API.

Uses scope="module" on the TestClient to avoid re-initialising the ML
RandomForestClassifier on every test (training takes ~0.5s).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from terrafinops.api.server import app

# ──────────────────────────────────────────────────────────────────────────── #
# Shared fixtures                                                               #
# ──────────────────────────────────────────────────────────────────────────── #


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# Minimal valid HCL that the parser can handle
MINIMAL_HCL = """\
resource "aws_instance" "web" {
  instance_type = "t3.micro"
  ami           = "ami-0abcdef1234567890"
  tags = {
    Environment = "dev"
    Project     = "test"
    Owner       = "team"
  }
}
"""

MINIMAL_HCL_WITH_RDS = """\
resource "aws_instance" "web" {
  instance_type = "t3.micro"
  ami           = "ami-0abcdef1234567890"
}

resource "aws_db_instance" "db" {
  instance_class    = "db.t3.micro"
  engine            = "mysql"
  username          = "admin"
  password          = "test1234"
  allocated_storage = 20
}
"""


# ──────────────────────────────────────────────────────────────────────────── #
# /health endpoint                                                              #
# ──────────────────────────────────────────────────────────────────────────── #


class TestHealthEndpoint:
    def test_returns_200(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_returns_status_healthy(self, client):
        resp = client.get("/health")
        data = resp.json()
        assert data["status"] == "healthy"

    def test_returns_version(self, client):
        resp = client.get("/health")
        data = resp.json()
        assert "version" in data


# ──────────────────────────────────────────────────────────────────────────── #
# /metrics endpoint                                                             #
# ──────────────────────────────────────────────────────────────────────────── #


class TestMetricsEndpoint:
    def test_returns_200(self, client):
        resp = client.get("/metrics")
        assert resp.status_code == 200

    def test_returns_bytes_content(self, client):
        resp = client.get("/metrics")
        assert len(resp.content) > 0


# ──────────────────────────────────────────────────────────────────────────── #
# / dashboard endpoint                                                          #
# ──────────────────────────────────────────────────────────────────────────── #


class TestDashboardEndpoint:
    def test_returns_200(self, client):
        resp = client.get("/")
        assert resp.status_code == 200

    def test_content_type_is_html(self, client):
        resp = client.get("/")
        assert "text/html" in resp.headers.get("content-type", "")

    def test_body_contains_html_tag(self, client):
        resp = client.get("/")
        assert "<html" in resp.text.lower() or "<!doctype" in resp.text.lower()


# ──────────────────────────────────────────────────────────────────────────── #
# /docs endpoint                                                                #
# ──────────────────────────────────────────────────────────────────────────── #


class TestDocsEndpoint:
    def test_returns_200(self, client):
        resp = client.get("/docs")
        assert resp.status_code == 200


# ──────────────────────────────────────────────────────────────────────────── #
# POST /analyze endpoint                                                        #
# ──────────────────────────────────────────────────────────────────────────── #


class TestAnalyzeEndpoint:
    def test_valid_hcl_returns_200(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        assert resp.status_code == 200

    def test_response_has_required_fields(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        required = {
            "resource_count",
            "total_monthly_cost_usd",
            "total_annual_cost_usd",
            "risk_score",
            "risk_findings_count",
            "critical_findings",
            "recommendations_count",
            "estimated_monthly_savings_usd",
            "architecture_score",
            "policy_passed",
        }
        assert required.issubset(data.keys())

    def test_resource_count_matches_hcl(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert data["resource_count"] >= 1

    def test_monthly_cost_is_non_negative(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert data["total_monthly_cost_usd"] >= 0.0

    def test_annual_cost_is_12x_monthly(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert (
            abs(data["total_annual_cost_usd"] - data["total_monthly_cost_usd"] * 12)
            < 1.0
        )

    def test_include_carbon_adds_carbon_field(self, client):
        resp = client.post(
            "/analyze",
            json={"terraform_hcl": MINIMAL_HCL, "include_carbon": True},
        )
        data = resp.json()
        assert "carbon_kg_co2_per_month" in data
        assert data["carbon_kg_co2_per_month"] is not None

    def test_without_carbon_flag_carbon_field_is_null(self, client):
        resp = client.post(
            "/analyze",
            json={"terraform_hcl": MINIMAL_HCL, "include_carbon": False},
        )
        data = resp.json()
        assert data.get("carbon_kg_co2_per_month") is None

    def test_risk_score_in_valid_range(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert 0 <= data["risk_score"] <= 100

    def test_invalid_hcl_returns_zero_resources(self, client):
        # The HCL parser is lenient: invalid syntax logs an error but returns
        # an empty plan (0 resources) instead of raising an HTTP error.
        resp = client.post(
            "/analyze", json={"terraform_hcl": "TOTALLY INVALID {{ HCL ###"}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["resource_count"] == 0

    def test_custom_region_accepted(self, client):
        resp = client.post(
            "/analyze",
            json={"terraform_hcl": MINIMAL_HCL, "region": "eu-west-1"},
        )
        assert resp.status_code == 200

    def test_multiple_resources(self, client):
        resp = client.post("/analyze", json={"terraform_hcl": MINIMAL_HCL_WITH_RDS})
        assert resp.status_code == 200
        data = resp.json()
        assert data["resource_count"] >= 2


# ──────────────────────────────────────────────────────────────────────────── #
# POST /simulate endpoint                                                       #
# ──────────────────────────────────────────────────────────────────────────── #


class TestSimulateEndpoint:
    def test_simulate_all_returns_200(self, client):
        resp = client.post("/simulate", json={"terraform_hcl": MINIMAL_HCL})
        assert resp.status_code == 200

    def test_simulate_all_returns_scenarios_list(self, client):
        resp = client.post("/simulate", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert "scenarios" in data
        assert isinstance(data["scenarios"], list)
        assert len(data["scenarios"]) > 0

    def test_simulate_all_has_baseline(self, client):
        resp = client.post("/simulate", json={"terraform_hcl": MINIMAL_HCL})
        data = resp.json()
        assert "baseline_monthly_usd" in data

    def test_simulate_specific_scenario_returns_200(self, client):
        resp = client.post(
            "/simulate",
            json={"terraform_hcl": MINIMAL_HCL, "scenario": "enable_savings_plans"},
        )
        assert resp.status_code == 200

    def test_simulate_specific_scenario_has_delta(self, client):
        resp = client.post(
            "/simulate",
            json={"terraform_hcl": MINIMAL_HCL, "scenario": "enable_savings_plans"},
        )
        data = resp.json()
        assert "delta_usd" in data

    def test_invalid_scenario_returns_400(self, client):
        resp = client.post(
            "/simulate",
            json={"terraform_hcl": MINIMAL_HCL, "scenario": "nonexistent_scenario"},
        )
        assert resp.status_code == 400


# ──────────────────────────────────────────────────────────────────────────── #
# POST /guardrails endpoint                                                     #
# ──────────────────────────────────────────────────────────────────────────── #


class TestGuardrailsEndpoint:
    def test_returns_200(self, client):
        resp = client.post(
            "/guardrails",
            json={
                "terraform_hcl": MINIMAL_HCL,
                "monthly_budget_usd": 500.0,
            },
        )
        assert resp.status_code == 200

    def test_response_has_overall_guardrail(self, client):
        resp = client.post(
            "/guardrails",
            json={"terraform_hcl": MINIMAL_HCL, "monthly_budget_usd": 500.0},
        )
        data = resp.json()
        assert "overall_guardrail" in data

    def test_terraform_budget_hcl_in_response(self, client):
        resp = client.post(
            "/guardrails",
            json={"terraform_hcl": MINIMAL_HCL, "monthly_budget_usd": 500.0},
        )
        data = resp.json()
        assert "terraform_budget_hcl" in data["overall_guardrail"]
        assert "aws_budgets_budget" in data["overall_guardrail"]["terraform_budget_hcl"]

    def test_budget_amount_reflected_in_response(self, client):
        resp = client.post(
            "/guardrails",
            json={"terraform_hcl": MINIMAL_HCL, "monthly_budget_usd": 1234.0},
        )
        data = resp.json()
        assert data["budget_usd"] == 1234.0
