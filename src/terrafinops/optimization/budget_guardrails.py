"""Budget Guardrails Generator.

Auto-generates:
- AWS Budgets Terraform HCL (aws_budgets_budget)
- CloudWatch Billing Alarm HCL
- OPA (Open Policy Agent) .rego policies for cost governance
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from terrafinops.analysis.cost_calculator import CostEstimate

logger = structlog.get_logger(__name__)


@dataclass
class BudgetGuardrail:
    """A generated budget guardrail with Terraform HCL and OPA policy."""

    name: str
    monthly_limit_usd: float
    description: str
    terraform_budget_hcl: str
    terraform_alarm_hcl: str
    opa_policy: str
    alert_email: str
    tags: list[str] = field(default_factory=list)


class BudgetGuardrailGenerator:
    """Generates cost guardrails based on current infrastructure estimates."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def generate(
        self,
        estimate: CostEstimate,
        monthly_budget_usd: float,
        alert_threshold_pct: float = 0.80,
        email: str = "alerts@company.com",
        project_name: str = "terraform-project",
    ) -> BudgetGuardrail:
        """Generate a single overall budget guardrail."""
        alert_amount = monthly_budget_usd * alert_threshold_pct

        terraform_budget = self._generate_budget_hcl(
            name=f"{project_name}-monthly-budget",
            limit_usd=monthly_budget_usd,
            alert_usd=alert_amount,
            email=email,
        )

        terraform_alarm = self._generate_cloudwatch_alarm_hcl(
            name=f"{project_name}-billing-alarm",
            threshold_usd=monthly_budget_usd,
            email=email,
        )

        opa = self._generate_opa_policy(
            max_monthly_cost=monthly_budget_usd,
            project_name=project_name,
        )

        self.logger.info(
            "guardrail_generated",
            budget_usd=monthly_budget_usd,
            current_estimate_usd=estimate.total_monthly_usd,
            headroom_pct=round(
                (monthly_budget_usd - estimate.total_monthly_usd)
                / monthly_budget_usd
                * 100,
                1,
            ),
        )

        return BudgetGuardrail(
            name=f"{project_name}-monthly-budget",
            monthly_limit_usd=monthly_budget_usd,
            description=f"Monthly budget guardrail for {project_name}. "
            f"Current estimate: ${estimate.total_monthly_usd:.2f}/month.",
            terraform_budget_hcl=terraform_budget,
            terraform_alarm_hcl=terraform_alarm,
            opa_policy=opa,
            alert_email=email,
            tags=["finops", "budget", project_name],
        )

    def generate_by_category(
        self,
        estimate: CostEstimate,
        email: str = "alerts@company.com",
        overage_factor: float = 1.25,
    ) -> list[BudgetGuardrail]:
        """Generate per-category budget guardrails (compute, database, storage)."""
        guardrails = []

        for category, category_cost in estimate.by_category.items():
            if category_cost <= 0:
                continue

            limit = category_cost * overage_factor
            name = f"{category.lower()}-budget"

            terraform_budget = self._generate_budget_hcl(
                name=name,
                limit_usd=limit,
                alert_usd=category_cost,  # alert at current spend
                email=email,
                cost_filters={"Service": self._category_to_aws_service(category)},
            )

            guardrails.append(
                BudgetGuardrail(
                    name=name,
                    monthly_limit_usd=limit,
                    description=f"Budget guardrail for {category}. Current: ${category_cost:.2f}/month.",
                    terraform_budget_hcl=terraform_budget,
                    terraform_alarm_hcl="",  # CloudWatch billing alarm is account-level
                    opa_policy="",
                    alert_email=email,
                    tags=["finops", "budget", category.lower()],
                )
            )

        self.logger.info("category_guardrails_generated", count=len(guardrails))
        return guardrails

    # ------------------------------------------------------------------ #
    # Private generators                                                  #
    # ------------------------------------------------------------------ #

    def _generate_budget_hcl(
        self,
        name: str,
        limit_usd: float,
        alert_usd: float,
        email: str,
        cost_filters: dict[str, str] | None = None,
    ) -> str:
        """Generate aws_budgets_budget Terraform HCL."""
        filter_block = ""
        if cost_filters:
            for k, v in cost_filters.items():
                filter_block += f"""
  cost_filter {{
    name   = "{k}"
    values = ["{v}"]
  }}"""

        sns_name = name.replace("-", "_")

        return f'''# ─────────────────────────────────────────────────────────────────
# Budget: {name}
# Limit: ${limit_usd:.2f}/month | Alert at: ${alert_usd:.2f}/month
# Generated by TerraFinOps Intelligence
# ─────────────────────────────────────────────────────────────────

resource "aws_sns_topic" "{sns_name}_alerts" {{
  name = "{name}-alerts"
}}

resource "aws_sns_topic_subscription" "{sns_name}_email" {{
  topic_arn = aws_sns_topic.{sns_name}_alerts.arn
  protocol  = "email"
  endpoint  = "{email}"
}}

resource "aws_budgets_budget" "{sns_name}" {{
  name         = "{name}"
  budget_type  = "COST"
  limit_amount = "{limit_usd:.2f}"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"{filter_block}

  notification {{
    comparison_operator        = "GREATER_THAN"
    threshold                  = {int(alert_usd / limit_usd * 100)}
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = ["{email}"]
    subscriber_sns_topic_arns  = [aws_sns_topic.{sns_name}_alerts.arn]
  }}

  notification {{
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = ["{email}"]
    subscriber_sns_topic_arns  = [aws_sns_topic.{sns_name}_alerts.arn]
  }}

  notification {{
    comparison_operator        = "GREATER_THAN"
    threshold                  = 90
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = ["{email}"]
  }}
}}
'''

    def _generate_cloudwatch_alarm_hcl(
        self,
        name: str,
        threshold_usd: float,
        email: str,
    ) -> str:
        """Generate CloudWatch billing alarm HCL (us-east-1 required)."""
        alarm_name = name.replace("-", "_")

        return f'''# ─────────────────────────────────────────────────────────────────
# CloudWatch Billing Alarm (must be in us-east-1)
# Threshold: ${threshold_usd:.2f}/month
# Generated by TerraFinOps Intelligence
# ─────────────────────────────────────────────────────────────────

# NOTE: CloudWatch billing metrics are only available in us-east-1
provider "aws" {{
  alias  = "us_east_1"
  region = "us-east-1"
}}

resource "aws_sns_topic" "{alarm_name}_billing" {{
  provider = aws.us_east_1
  name     = "{name}-billing"
}}

resource "aws_sns_topic_subscription" "{alarm_name}_billing_email" {{
  provider  = aws.us_east_1
  topic_arn = aws_sns_topic.{alarm_name}_billing.arn
  protocol  = "email"
  endpoint  = "{email}"
}}

resource "aws_cloudwatch_metric_alarm" "{alarm_name}" {{
  provider            = aws.us_east_1
  alarm_name          = "{name}"
  alarm_description   = "Billing alarm — monthly cost exceeded ${threshold_usd:.2f}"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "EstimatedCharges"
  namespace           = "AWS/Billing"
  period              = 86400  # 1 day
  statistic           = "Maximum"
  threshold           = {threshold_usd:.2f}
  alarm_actions       = [aws_sns_topic.{alarm_name}_billing.arn]

  dimensions = {{
    Currency = "USD"
  }}
}}
'''

    def _generate_opa_policy(
        self,
        max_monthly_cost: float,
        project_name: str,
    ) -> str:
        """Generate OPA Rego policy for cost governance."""
        # Expensive instance types (>$500/month)
        expensive_families = ["p3", "p4d", "g4dn", "g5", "x1", "x2"]
        expensive_list = ", ".join(f'"{f}"' for f in expensive_families)

        return f"""# ─────────────────────────────────────────────────────────────────
# OPA Policy: {project_name} Cost Governance
# Budget: ${max_monthly_cost:.2f}/month
# Generated by TerraFinOps Intelligence
# Usage: opa eval -d policy.rego -i terraform_plan.json "data.tfi.deny"
# ─────────────────────────────────────────────────────────────────

package tfi

import future.keywords.if
import future.keywords.in

# ── Configuration ─────────────────────────────────────────────────
max_monthly_budget_usd := {max_monthly_cost:.2f}

expensive_instance_families := [{expensive_list}]

required_tags := {{"Environment", "Project", "Owner", "CostCenter"}}

# ── Deny rules ────────────────────────────────────────────────────

deny[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_instance"
  instance_type := resource.change.after.instance_type
  family := split(instance_type, ".")[0]
  family in expensive_instance_families
  msg := sprintf(
    "COST-001: Instance type %v uses expensive %v family. Requires FinOps approval.",
    [instance_type, family]
  )
}}

deny[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_db_instance"
  resource.change.after.publicly_accessible == true
  msg := sprintf(
    "COST-002: RDS instance %v is publicly accessible. Disable for security + cost hygiene.",
    [resource.address]
  )
}}

deny[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_db_instance"
  resource.change.after.backup_retention_period == 0
  tags := object.get(resource.change.after, "tags", {{}})
  env := lower(object.get(tags, "Environment", ""))
  env in {{"prod", "production"}}
  msg := sprintf(
    "COST-003: Production RDS %v has backups disabled. Enable backup_retention_period >= 7.",
    [resource.address]
  )
}}

deny[msg] if {{
  resource := input.resource_changes[_]
  resource.type in {{"aws_instance", "aws_db_instance", "aws_s3_bucket"}}
  tags := object.get(resource.change.after, "tags", {{}})
  missing := required_tags - {{tag | tag := tags[_]; true}}
  count(missing) > 0
  msg := sprintf(
    "COST-004: Resource %v missing required tags: %v",
    [resource.address, missing]
  )
}}

deny[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_autoscaling_group"
  min_size := object.get(resource.change.after, "min_size", 1)
  max_size := object.get(resource.change.after, "max_size", 1)
  ratio := max_size / min_size
  ratio > 20
  msg := sprintf(
    "COST-005: ASG %v has max/min ratio of %v (>20x). Review scaling bounds.",
    [resource.address, ratio]
  )
}}

# ── Warn rules (non-blocking) ──────────────────────────────────────

warn[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_instance"
  instance_type := resource.change.after.instance_type
  startswith(instance_type, "m5.")
  msg := sprintf(
    "COST-WARN-001: Instance %v uses m5 family. Consider Graviton (m6g) for ~20%% savings.",
    [resource.address]
  )
}}

warn[msg] if {{
  resource := input.resource_changes[_]
  resource.type == "aws_ebs_volume"
  vol_type := object.get(resource.change.after, "type", "gp2")
  vol_type == "gp2"
  msg := sprintf(
    "COST-WARN-002: EBS volume %v uses gp2. Migrate to gp3 for ~20%% savings.",
    [resource.address]
  )
}}
"""

    @staticmethod
    def _category_to_aws_service(category: str) -> str:
        """Map TFI resource category to AWS service name for budget filters."""
        mapping = {
            "Compute": "Amazon Elastic Compute Cloud - Compute",
            "Database": "Amazon Relational Database Service",
            "Storage": "Amazon Simple Storage Service",
            "Networking": "Amazon Virtual Private Cloud",
            "Serverless": "AWS Lambda",
            "Container": "Amazon Elastic Container Service",
            "Cache": "Amazon ElastiCache",
        }
        return mapping.get(category, category)
