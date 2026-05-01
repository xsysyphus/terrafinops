"""Feature extraction for ML-based resource classification.

Converts Terraform resources into numeric feature vectors
suitable for scikit-learn classifiers.
"""

from __future__ import annotations

from dataclasses import dataclass

import structlog

from terrafinops.core.parser import TerraformPlan, TerraformResource

logger = structlog.get_logger(__name__)

# Instance size ordering — used to normalize instance type into 0.0-1.0 range
# Maps instance size suffix → tier (0=smallest, higher=larger)
INSTANCE_SIZE_TIERS: dict[str, float] = {
    "nano": 0.05,
    "micro": 0.10,
    "small": 0.15,
    "medium": 0.20,
    "large": 0.30,
    "xlarge": 0.45,
    "2xlarge": 0.55,
    "4xlarge": 0.65,
    "8xlarge": 0.75,
    "12xlarge": 0.82,
    "16xlarge": 0.88,
    "24xlarge": 0.93,
    "32xlarge": 0.97,
    "metal": 1.0,
}

# Instance family cost tier (1=cheapest, 5=most expensive)
INSTANCE_FAMILY_TIER: dict[str, float] = {
    "t3": 0.1,
    "t3a": 0.1,
    "t4g": 0.1,
    "m5": 0.4,
    "m6i": 0.4,
    "m6g": 0.35,
    "c5": 0.35,
    "c6i": 0.35,
    "c6g": 0.3,
    "r5": 0.6,
    "r6i": 0.6,
    "r6g": 0.55,
    "x1": 0.9,
    "x2": 0.95,
    "g4dn": 0.85,
    "p3": 0.95,
    "p4d": 1.0,
}

REQUIRED_TAGS = {"Environment", "Project", "Owner", "CostCenter"}


@dataclass
class ResourceFeatures:
    """Numeric feature vector for a single Terraform resource."""

    resource_id: str
    resource_type: str

    # Instance characteristics
    normalized_instance_size: float = 0.0  # 0.0=nano, 1.0=largest
    instance_family_cost_tier: float = 0.0  # 0.0=cheap (t3), 1.0=expensive (p4d)

    # Configuration quality
    has_all_required_tags: float = 0.0  # 0/1
    tag_completeness_ratio: float = 0.0  # 0.0-1.0 (tags present / required)
    is_production: float = 0.0  # 0/1

    # Observability
    monitoring_enabled: float = 0.0  # 0/1 (EC2 detailed monitoring)

    # Security
    is_encrypted: float = 0.0  # 0/1 (RDS/EBS encryption)
    is_publicly_accessible: float = 0.0  # 0/1 (RDS)
    has_deletion_protection: float = 0.0  # 0/1 (RDS)
    has_backup_enabled: float = 0.0  # 0/1 (RDS backup_retention > 0)

    # Storage
    has_lifecycle_policy: float = 0.0  # 0/1 (S3 — heuristic)

    # High availability
    multi_az: float = 0.0  # 0/1 (RDS)

    # Scaling risk
    autoscaling_ratio: float = 1.0  # max_size / min_size for ASG
    max_scale_factor: float = 1.0  # normalized max_size

    # Serverless risk
    memory_gb: float = 0.0  # Lambda memory in GB
    timeout_minutes: float = 0.0  # Lambda timeout in minutes
    memory_timeout_product: float = 0.0  # memory_gb * timeout_min (cost proxy)
    has_concurrency_limit: float = 0.0  # 0/1 (Lambda reserved_concurrent)

    # Derived risk score (rule-based, used as synthetic label hint)
    rule_based_risk_score: float = 0.0  # 0.0-1.0

    def to_vector(self) -> list[float]:
        """Return ordered numeric feature vector for ML."""
        return [
            self.normalized_instance_size,
            self.instance_family_cost_tier,
            self.has_all_required_tags,
            self.tag_completeness_ratio,
            self.is_production,
            self.monitoring_enabled,
            self.is_encrypted,
            self.is_publicly_accessible,
            self.has_deletion_protection,
            self.has_backup_enabled,
            self.has_lifecycle_policy,
            self.multi_az,
            self.autoscaling_ratio,
            self.max_scale_factor,
            self.memory_gb,
            self.timeout_minutes,
            self.memory_timeout_product,
            self.has_concurrency_limit,
        ]

    @classmethod
    def feature_names(cls) -> list[str]:
        return [
            "normalized_instance_size",
            "instance_family_cost_tier",
            "has_all_required_tags",
            "tag_completeness_ratio",
            "is_production",
            "monitoring_enabled",
            "is_encrypted",
            "is_publicly_accessible",
            "has_deletion_protection",
            "has_backup_enabled",
            "has_lifecycle_policy",
            "multi_az",
            "autoscaling_ratio",
            "max_scale_factor",
            "memory_gb",
            "timeout_minutes",
            "memory_timeout_product",
            "has_concurrency_limit",
        ]


class FeatureExtractor:
    """Extracts ML features from Terraform resources."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def extract(self, plan: TerraformPlan) -> list[ResourceFeatures]:
        """Extract feature vectors for all AWS resources in a plan."""
        features: list[ResourceFeatures] = []

        for resource in plan.get_aws_resources():
            try:
                feat = self._extract_resource(resource, plan)
                features.append(feat)
            except Exception as e:
                self.logger.warning(
                    "feature_extraction_error",
                    resource_id=resource.id,
                    error=str(e),
                )

        self.logger.info("features_extracted", count=len(features))
        return features

    def _extract_resource(
        self, resource: TerraformResource, plan: TerraformPlan
    ) -> ResourceFeatures:
        """Extract features for a single resource."""
        tags = plan.get_tags(resource)
        feat = ResourceFeatures(
            resource_id=resource.id,
            resource_type=resource.resource_type,
        )

        # Tag features
        present_tags = set(tags.keys())
        missing = REQUIRED_TAGS - present_tags
        feat.has_all_required_tags = 1.0 if not missing else 0.0
        feat.tag_completeness_ratio = (len(REQUIRED_TAGS) - len(missing)) / len(
            REQUIRED_TAGS
        )

        # Environment
        env = tags.get("Environment", tags.get("environment", "")).lower()
        feat.is_production = 1.0 if env in ("prod", "production") else 0.0

        # Resource-type-specific features
        if resource.resource_type == "aws_instance":
            self._extract_ec2_features(resource, feat)
        elif resource.resource_type == "aws_db_instance":
            self._extract_rds_features(resource, feat)
        elif resource.resource_type == "aws_lambda_function":
            self._extract_lambda_features(resource, feat)
        elif resource.resource_type == "aws_autoscaling_group":
            self._extract_asg_features(resource, feat)
        elif resource.resource_type in ("aws_ebs_volume",):
            self._extract_ebs_features(resource, feat)

        # Derive rule-based risk score
        feat.rule_based_risk_score = self._compute_risk_score(feat)
        return feat

    def _extract_ec2_features(self, r: TerraformResource, f: ResourceFeatures) -> None:
        instance_type = str(r.get("instance_type", "t3.micro"))
        f.normalized_instance_size = self._instance_size_score(instance_type)
        f.instance_family_cost_tier = self._instance_family_tier(instance_type)
        monitoring = r.get("monitoring", False)
        f.monitoring_enabled = 1.0 if monitoring else 0.0

    def _extract_rds_features(self, r: TerraformResource, f: ResourceFeatures) -> None:
        instance_class = str(r.get("instance_class", "db.t3.micro"))
        # Strip "db." prefix for size scoring
        it = instance_class.replace("db.", "")
        f.normalized_instance_size = self._instance_size_score(it)
        f.instance_family_cost_tier = self._instance_family_tier(it)

        encrypted = r.get("storage_encrypted", False)
        f.is_encrypted = 1.0 if encrypted else 0.0

        public = r.get("publicly_accessible", False)
        f.is_publicly_accessible = 1.0 if public else 0.0

        deletion_prot = r.get("deletion_protection", False)
        f.has_deletion_protection = 1.0 if deletion_prot else 0.0

        backup = r.get("backup_retention_period", None)
        if backup is not None:
            try:
                f.has_backup_enabled = 0.0 if int(backup) == 0 else 1.0
            except (ValueError, TypeError):
                f.has_backup_enabled = 1.0
        else:
            f.has_backup_enabled = 1.0  # assume default retention

        multi_az = r.get("multi_az", False)
        f.multi_az = 1.0 if multi_az else 0.0

    def _extract_lambda_features(
        self, r: TerraformResource, f: ResourceFeatures
    ) -> None:
        try:
            memory_mb = float(r.get("memory_size", 128) or 128)
        except (ValueError, TypeError):
            memory_mb = 128.0
        try:
            timeout_sec = float(r.get("timeout", 3) or 3)
        except (ValueError, TypeError):
            timeout_sec = 3.0

        f.memory_gb = memory_mb / 1024.0
        f.timeout_minutes = timeout_sec / 60.0
        f.memory_timeout_product = f.memory_gb * f.timeout_minutes

        concurrency = r.get("reserved_concurrent_executions", None)
        try:
            f.has_concurrency_limit = (
                1.0 if concurrency is not None and int(concurrency) >= 0 else 0.0
            )
        except (ValueError, TypeError):
            f.has_concurrency_limit = 0.0

    def _extract_asg_features(self, r: TerraformResource, f: ResourceFeatures) -> None:
        min_size = float(r.get("min_size", 1) or 1)
        max_size = float(r.get("max_size", 1) or 1)
        f.autoscaling_ratio = max_size / max(min_size, 1)
        f.max_scale_factor = min(max_size / 100.0, 1.0)

    def _extract_ebs_features(self, r: TerraformResource, f: ResourceFeatures) -> None:
        encrypted = r.get("encrypted", False)
        f.is_encrypted = 1.0 if encrypted else 0.0

    def _instance_size_score(self, instance_type: str) -> float:
        """Normalize instance size to 0.0-1.0."""
        if not instance_type:
            return 0.3
        parts = instance_type.split(".")
        if len(parts) < 2:
            return 0.3
        size = parts[-1].lower()
        return INSTANCE_SIZE_TIERS.get(size, 0.5)

    def _instance_family_tier(self, instance_type: str) -> float:
        """Return cost tier for instance family (0=cheap, 1=expensive)."""
        if not instance_type:
            return 0.4
        parts = instance_type.split(".")
        if len(parts) < 1:
            return 0.4
        family = parts[0].lower().replace("db.", "").replace("cache.", "")
        return INSTANCE_FAMILY_TIER.get(family, 0.4)

    def _compute_risk_score(self, f: ResourceFeatures) -> float:
        """Rule-based risk score 0.0-1.0 used as synthetic label hint."""
        score = 0.0

        # Negative signals (increase risk)
        if f.normalized_instance_size >= 0.75:  # Very large instance
            score += 0.25
        if not f.has_all_required_tags:
            score += 0.15
        if f.is_publicly_accessible:
            score += 0.30
        if not f.has_backup_enabled and f.is_production:
            score += 0.20
        if f.autoscaling_ratio > 10:
            score += 0.20
        if f.memory_timeout_product > 0.5:  # 512MB * 60s+
            score += 0.15
        if not f.monitoring_enabled and f.is_production:
            score += 0.10
        if not f.is_encrypted and f.is_production:
            score += 0.15

        # Positive signals (reduce risk)
        if f.has_all_required_tags:
            score -= 0.05
        if f.multi_az and f.is_production:
            score -= 0.05

        return max(0.0, min(1.0, score))
