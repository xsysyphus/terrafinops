"""Risk detection engine for Terraform resources.

Detects FinOps anti-patterns including:
- Overprovisioning (oversized instances)
- Missing lifecycle policies (uncontrolled storage growth)
- Absent or incomplete tagging (cost allocation failure)
- Dangerous autoscaling configurations
- On-demand resources where Reserved/Spot would be better
- Misconfigured or expensive networking
- Missing cost controls on variable-cost resources
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import structlog

from terrafinops.core.parser import TerraformPlan, TerraformResource
from terrafinops.core.resource_mapper import AWSResourceMapper

logger = structlog.get_logger(__name__)


class RiskLevel(StrEnum):
    CRITICAL = "CRITICAL"  # Immediate cost explosion risk
    HIGH = "HIGH"  # Significant cost waste
    MEDIUM = "MEDIUM"  # Moderate impact, worth addressing
    LOW = "LOW"  # Minor optimisation opportunity
    INFO = "INFO"  # Informational, no direct cost impact


class RiskCategory(StrEnum):
    OVERPROVISIONING = "overprovisioning"
    MISSING_TAGS = "missing_tags"
    MISSING_LIFECYCLE = "missing_lifecycle"
    AUTOSCALING = "autoscaling"
    PRICING_MODEL = "pricing_model"
    NETWORKING = "networking"
    STORAGE = "storage"
    SECURITY = "security"
    ENVIRONMENT = "environment"
    OBSERVABILITY = "observability"


@dataclass
class RiskFinding:
    """A detected risk or anti-pattern."""

    resource_id: str
    resource_type: str
    rule_id: str
    level: RiskLevel
    category: RiskCategory
    title: str
    description: str
    recommendation: str
    estimated_monthly_waste_usd: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def risk_score(self) -> int:
        """0-100 risk score derived from level."""
        scores = {
            RiskLevel.CRITICAL: 90,
            RiskLevel.HIGH: 70,
            RiskLevel.MEDIUM: 50,
            RiskLevel.LOW: 25,
            RiskLevel.INFO: 5,
        }
        return scores.get(self.level, 0)


@dataclass
class RiskReport:
    """Aggregated risk report for a Terraform plan."""

    findings: list[RiskFinding] = field(default_factory=list)
    total_score: int = 0
    estimated_monthly_waste_usd: float = 0.0

    def add(self, finding: RiskFinding) -> None:
        self.findings.append(finding)
        self.total_score = min(100, self.total_score + finding.risk_score // 5)
        self.estimated_monthly_waste_usd += finding.estimated_monthly_waste_usd

    @property
    def by_level(self) -> dict[str, list[RiskFinding]]:
        result: dict[str, list[RiskFinding]] = {}
        for f in self.findings:
            result.setdefault(f.level.value, []).append(f)
        return result

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.level == RiskLevel.CRITICAL)

    @property
    def high_count(self) -> int:
        return sum(1 for f in self.findings if f.level == RiskLevel.HIGH)

    def summary(self) -> dict[str, Any]:
        return {
            "total_findings": len(self.findings),
            "risk_score": self.total_score,
            "estimated_monthly_waste_usd": round(self.estimated_monthly_waste_usd, 2),
            "by_level": {k: len(v) for k, v in self.by_level.items()},
        }


# Required tags for proper cost allocation
REQUIRED_TAGS = {"Environment", "Project", "Owner", "CostCenter"}
RECOMMENDED_TAGS = {"Team", "Service", "ManagedBy"}

# Instance types considered "large" for general workloads
LARGE_EC2_INSTANCES = {
    "m5.8xlarge",
    "m5.12xlarge",
    "m5.16xlarge",
    "m5.24xlarge",
    "m6i.8xlarge",
    "m6i.12xlarge",
    "m6i.16xlarge",
    "r5.8xlarge",
    "r5.12xlarge",
    "r5.16xlarge",
    "c5.9xlarge",
    "c5.18xlarge",
    "c6i.8xlarge",
    "p3.8xlarge",
    "p3.16xlarge",
    "p4d.24xlarge",
    "g4dn.12xlarge",
    "g4dn.16xlarge",
}

# Instance families better served by Graviton
GRAVITON_ALTERNATIVES = {
    "m5": "m6g",
    "m6i": "m6g",
    "c5": "c6g",
    "c6i": "c6g",
    "r5": "r6g",
    "r6i": "r6g",
    "t3": "t4g",
    "t3a": "t4g",
}


class RiskDetector:
    """Detects FinOps risk patterns in Terraform resources."""

    def __init__(self, required_tags: set[str] | None = None) -> None:
        self.required_tags = required_tags or REQUIRED_TAGS
        self.mapper = AWSResourceMapper()
        self.logger = structlog.get_logger(__name__)

    def analyze(self, plan: TerraformPlan) -> RiskReport:
        """Run all risk detection rules against a Terraform plan."""
        report = RiskReport()

        for resource in plan.resources:
            if not resource.is_aws:
                continue

            tags = plan.get_tags(resource)
            findings = self._run_rules(resource, tags, plan)
            for finding in findings:
                report.add(finding)

        # Plan-level checks
        report.findings.extend(self._check_plan_level(plan))

        self.logger.info(
            "risk_analysis_complete",
            total_findings=len(report.findings),
            risk_score=report.total_score,
            critical=report.critical_count,
            high=report.high_count,
        )
        return report

    def _run_rules(
        self,
        resource: TerraformResource,
        tags: dict[str, str],
        plan: TerraformPlan,
    ) -> list[RiskFinding]:
        """Apply all applicable rules to a resource."""
        findings: list[RiskFinding] = []

        rules = [
            self._check_tags,
            self._check_ec2_overprovisioning,
            self._check_rds_issues,
            self._check_s3_lifecycle,
            self._check_nat_gateway,
            self._check_autoscaling,
            self._check_lambda,
            self._check_ebs,
            self._check_graviton_opportunity,
        ]

        for rule in rules:
            try:
                result = rule(resource, tags)
                if result:
                    if isinstance(result, list):
                        findings.extend(result)
                    else:
                        findings.append(result)
            except Exception as e:
                self.logger.warning(
                    "rule_error", rule=rule.__name__, resource=resource.id, error=str(e)
                )

        return findings

    def _make_finding(
        self,
        resource: TerraformResource,
        rule_id: str,
        level: RiskLevel,
        category: RiskCategory,
        title: str,
        description: str,
        recommendation: str,
        waste_usd: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> RiskFinding:
        return RiskFinding(
            resource_id=resource.id,
            resource_type=resource.resource_type,
            rule_id=rule_id,
            level=level,
            category=category,
            title=title,
            description=description,
            recommendation=recommendation,
            estimated_monthly_waste_usd=waste_usd,
            metadata=metadata or {},
        )

    # ── TAG CHECKS ────────────────────────────────────────────────────────────

    def _check_tags(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding]:
        findings: list[RiskFinding] = []
        info = self.mapper.get_resource_info(resource.resource_type)
        if not info or not info.billable:
            return findings

        missing = self.required_tags - set(tags.keys())
        if missing:
            level = RiskLevel.HIGH if len(missing) >= 3 else RiskLevel.MEDIUM
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="TAGS-001",
                    level=level,
                    category=RiskCategory.MISSING_TAGS,
                    title=f"Missing required tags: {', '.join(sorted(missing))}",
                    description=(
                        f"Resource '{resource.id}' is missing {len(missing)} required tags. "
                        "Without proper tagging, costs cannot be allocated to teams/projects, "
                        "making FinOps analysis impossible."
                    ),
                    recommendation=(
                        f"Add the following tags: {', '.join(sorted(missing))}. "
                        'Example: tags = {{ Environment = "prod", Project = "my-app", '
                        'Owner = "team@company.com", CostCenter = "CC-001" }}'
                    ),
                    metadata={
                        "missing_tags": list(missing),
                        "present_tags": list(tags.keys()),
                    },
                )
            )

        # Check for non-standard casing
        for key in tags:
            if key != key.title().replace(" ", "") and key not in self.required_tags:
                # Allow standard AWS tag naming conventions
                pass

        return findings

    # ── EC2 CHECKS ────────────────────────────────────────────────────────────

    def _check_ec2_overprovisioning(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding]:
        if resource.resource_type != "aws_instance":
            return []

        findings: list[RiskFinding] = []
        instance_type = str(resource.get("instance_type", ""))
        if not instance_type:
            return findings

        # Check for very large instances
        if instance_type in LARGE_EC2_INSTANCES:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="EC2-001",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.OVERPROVISIONING,
                    title=f"Very large EC2 instance: {instance_type}",
                    description=(
                        f"Instance '{resource.id}' uses {instance_type}. Large instances "
                        "without documented workload requirements are a common source of waste. "
                        "Verify this size is justified by actual utilization metrics."
                    ),
                    recommendation=(
                        "Check CloudWatch CPU/Memory metrics. Consider rightsizing to a smaller "
                        "instance or using a Spot Instance/Savings Plan. If this serves predictable "
                        "load, evaluate Reserved Instances for 30-60% savings."
                    ),
                    waste_usd=50.0,  # Conservative estimate
                    metadata={"instance_type": instance_type},
                )
            )

        # Check for missing monitoring (makes rightsizing impossible)
        monitoring = resource.get("monitoring", False)
        if not monitoring:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="EC2-002",
                    level=RiskLevel.MEDIUM,
                    category=RiskCategory.OBSERVABILITY,
                    title="Detailed monitoring disabled on EC2 instance",
                    description=(
                        f"Instance '{resource.id}' has detailed monitoring disabled (monitoring = false). "
                        "Without 1-minute granularity metrics, rightsizing decisions lack data."
                    ),
                    recommendation=(
                        "Enable: monitoring = true. This costs ~$3.50/month per instance but "
                        "provides the data needed to identify rightsizing opportunities."
                    ),
                )
            )

        # Check for on-demand without savings plan hints (via tags or comments)
        env = tags.get("Environment", tags.get("environment", "")).lower()
        if env in ("prod", "production") and instance_type.startswith(
            ("m5", "m6", "c5", "r5")
        ):
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="EC2-003",
                    level=RiskLevel.MEDIUM,
                    category=RiskCategory.PRICING_MODEL,
                    title="Production EC2 without Savings Plan analysis",
                    description=(
                        f"Instance '{resource.id}' is tagged as production environment and running "
                        f"on-demand. Production workloads with predictable usage qualify for "
                        "Savings Plans or Reserved Instances."
                    ),
                    recommendation=(
                        "Evaluate AWS Compute Savings Plans (up to 66% savings) or EC2 Reserved "
                        "Instances (up to 72% savings) for this production instance."
                    ),
                )
            )

        return findings

    # ── RDS CHECKS ────────────────────────────────────────────────────────────

    def _check_rds_issues(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding]:
        if resource.resource_type != "aws_db_instance":
            return []

        findings: list[RiskFinding] = []

        # Check for missing deletion protection in prod
        env = tags.get("Environment", tags.get("environment", "")).lower()
        deletion_protection = resource.get("deletion_protection", False)
        if env in ("prod", "production") and not deletion_protection:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="RDS-001",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.SECURITY,
                    title="Production RDS without deletion protection",
                    description=(
                        f"RDS instance '{resource.id}' is tagged as production but lacks "
                        "deletion_protection = true. Accidental deletion could cause catastrophic "
                        "data loss and recovery costs."
                    ),
                    recommendation="Add: deletion_protection = true",
                )
            )

        # Check for missing backup retention
        backup_window = resource.get("backup_retention_period", None)
        try:
            backup_int = int(backup_window) if backup_window is not None else None
        except (ValueError, TypeError):
            backup_int = None
        if backup_int is not None and backup_int == 0:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="RDS-002",
                    level=RiskLevel.CRITICAL,
                    category=RiskCategory.SECURITY,
                    title="RDS automated backups disabled",
                    description=(
                        f"RDS instance '{resource.id}' has backup_retention_period = 0. "
                        "Automated backups are disabled, violating data durability best practices "
                        "and creating compliance risk."
                    ),
                    recommendation="Set backup_retention_period >= 7 (7 days minimum, 35 max). "
                    "Storage cost is ~$0.095/GB-month.",
                )
            )

        # Check for non-encrypted storage
        encrypted = resource.get("storage_encrypted", False)
        if not encrypted:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="RDS-003",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.SECURITY,
                    title="RDS storage encryption disabled",
                    description=(
                        f"RDS instance '{resource.id}' is not encrypted at rest. "
                        "This is a security risk and may violate compliance requirements "
                        "(SOC2, PCI-DSS, HIPAA)."
                    ),
                    recommendation="Set storage_encrypted = true. No additional cost for encryption.",
                )
            )

        # Check for public accessibility
        publicly_accessible = resource.get("publicly_accessible", False)
        if publicly_accessible:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="RDS-004",
                    level=RiskLevel.CRITICAL,
                    category=RiskCategory.SECURITY,
                    title="RDS instance is publicly accessible",
                    description=(
                        f"RDS instance '{resource.id}' has publicly_accessible = true. "
                        "Databases should never be directly exposed to the internet."
                    ),
                    recommendation=(
                        "Set publicly_accessible = false. Use VPC, private subnets, "
                        "and security groups. Access via bastion host or VPN."
                    ),
                )
            )

        return findings

    # ── S3 CHECKS ─────────────────────────────────────────────────────────────

    def _check_s3_lifecycle(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding] | None:
        if resource.resource_type != "aws_s3_bucket":
            return None

        findings: list[RiskFinding] = []

        # Check for lifecycle rules (via aws_s3_bucket_lifecycle_configuration)
        # This is checked at plan level, but we flag the bucket itself
        versioning_config = resource.get("versioning", {})
        if isinstance(versioning_config, list):
            versioning_config = versioning_config[0] if versioning_config else {}

        versioning_enabled = False
        if isinstance(versioning_config, dict):
            versioning_enabled = bool(versioning_config.get("enabled", False))

        if versioning_enabled:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="S3-001",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.MISSING_LIFECYCLE,
                    title="S3 bucket with versioning enabled but likely missing lifecycle policy",
                    description=(
                        f"S3 bucket '{resource.id}' has versioning enabled but likely lacks a "
                        "lifecycle policy. Versioned objects accumulate indefinitely, causing "
                        "unbounded storage growth and cost increases."
                    ),
                    recommendation=(
                        "Add aws_s3_bucket_lifecycle_configuration with a rule to expire "
                        "noncurrent versions after 30-90 days. Example: \n"
                        "  noncurrent_version_expiration { noncurrent_days = 30 }"
                    ),
                    waste_usd=10.0,
                )
            )

        # Check for server-side encryption
        # This should be via aws_s3_bucket_server_side_encryption_configuration
        findings.append(
            self._make_finding(
                resource,
                rule_id="S3-002",
                level=RiskLevel.INFO,
                category=RiskCategory.STORAGE,
                title="Verify S3 bucket has lifecycle policy, encryption, and access logging",
                description=(
                    f"S3 bucket '{resource.id}' — ensure separate resources exist for: "
                    "lifecycle configuration, server-side encryption, access logging, "
                    "and public access block."
                ),
                recommendation=(
                    "Use: aws_s3_bucket_lifecycle_configuration, "
                    "aws_s3_bucket_server_side_encryption_configuration, "
                    "aws_s3_bucket_public_access_block"
                ),
            )
        )

        return findings

    # ── NAT GATEWAY CHECKS ────────────────────────────────────────────────────

    def _check_nat_gateway(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> RiskFinding | None:
        if resource.resource_type != "aws_nat_gateway":
            return None

        return self._make_finding(
            resource,
            rule_id="NET-001",
            level=RiskLevel.MEDIUM,
            category=RiskCategory.NETWORKING,
            title="NAT Gateway — high fixed cost resource",
            description=(
                f"NAT Gateway '{resource.id}' costs $0.045/hr (~$32.85/month) + $0.045/GB processed. "
                "Each NAT Gateway is a significant fixed cost. Multiple NAT Gateways across AZs "
                "multiply this cost."
            ),
            recommendation=(
                "Ensure NAT Gateway is necessary. Alternatives:\n"
                "- VPC Endpoints for AWS services (S3, DynamoDB, ECR) to avoid NAT costs\n"
                "- NAT Instance (EC2 t4g.nano = $3/month) for low-traffic non-prod environments\n"
                "- Private NAT Gateway for VPC-to-VPC traffic"
            ),
            waste_usd=0.0,
        )

    # ── AUTOSCALING CHECKS ────────────────────────────────────────────────────

    def _check_autoscaling(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding]:
        if resource.resource_type != "aws_autoscaling_group":
            return []

        findings: list[RiskFinding] = []
        min_size = resource.get("min_size", 1)
        max_size = resource.get("max_size", 1)
        resource.get("desired_capacity", None)

        try:
            min_size = int(min_size) if min_size is not None else 1
            max_size = int(max_size) if max_size is not None else 1
        except (ValueError, TypeError):
            return findings

        # Dangerous: max unbounded relative to min
        if max_size > min_size * 10 and max_size > 20:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="ASG-001",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.AUTOSCALING,
                    title=f"ASG max_size ({max_size}) is >10x min_size ({min_size})",
                    description=(
                        f"AutoScaling Group '{resource.id}' has min={min_size} but max={max_size}. "
                        "A traffic spike or runaway scaling event could cause unexpected cost explosion. "
                        f"At max capacity, this could reach {max_size}x the baseline cost."
                    ),
                    recommendation=(
                        "Review max_size. For most workloads, max_size should be 2-3x min_size. "
                        "Add CloudWatch billing alarms as a safety net."
                    ),
                    metadata={"min_size": min_size, "max_size": max_size},
                )
            )

        # Min size of 0 in production
        if min_size == 0:
            env = tags.get("Environment", "").lower()
            if env in ("prod", "production"):
                findings.append(
                    self._make_finding(
                        resource,
                        rule_id="ASG-002",
                        level=RiskLevel.MEDIUM,
                        category=RiskCategory.AUTOSCALING,
                        title="Production ASG allows scaling to 0 instances",
                        description=(
                            f"ASG '{resource.id}' is tagged as production but min_size=0 allows "
                            "complete scale-down, causing production outages."
                        ),
                        recommendation="Set min_size >= 1 for production ASGs.",
                    )
                )

        return findings

    # ── LAMBDA CHECKS ─────────────────────────────────────────────────────────

    def _check_lambda(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> list[RiskFinding]:
        if resource.resource_type != "aws_lambda_function":
            return []

        findings: list[RiskFinding] = []
        try:
            memory_mb = int(resource.get("memory_size", 128) or 128)
        except (ValueError, TypeError):
            memory_mb = 128
        try:
            timeout_sec = int(resource.get("timeout", 3) or 3)
        except (ValueError, TypeError):
            timeout_sec = 3

        # Large memory + long timeout = high cost pattern
        if memory_mb >= 1024 and timeout_sec >= 300:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="LAMBDA-001",
                    level=RiskLevel.HIGH,
                    category=RiskCategory.OVERPROVISIONING,
                    title=f"Lambda: high memory ({memory_mb}MB) + long timeout ({timeout_sec}s)",
                    description=(
                        f"Lambda '{resource.id}' has {memory_mb}MB memory and {timeout_sec}s timeout. "
                        "Cost is proportional to memory × duration. High values without optimization "
                        "lead to unnecessary charges, especially at scale."
                    ),
                    recommendation=(
                        "Profile the function with AWS Lambda Power Tuning tool. "
                        "Often, reducing memory from 1024MB to 512MB cuts cost in half "
                        "with minimal impact on latency. Consider Step Functions for "
                        "long-running workflows instead of Lambda timeouts."
                    ),
                    metadata={"memory_mb": memory_mb, "timeout_sec": timeout_sec},
                )
            )

        # Check for missing reserved concurrency (unbounded cost)
        reserved_concurrency = resource.get("reserved_concurrent_executions", None)
        if reserved_concurrency is None:
            findings.append(
                self._make_finding(
                    resource,
                    rule_id="LAMBDA-002",
                    level=RiskLevel.LOW,
                    category=RiskCategory.AUTOSCALING,
                    title="Lambda without reserved concurrency limit",
                    description=(
                        f"Lambda '{resource.id}' has no reserved_concurrent_executions limit. "
                        "In a runaway invocation scenario, Lambda can scale to thousands of "
                        "concurrent executions, causing cost spikes."
                    ),
                    recommendation=(
                        "Set reserved_concurrent_executions to limit maximum concurrent "
                        "executions. Value of -1 removes the limit entirely. "
                        "For critical functions, set a reasonable upper bound."
                    ),
                )
            )

        return findings

    # ── EBS CHECKS ────────────────────────────────────────────────────────────

    def _check_ebs(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> RiskFinding | None:
        if resource.resource_type != "aws_ebs_volume":
            return None

        volume_type = str(resource.get("type", "gp2"))
        if volume_type == "gp2":
            try:
                size = int(resource.get("size", 0) or 0)
            except (ValueError, TypeError):
                size = 0
            return self._make_finding(
                resource,
                rule_id="EBS-001",
                level=RiskLevel.LOW,
                category=RiskCategory.STORAGE,
                title="EBS volume using gp2 — consider migrating to gp3",
                description=(
                    f"EBS volume '{resource.id}' uses gp2 ($0.10/GB-month). "
                    "gp3 offers 20% better price ($0.08/GB-month) with configurable "
                    "IOPS/throughput without provisioning overhead."
                ),
                recommendation='Change type = "gp3". Estimated savings: '
                f"${size * 0.02:.2f}/month on {size}GB volume.",
                waste_usd=round(size * 0.02, 2),
            )
        return None

    # ── GRAVITON CHECKS ───────────────────────────────────────────────────────

    def _check_graviton_opportunity(
        self, resource: TerraformResource, tags: dict[str, str]
    ) -> RiskFinding | None:
        if resource.resource_type not in (
            "aws_instance",
            "aws_db_instance",
            "aws_elasticache_cluster",
            "aws_elasticache_replication_group",
        ):
            return None

        instance_type = str(
            resource.get("instance_type")
            or resource.get("instance_class")
            or resource.get("node_type")
            or ""
        )
        if not instance_type:
            return None

        family = instance_type.split(".")[0]
        alternative_family = GRAVITON_ALTERNATIVES.get(family)
        if not alternative_family:
            return None

        return self._make_finding(
            resource,
            rule_id="GRAVITON-001",
            level=RiskLevel.LOW,
            category=RiskCategory.PRICING_MODEL,
            title=f"Graviton alternative available: {family} → {alternative_family}",
            description=(
                f"Resource '{resource.id}' uses {instance_type} ({family} family). "
                f"AWS Graviton3 ({alternative_family}) processors offer up to 20% better "
                "price/performance. No application code changes required for most workloads."
            ),
            recommendation=(
                f"Test with {alternative_family}.{instance_type.split('.', 1)[1] if '.' in instance_type else 'large'} "
                "in a non-production environment first. "
                "Compatible with most Linux workloads, Python, Node.js, Java, Go, Rust."
            ),
            metadata={
                "current_family": family,
                "recommended_family": alternative_family,
            },
        )

    # ── PLAN-LEVEL CHECKS ─────────────────────────────────────────────────────

    def _check_plan_level(self, plan: TerraformPlan) -> list[RiskFinding]:
        """Checks that span multiple resources or the entire plan."""
        findings: list[RiskFinding] = []

        # Check for multiple NAT Gateways without VPC endpoints
        nat_gateways = plan.get_resources_by_type("aws_nat_gateway")
        vpc_endpoints = plan.get_resources_by_type("aws_vpc_endpoint")
        s3_endpoints = [e for e in vpc_endpoints if "s3" in str(e.config).lower()]
        [e for e in vpc_endpoints if "dynamodb" in str(e.config).lower()]

        if len(nat_gateways) >= 2 and not s3_endpoints:
            # Create a synthetic finding for missing S3 VPC endpoint
            findings.append(
                RiskFinding(
                    resource_id="plan",
                    resource_type="plan",
                    rule_id="NET-002",
                    level=RiskLevel.MEDIUM,
                    category=RiskCategory.NETWORKING,
                    title=f"{len(nat_gateways)} NAT Gateways without S3 VPC Endpoint",
                    description=(
                        f"Plan has {len(nat_gateways)} NAT Gateways but no S3 VPC Endpoint. "
                        "S3 traffic from private subnets traverses NAT Gateway, incurring "
                        "$0.045/GB charges. For high-volume S3 access, this is significant waste."
                    ),
                    recommendation=(
                        'Add aws_vpc_endpoint for S3 (type = "Gateway", free). '
                        "This routes S3 traffic directly from private subnets without NAT Gateway costs."
                    ),
                    estimated_monthly_waste_usd=20.0,
                )
            )

        # Check environment segregation
        all_tags: list[dict[str, str]] = []
        for resource in plan.resources:
            if resource.is_aws:
                all_tags.append(plan.get_tags(resource))

        if all_tags:
            env_values = {
                tags.get("Environment", tags.get("environment", ""))
                for tags in all_tags
            }
            env_values.discard("")
            if len(env_values) > 1:
                findings.append(
                    RiskFinding(
                        resource_id="plan",
                        resource_type="plan",
                        rule_id="ENV-001",
                        level=RiskLevel.HIGH,
                        category=RiskCategory.ENVIRONMENT,
                        title=f"Multiple environments in single Terraform plan: {env_values}",
                        description=(
                            f"Resources are tagged with multiple environments: {env_values}. "
                            "Mixing environments in one plan risks accidental cross-environment "
                            "changes and makes cost allocation ambiguous."
                        ),
                        recommendation=(
                            "Separate environments into distinct Terraform workspaces or directories. "
                            "Use Terragrunt or workspace-based isolation."
                        ),
                        estimated_monthly_waste_usd=0.0,
                    )
                )

        return findings
