"""Tests for budget guardrail generator."""

from __future__ import annotations

from terrafinops.analysis.cost_calculator import CostEstimate
from terrafinops.optimization.budget_guardrails import (
    BudgetGuardrail,
    BudgetGuardrailGenerator,
)


def _make_estimate(
    monthly_usd: float = 500.0, by_category: dict | None = None
) -> CostEstimate:
    estimate = CostEstimate()
    estimate.total_monthly_usd = monthly_usd
    estimate.total_annual_usd = monthly_usd * 12
    estimate.by_category = by_category or {
        "Compute": monthly_usd * 0.5,
        "Database": monthly_usd * 0.3,
        "Storage": monthly_usd * 0.2,
    }
    return estimate


class TestBudgetGuardrailGenerator:
    def setup_method(self):
        self.generator = BudgetGuardrailGenerator()

    def test_generate_returns_guardrail(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert isinstance(guardrail, BudgetGuardrail)

    def test_budget_limit_set_correctly(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=1000.0)
        assert guardrail.monthly_limit_usd == 1000.0

    def test_terraform_hcl_contains_budget_resource(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "aws_budgets_budget" in guardrail.terraform_budget_hcl

    def test_terraform_hcl_contains_limit(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "750.00" in guardrail.terraform_budget_hcl

    def test_terraform_hcl_contains_email(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(
            estimate, monthly_budget_usd=750.0, email="ops@example.com"
        )
        assert "ops@example.com" in guardrail.terraform_budget_hcl

    def test_opa_policy_contains_deny_rules(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "deny" in guardrail.opa_policy
        assert "package tfi" in guardrail.opa_policy

    def test_opa_policy_contains_required_tags(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "required_tags" in guardrail.opa_policy

    def test_cloudwatch_alarm_in_alarm_hcl(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "aws_cloudwatch_metric_alarm" in guardrail.terraform_alarm_hcl

    def test_sns_notification_in_budget_hcl(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "aws_sns_topic" in guardrail.terraform_budget_hcl

    def test_project_name_in_hcl(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(
            estimate, monthly_budget_usd=750.0, project_name="my-project"
        )
        assert "my-project" in guardrail.terraform_budget_hcl

    def test_alert_threshold_affects_percentage(self):
        estimate = _make_estimate(500.0)
        # 80% of 1000 = 800, so alert at 80%
        guardrail = self.generator.generate(
            estimate, monthly_budget_usd=1000.0, alert_threshold_pct=0.80
        )
        assert "80" in guardrail.terraform_budget_hcl

    def test_generate_by_category_returns_list(self):
        estimate = _make_estimate(500.0)
        guardrails = self.generator.generate_by_category(estimate)
        assert isinstance(guardrails, list)
        assert len(guardrails) > 0

    def test_generate_by_category_has_correct_count(self):
        estimate = _make_estimate(500.0, by_category={"Compute": 300, "Database": 200})
        guardrails = self.generator.generate_by_category(estimate)
        assert len(guardrails) == 2  # one per non-zero category

    def test_generate_by_category_skips_zero_cost(self):
        estimate = _make_estimate(
            500.0, by_category={"Compute": 300, "Database": 0, "Storage": 200}
        )
        guardrails = self.generator.generate_by_category(estimate)
        names = [g.name for g in guardrails]
        assert not any("database" in n.lower() for n in names)

    def test_category_limit_is_overage_factor_applied(self):
        estimate = _make_estimate(100.0, by_category={"Compute": 100.0})
        guardrails = self.generator.generate_by_category(estimate, overage_factor=1.5)
        assert guardrails[0].monthly_limit_usd == 150.0

    def test_opa_policy_contains_rds_public_rule(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "publicly_accessible" in guardrail.opa_policy

    def test_opa_policy_contains_graviton_warn(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "COST-WARN-001" in guardrail.opa_policy

    def test_description_contains_estimate(self):
        estimate = _make_estimate(500.0)
        guardrail = self.generator.generate(estimate, monthly_budget_usd=750.0)
        assert "500.00" in guardrail.description

    def test_category_to_aws_service_compute(self):
        service = BudgetGuardrailGenerator._category_to_aws_service("Compute")
        assert "Elastic Compute" in service

    def test_category_to_aws_service_unknown(self):
        service = BudgetGuardrailGenerator._category_to_aws_service("Unknown")
        assert service == "Unknown"
