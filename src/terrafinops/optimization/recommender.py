"""Recommendation engine — generates actionable FinOps recommendations.

Translates risk findings and pattern matches into prioritized,
actionable recommendations with estimated savings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import structlog

from terrafinops.analysis.cost_calculator import CostEstimate
from terrafinops.analysis.pattern_matcher import PatternMatch
from terrafinops.analysis.risk_detector import RiskFinding, RiskLevel, RiskReport
from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)


class RecommendationPriority(StrEnum):
    P0 = "P0"  # Immediate action — security or critical cost risk
    P1 = "P1"  # High priority — significant savings or risk
    P2 = "P2"  # Medium priority — moderate savings
    P3 = "P3"  # Low priority — minor optimisation


@dataclass
class Recommendation:
    """An actionable optimization recommendation."""

    id: str
    priority: RecommendationPriority
    title: str
    description: str
    action: str
    terraform_snippet: str | None
    estimated_monthly_savings_usd: float
    affected_resources: list[str]
    effort: str  # "minutes" | "hours" | "days"
    category: str
    tags: list[str] = field(default_factory=list)

    @property
    def annual_savings_usd(self) -> float:
        return self.estimated_monthly_savings_usd * 12

    @property
    def roi_score(self) -> float:
        """Simple ROI: savings per unit of effort."""
        effort_hours = {"minutes": 0.25, "hours": 4.0, "days": 24.0}
        hours = effort_hours.get(self.effort, 4.0)
        return self.estimated_monthly_savings_usd / hours if hours > 0 else 0.0


@dataclass
class RecommendationReport:
    """Complete set of recommendations for a Terraform plan."""

    recommendations: list[Recommendation] = field(default_factory=list)
    total_estimated_monthly_savings_usd: float = 0.0

    def add(self, rec: Recommendation) -> None:
        self.recommendations.append(rec)
        self.total_estimated_monthly_savings_usd += rec.estimated_monthly_savings_usd

    @property
    def by_priority(self) -> dict[str, list[Recommendation]]:
        result: dict[str, list[Recommendation]] = {}
        for rec in self.recommendations:
            result.setdefault(rec.priority.value, []).append(rec)
        return result

    def sorted_by_roi(self) -> list[Recommendation]:
        return sorted(self.recommendations, key=lambda r: r.roi_score, reverse=True)

    def summary(self) -> dict[str, Any]:
        return {
            "total_recommendations": len(self.recommendations),
            "total_monthly_savings_usd": round(
                self.total_estimated_monthly_savings_usd, 2
            ),
            "total_annual_savings_usd": round(
                self.total_estimated_monthly_savings_usd * 12, 2
            ),
            "by_priority": {k: len(v) for k, v in self.by_priority.items()},
        }


class Recommender:
    """Generates prioritized FinOps recommendations from risk findings."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)
        self._rec_counter = 0

    def generate(
        self,
        plan: TerraformPlan,
        risk_report: RiskReport,
        cost_estimate: CostEstimate,
        patterns: list[PatternMatch] | None = None,
    ) -> RecommendationReport:
        """Generate a complete set of recommendations."""
        report = RecommendationReport()

        # Generate recommendations from risk findings
        for finding in risk_report.findings:
            rec = self._finding_to_recommendation(finding, cost_estimate)
            if rec:
                report.add(rec)

        # Generate architectural recommendations from patterns
        if patterns:
            for pattern in patterns:
                rec = self._pattern_to_recommendation(pattern, plan)
                if rec:
                    report.add(rec)

        # Generate savings plan recommendations
        sp_rec = self._check_savings_plan_opportunity(plan, cost_estimate)
        if sp_rec:
            report.add(sp_rec)

        # Sort by priority + savings
        report.recommendations.sort(
            key=lambda r: (r.priority.value, -r.estimated_monthly_savings_usd)
        )

        self.logger.info(
            "recommendations_generated",
            count=len(report.recommendations),
            monthly_savings=f"${report.total_estimated_monthly_savings_usd:.2f}",
        )
        return report

    def _next_id(self) -> str:
        self._rec_counter += 1
        return f"REC-{self._rec_counter:03d}"

    def _finding_to_recommendation(
        self, finding: RiskFinding, cost_estimate: CostEstimate
    ) -> Recommendation | None:
        """Convert a risk finding to an actionable recommendation."""

        priority_map = {
            RiskLevel.CRITICAL: RecommendationPriority.P0,
            RiskLevel.HIGH: RecommendationPriority.P1,
            RiskLevel.MEDIUM: RecommendationPriority.P2,
            RiskLevel.LOW: RecommendationPriority.P3,
            RiskLevel.INFO: RecommendationPriority.P3,
        }

        # Rule-specific recommendations with Terraform snippets
        rule_handlers = {
            "TAGS-001": self._rec_add_tags,
            "EC2-001": self._rec_rightsize_ec2,
            "EC2-003": self._rec_savings_plan,
            "RDS-001": self._rec_rds_deletion_protection,
            "RDS-002": self._rec_rds_backup,
            "RDS-003": self._rec_rds_encryption,
            "RDS-004": self._rec_rds_private,
            "S3-001": self._rec_s3_lifecycle,
            "EBS-001": self._rec_ebs_gp3,
            "GRAVITON-001": self._rec_graviton,
            "LAMBDA-001": self._rec_lambda_rightsize,
            "NET-001": self._rec_nat_vpc_endpoints,
            "ASG-001": self._rec_asg_limits,
        }

        handler = rule_handlers.get(finding.rule_id)
        if handler:
            return handler(finding, priority_map[finding.level])

        # Generic recommendation
        return Recommendation(
            id=self._next_id(),
            priority=priority_map[finding.level],
            title=finding.title,
            description=finding.description,
            action=finding.recommendation,
            terraform_snippet=None,
            estimated_monthly_savings_usd=finding.estimated_monthly_waste_usd,
            affected_resources=[finding.resource_id],
            effort="hours",
            category=finding.category.value,
        )

    def _rec_add_tags(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        resource_parts = finding.resource_id.rsplit(".", 1)
        resource_parts[-1] if resource_parts else "resource"
        missing = finding.metadata.get("missing_tags", [])

        snippet = f"""# Add to your resource block in {finding.resource_id}
tags = {{
{chr(10).join(f'  {tag} = "REPLACE_ME"' for tag in missing)}
  # ... existing tags
}}"""
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Add required tags to {finding.resource_id}",
            description=finding.description,
            action=f"Add missing tags: {', '.join(missing)}",
            terraform_snippet=snippet,
            estimated_monthly_savings_usd=0.0,  # Tagging enables savings via tracking
            affected_resources=[finding.resource_id],
            effort="minutes",
            category="tagging",
            tags=["cost-allocation", "governance"],
        )

    def _rec_rightsize_ec2(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Rightsize {finding.resource_id}",
            description=finding.description,
            action="Analyze CloudWatch metrics and rightsize to appropriate instance type",
            terraform_snippet="""# Example: Check actual CPU utilization first
# aws cloudwatch get-metric-statistics \\
#   --metric-name CPUUtilization \\
#   --namespace AWS/EC2 --period 86400 --statistics Average \\
#   --dimensions Name=InstanceId,Value=<instance-id>

# Then update instance_type if underutilized:
resource "aws_instance" "example" {
  instance_type = "t3.medium"  # Reduced from larger type
  # ... other config
}""",
            estimated_monthly_savings_usd=finding.estimated_monthly_waste_usd,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="rightsizing",
            tags=["ec2", "rightsizing", "compute"],
        )

    def _rec_savings_plan(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Savings Plan for {finding.resource_id}",
            description=finding.description,
            action="Evaluate Compute Savings Plans for 30-66% discount on EC2/Lambda/Fargate",
            terraform_snippet="""# Savings Plans are purchased via AWS Console or CLI, not Terraform
# aws savingsplans create-savings-plan \\
#   --savings-plan-type COMPUTE \\
#   --commitment 10.00 \\
#   --term-duration-in-years 1 \\
#   --payment-option NO_UPFRONT

# Or manage with aws_billing_budget for cost alerts:
resource "aws_budgets_budget" "ec2_monthly" {
  name         = "ec2-monthly-budget"
  budget_type  = "COST"
  limit_amount = "1000"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
}""",
            estimated_monthly_savings_usd=30.0,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="pricing_model",
            tags=["savings-plan", "ec2", "cost-reduction"],
        )

    def _rec_rds_deletion_protection(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        resource_id = finding.resource_id
        snippet = f"""resource "{resource_id.rsplit(".", 1)[0]}" "{resource_id.rsplit(".", 1)[-1]}" {{
  # ... existing config
  deletion_protection = true
}}"""
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Enable deletion protection on {resource_id}",
            description=finding.description,
            action="Add deletion_protection = true to your RDS resource",
            terraform_snippet=snippet,
            estimated_monthly_savings_usd=0.0,
            affected_resources=[resource_id],
            effort="minutes",
            category="security",
            tags=["rds", "security", "data-protection"],
        )

    def _rec_rds_backup(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Enable automated backups on {finding.resource_id}",
            description=finding.description,
            action="Set backup_retention_period to at least 7 days",
            terraform_snippet="""resource "aws_db_instance" "example" {
  # ... existing config
  backup_retention_period = 7
  backup_window           = "03:00-04:00"  # UTC, low-traffic window
}""",
            estimated_monthly_savings_usd=0.0,
            affected_resources=[finding.resource_id],
            effort="minutes",
            category="security",
            tags=["rds", "backup", "compliance"],
        )

    def _rec_rds_encryption(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Enable storage encryption on {finding.resource_id}",
            description=finding.description,
            action="Set storage_encrypted = true (no additional cost)",
            terraform_snippet="""resource "aws_db_instance" "example" {
  # ... existing config
  storage_encrypted = true
  kms_key_id        = aws_kms_key.rds.arn  # Optional: use custom KMS key
}""",
            estimated_monthly_savings_usd=0.0,
            affected_resources=[finding.resource_id],
            effort="hours",  # Requires snapshot + restore for existing DBs
            category="security",
            tags=["rds", "encryption", "compliance"],
        )

    def _rec_rds_private(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Make {finding.resource_id} private",
            description=finding.description,
            action="Set publicly_accessible = false and restrict security groups",
            terraform_snippet="""resource "aws_db_instance" "example" {
  # ... existing config
  publicly_accessible    = false
  db_subnet_group_name   = aws_db_subnet_group.private.name
  vpc_security_group_ids = [aws_security_group.rds_internal.id]
}

resource "aws_security_group" "rds_internal" {
  name   = "rds-internal"
  vpc_id = aws_vpc.main.id

  ingress {
    from_port       = 5432  # or 3306 for MySQL
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]  # Only app layer
  }
}""",
            estimated_monthly_savings_usd=0.0,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="security",
            tags=["rds", "security", "networking"],
        )

    def _rec_s3_lifecycle(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        bucket_name = finding.resource_id.split(".")[-1]
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Add lifecycle policy to S3 bucket {finding.resource_id}",
            description=finding.description,
            action="Add aws_s3_bucket_lifecycle_configuration to expire old versions",
            terraform_snippet=f"""resource "aws_s3_bucket_lifecycle_configuration" "{bucket_name}_lifecycle" {{
  bucket = aws_s3_bucket.{bucket_name}.id

  rule {{
    id     = "expire-old-versions"
    status = "Enabled"

    noncurrent_version_expiration {{
      noncurrent_days = 30
    }}

    abort_incomplete_multipart_upload {{
      days_after_initiation = 7
    }}
  }}

  rule {{
    id     = "transition-to-ia"
    status = "Enabled"

    transition {{
      days          = 90
      storage_class = "STANDARD_IA"
    }}

    transition {{
      days          = 180
      storage_class = "GLACIER"
    }}
  }}
}}""",
            estimated_monthly_savings_usd=finding.estimated_monthly_waste_usd,
            affected_resources=[finding.resource_id],
            effort="minutes",
            category="storage",
            tags=["s3", "lifecycle", "storage-optimization"],
        )

    def _rec_ebs_gp3(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Migrate {finding.resource_id} from gp2 to gp3",
            description=finding.description,
            action="Change EBS volume type from gp2 to gp3 (20% cheaper, better performance)",
            terraform_snippet="""resource "aws_ebs_volume" "example" {
  # ... existing config
  type       = "gp3"         # Changed from gp2
  throughput = 125           # MB/s (gp3 allows 1000 MB/s)
  iops       = 3000          # gp3 baseline (can increase without storage increase)
}

# For existing volumes, AWS allows live type change:
# aws ec2 modify-volume --volume-id vol-xxx --volume-type gp3""",
            estimated_monthly_savings_usd=finding.estimated_monthly_waste_usd,
            affected_resources=[finding.resource_id],
            effort="minutes",
            category="storage",
            tags=["ebs", "storage", "quick-win"],
        )

    def _rec_graviton(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        metadata = finding.metadata
        metadata.get("current_family", "m5")
        recommended = metadata.get("recommended_family", "m6g")
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Migrate to Graviton: {finding.resource_id}",
            description=finding.description,
            action=f"Test {recommended} equivalent in staging, then migrate production",
            terraform_snippet="""# Example: t3.medium → t4g.medium (20% cheaper, comparable performance)
resource "aws_instance" "example" {
  instance_type = "t4g.medium"  # Graviton3
  ami           = data.aws_ami.amazon_linux_arm64.id  # ARM64 AMI required!
  # ... other config
}

# Get ARM64 AMI:
data "aws_ami" "amazon_linux_arm64" {
  most_recent = true
  owners      = ["amazon"]
  filter {
    name   = "name"
    values = ["al2023-ami-*-arm64"]
  }
}""",
            estimated_monthly_savings_usd=5.0,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="rightsizing",
            tags=["graviton", "arm64", "cost-reduction"],
        )

    def _rec_lambda_rightsize(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Optimize Lambda memory for {finding.resource_id}",
            description=finding.description,
            action="Use AWS Lambda Power Tuning to find optimal memory configuration",
            terraform_snippet="""# After power tuning, update memory_size:
resource "aws_lambda_function" "example" {
  # ... existing config
  memory_size = 512   # Reduced from higher value after testing

  # For long-running tasks, consider Step Functions:
  # aws_sfn_state_machine instead of high-timeout Lambda
}

# Run AWS Lambda Power Tuning (open-source tool):
# https://github.com/alexcasalboni/aws-lambda-power-tuning""",
            estimated_monthly_savings_usd=10.0,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="rightsizing",
            tags=["lambda", "serverless", "rightsizing"],
        )

    def _rec_nat_vpc_endpoints(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title="Add VPC Endpoints to reduce NAT Gateway traffic",
            description=finding.description,
            action="Add Gateway VPC Endpoints for S3 and DynamoDB (free)",
            terraform_snippet="""# S3 VPC Endpoint (Gateway type — FREE)
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]

  tags = {
    Name = "s3-vpc-endpoint"
  }
}

# DynamoDB VPC Endpoint (Gateway type — FREE)
resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}

# ECR API Endpoint (Interface type — ~$7/month but reduces NAT costs for ECS/EKS)
resource "aws_vpc_endpoint" "ecr_api" {
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${var.region}.ecr.api"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints.id]
  private_dns_enabled = true
}""",
            estimated_monthly_savings_usd=20.0,
            affected_resources=[finding.resource_id],
            effort="hours",
            category="networking",
            tags=["vpc-endpoint", "nat-gateway", "quick-win", "networking"],
        )

    def _rec_asg_limits(
        self, finding: RiskFinding, priority: RecommendationPriority
    ) -> Recommendation:
        metadata = finding.metadata
        min_size = metadata.get("min_size", 1)
        max_size = metadata.get("max_size", 10)
        recommended_max = min(max_size, min_size * 5)

        return Recommendation(
            id=self._next_id(),
            priority=priority,
            title=f"Review ASG max_size for {finding.resource_id}",
            description=finding.description,
            action=f"Reduce max_size from {max_size} to {recommended_max} and add billing alarm",
            terraform_snippet=f"""resource "aws_autoscaling_group" "example" {{
  min_size = {min_size}
  max_size = {recommended_max}  # Reduced from {max_size}
  # ... other config
}}

# Add billing alarm as safety net
resource "aws_cloudwatch_metric_alarm" "high_cost_alert" {{
  alarm_name          = "high-asg-capacity"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = "1"
  metric_name         = "GroupTotalInstances"
  namespace           = "AWS/AutoScaling"
  period              = "300"
  statistic           = "Maximum"
  threshold           = "{min_size * 3}"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  dimensions = {{
    AutoScalingGroupName = aws_autoscaling_group.example.name
  }}
}}""",
            estimated_monthly_savings_usd=0.0,
            affected_resources=[finding.resource_id],
            effort="minutes",
            category="autoscaling",
            tags=["asg", "autoscaling", "cost-control"],
        )

    def _pattern_to_recommendation(
        self, pattern: PatternMatch, plan: TerraformPlan
    ) -> Recommendation | None:
        """Convert pattern match to recommendation."""
        if pattern.pattern_id == "ARCH-001":
            return Recommendation(
                id=self._next_id(),
                priority=RecommendationPriority.P3,
                title="Consider serverless for low-traffic workloads",
                description=(
                    "Your infrastructure uses EC2 + ALB without serverless components. "
                    "For workloads with variable or low traffic, Lambda + API Gateway "
                    "can be significantly cheaper."
                ),
                action="Evaluate Lambda + API Gateway for APIs receiving <10k requests/min",
                terraform_snippet=None,
                estimated_monthly_savings_usd=0.0,
                affected_resources=["plan"],
                effort="days",
                category="architecture",
                tags=["serverless", "lambda", "architecture"],
            )
        return None

    def _check_savings_plan_opportunity(
        self, plan: TerraformPlan, cost_estimate: CostEstimate
    ) -> Recommendation | None:
        """Check if Savings Plans would benefit this infrastructure."""
        compute_cost = cost_estimate.by_category.get("compute", 0.0)
        if compute_cost > 200:  # >$200/month in compute
            return Recommendation(
                id=self._next_id(),
                priority=RecommendationPriority.P1,
                title=f"Compute Savings Plan opportunity (${compute_cost:.0f}/month compute)",
                description=(
                    f"Your infrastructure has ${compute_cost:.2f}/month in compute costs. "
                    "A 1-year Compute Savings Plan could save 30-40% (~"
                    f"${compute_cost * 0.35:.0f}/month)."
                ),
                action="Purchase a Compute Savings Plan in AWS Cost Management console",
                terraform_snippet=None,
                estimated_monthly_savings_usd=round(compute_cost * 0.35, 2),
                affected_resources=["plan"],
                effort="hours",
                category="pricing_model",
                tags=["savings-plan", "quick-win", "high-impact"],
            )
        return None
