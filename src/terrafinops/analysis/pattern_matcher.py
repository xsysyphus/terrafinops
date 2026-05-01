"""Pattern matcher for Terraform resource configurations.

Uses rule-based pattern matching and ML classification
to identify cost anti-patterns across the infrastructure.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog

from terrafinops.core.parser import TerraformPlan

if TYPE_CHECKING:
    pass

logger = structlog.get_logger(__name__)


@dataclass
class PatternMatch:
    """A detected pattern in Terraform configuration."""

    pattern_id: str
    pattern_name: str
    resource_id: str
    confidence: float  # 0.0 - 1.0
    context: dict[str, Any]
    severity: str  # "critical" | "high" | "medium" | "low"


# Architecture patterns that map to cost optimization opportunities
ARCHITECTURE_PATTERNS = {
    "ec2_alb_combo": {
        "description": "EC2 + ALB pattern — evaluate Lambda + API Gateway for low-traffic",
        "triggers": ("aws_instance", "aws_lb"),
        "severity": "medium",
    },
    "single_nat_multi_az": {
        "description": "Single NAT Gateway serving multiple AZs — creates availability risk",
        "triggers": ("aws_nat_gateway",),
        "severity": "medium",
    },
    "rds_no_read_replica": {
        "description": "Production RDS without read replica — all reads hit primary",
        "triggers": ("aws_db_instance",),
        "severity": "low",
    },
    "ec2_without_asg": {
        "description": "Standalone EC2 without Auto Scaling — no elasticity",
        "triggers": ("aws_instance",),
        "severity": "low",
    },
}


class PatternMatcher:
    """Identifies architectural patterns and anti-patterns."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def analyze(self, plan: TerraformPlan) -> list[PatternMatch]:
        """Identify patterns across the entire infrastructure plan."""
        matches: list[PatternMatch] = []
        resource_types = {r.resource_type for r in plan.resources}

        # EC2 + ALB pattern
        if "aws_instance" in resource_types and "aws_lb" in resource_types:
            ec2_count = len(plan.get_resources_by_type("aws_instance"))
            lambda_count = len(plan.get_resources_by_type("aws_lambda_function"))
            if lambda_count == 0:
                matches.append(
                    PatternMatch(
                        pattern_id="ARCH-001",
                        pattern_name="ec2_alb_no_serverless",
                        resource_id="plan",
                        confidence=0.7,
                        context={
                            "ec2_count": ec2_count,
                            "suggestion": "Evaluate Lambda + API Gateway for traffic <10k req/min",
                        },
                        severity="low",
                    )
                )

        # Multiple NAT Gateways
        nat_gateways = plan.get_resources_by_type("aws_nat_gateway")
        if len(nat_gateways) > 1:
            matches.append(
                PatternMatch(
                    pattern_id="ARCH-002",
                    pattern_name="multiple_nat_gateways",
                    resource_id="plan",
                    confidence=0.9,
                    context={
                        "nat_count": len(nat_gateways),
                        "monthly_cost": len(nat_gateways) * 32.85,
                        "suggestion": "Add VPC Endpoints for S3/DynamoDB/ECR to reduce NAT traffic",
                    },
                    severity="medium",
                )
            )

        # EKS without managed node groups (more expensive)
        eks_clusters = plan.get_resources_by_type("aws_eks_cluster")
        eks_node_groups = plan.get_resources_by_type("aws_eks_node_group")
        if eks_clusters and not eks_node_groups:
            matches.append(
                PatternMatch(
                    pattern_id="ARCH-003",
                    pattern_name="eks_self_managed_nodes",
                    resource_id="plan",
                    confidence=0.6,
                    context={
                        "suggestion": "Use managed node groups or Karpenter for better cost efficiency"
                    },
                    severity="low",
                )
            )

        # RDS without read replicas for production
        rds_instances = plan.get_resources_by_type("aws_db_instance")
        for rds in rds_instances:
            tags = plan.get_tags(rds)
            env = tags.get("Environment", tags.get("environment", "")).lower()
            if env in ("prod", "production"):
                replicas = [
                    r
                    for r in rds_instances
                    if r.get("replicate_source_db") or r.get("replica_mode")
                ]
                if not replicas:
                    matches.append(
                        PatternMatch(
                            pattern_id="ARCH-004",
                            pattern_name="rds_no_read_replica_prod",
                            resource_id=rds.id,
                            confidence=0.8,
                            context={
                                "suggestion": "Add aws_db_instance with replicate_source_db for read scaling"
                            },
                            severity="low",
                        )
                    )

        # ML-based classification
        ml_matches = self._analyze_with_ml(plan)
        matches.extend(ml_matches)

        self.logger.info("pattern_analysis_complete", matches_found=len(matches))
        return matches

    def _analyze_with_ml(self, plan: TerraformPlan) -> list[PatternMatch]:
        """Run ML classifier and convert results to PatternMatch objects."""
        try:
            from terrafinops.analysis.ml_models import (
                FeatureExtractor,
                ResourceClassifier,
            )

            extractor = FeatureExtractor()
            classifier = ResourceClassifier()

            features = extractor.extract(plan)
            if not features:
                return []

            results = classifier.predict(features)
            matches: list[PatternMatch] = []

            for result in results:
                if result.label in ("overprovisioned", "cost-risk"):
                    severity = "high" if result.label == "cost-risk" else "medium"
                    matches.append(
                        PatternMatch(
                            pattern_id=f"ML-{result.label.upper().replace('-', '_')}",
                            pattern_name=f"ml_{result.label.replace('-', '_')}",
                            resource_id=result.resource_id,
                            confidence=result.confidence,
                            context={
                                "label": result.label,
                                "explanation": result.explanation,
                                "top_features": dict(
                                    sorted(
                                        result.feature_importances.items(),
                                        key=lambda x: x[1],
                                        reverse=True,
                                    )[:3]
                                ),
                            },
                            severity=severity,
                        )
                    )

            return matches

        except Exception as e:
            self.logger.warning("ml_pattern_analysis_error", error=str(e))
            return []

    def score_architecture(self, plan: TerraformPlan) -> dict[str, Any]:
        """Score the overall architecture against FinOps best practices."""
        matches = self.analyze(plan)
        resource_types = {r.resource_type for r in plan.resources}

        scores = {
            "tagging": self._score_tagging(plan),
            "rightsizing": self._score_rightsizing(plan),
            "elasticity": self._score_elasticity(plan, resource_types),
            "multi_az": self._score_multi_az(plan),
        }

        overall = sum(scores.values()) // len(scores)
        return {
            "overall_score": overall,
            "scores": scores,
            "patterns_detected": len(matches),
            "grade": self._score_to_grade(overall),
        }

    def _score_tagging(self, plan: TerraformPlan) -> int:
        """Score tagging completeness (0-100)."""
        tagged = sum(1 for r in plan.get_aws_resources() if plan.get_tags(r))
        total = len(plan.get_aws_resources())
        if total == 0:
            return 100
        return int((tagged / total) * 100)

    def _score_rightsizing(self, plan: TerraformPlan) -> int:
        """Score instance sizing choices (0-100)."""
        score = 100
        for r in plan.get_aws_resources():
            if r.resource_type == "aws_instance":
                it = str(r.get("instance_type", ""))
                if any(it.startswith(f) for f in ("m5.8xl", "m5.12xl", "r5.8xl")):
                    score -= 15
        return max(0, score)

    def _score_elasticity(self, plan: TerraformPlan, resource_types: set[str]) -> int:
        """Score use of elastic/serverless patterns (0-100)."""
        score = 50  # baseline
        if "aws_autoscaling_group" in resource_types:
            score += 20
        if "aws_lambda_function" in resource_types:
            score += 15
        if "aws_ecs_service" in resource_types:
            score += 10
        if "aws_eks_node_group" in resource_types:
            score += 5
        return min(100, score)

    def _score_multi_az(self, plan: TerraformPlan) -> int:
        """Score multi-AZ configuration for resilience (0-100)."""
        score = 50
        for r in plan.get_resources_by_type("aws_db_instance"):
            if r.get("multi_az"):
                score += 20
                break
        nat_count = len(plan.get_resources_by_type("aws_nat_gateway"))
        if nat_count > 1:
            score += 10  # redundant NAT (good for HA, bad for cost)
        return min(100, score)

    def _score_to_grade(self, score: int) -> str:
        if score >= 90:
            return "A"
        if score >= 80:
            return "B"
        if score >= 70:
            return "C"
        if score >= 60:
            return "D"
        return "F"
