"""Cost calculation engine for Terraform resources.

Calculates estimated monthly costs using:
1. Hardcoded pricing tables (us-east-1, on-demand, Linux)
2. AWS Pricing API (when credentials available)
3. Fallback estimates for unknown resource types

All prices are in USD. Region defaults to us-east-1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import structlog

from terrafinops.core.parser import TerraformPlan, TerraformResource
from terrafinops.core.resource_mapper import AWSResourceMapper

logger = structlog.get_logger(__name__)

HOURS_PER_MONTH = 730.0  # 365 * 24 / 12

# ── EC2 On-Demand Pricing (us-east-1, Linux) ─────────────────────────────────
EC2_PRICING: dict[str, float] = {
    # T3 (Burstable General Purpose)
    "t3.nano": 0.0052,
    "t3.micro": 0.0104,
    "t3.small": 0.0208,
    "t3.medium": 0.0416,
    "t3.large": 0.0832,
    "t3.xlarge": 0.1664,
    "t3.2xlarge": 0.3328,
    # T3a (AMD)
    "t3a.nano": 0.0047,
    "t3a.micro": 0.0094,
    "t3a.small": 0.0188,
    "t3a.medium": 0.0376,
    "t3a.large": 0.0752,
    "t3a.xlarge": 0.1504,
    "t3a.2xlarge": 0.3008,
    # T4g (Graviton)
    "t4g.nano": 0.0042,
    "t4g.micro": 0.0084,
    "t4g.small": 0.0168,
    "t4g.medium": 0.0336,
    "t4g.large": 0.0672,
    "t4g.xlarge": 0.1344,
    "t4g.2xlarge": 0.2688,
    # M5 (General Purpose)
    "m5.large": 0.096,
    "m5.xlarge": 0.192,
    "m5.2xlarge": 0.384,
    "m5.4xlarge": 0.768,
    "m5.8xlarge": 1.536,
    "m5.12xlarge": 2.304,
    "m5.16xlarge": 3.072,
    "m5.24xlarge": 4.608,
    # M6i (Intel, General Purpose)
    "m6i.large": 0.096,
    "m6i.xlarge": 0.192,
    "m6i.2xlarge": 0.384,
    "m6i.4xlarge": 0.768,
    "m6i.8xlarge": 1.536,
    "m6i.12xlarge": 2.304,
    # M6g (Graviton)
    "m6g.large": 0.077,
    "m6g.xlarge": 0.154,
    "m6g.2xlarge": 0.308,
    "m6g.4xlarge": 0.616,
    "m6g.8xlarge": 1.232,
    # C5 (Compute Optimized)
    "c5.large": 0.085,
    "c5.xlarge": 0.17,
    "c5.2xlarge": 0.34,
    "c5.4xlarge": 0.68,
    "c5.9xlarge": 1.53,
    "c5.18xlarge": 3.06,
    # C6i (Intel, Compute Optimized)
    "c6i.large": 0.085,
    "c6i.xlarge": 0.17,
    "c6i.2xlarge": 0.34,
    "c6i.4xlarge": 0.68,
    "c6i.8xlarge": 1.36,
    # C6g (Graviton, Compute Optimized)
    "c6g.large": 0.068,
    "c6g.xlarge": 0.136,
    "c6g.2xlarge": 0.272,
    "c6g.4xlarge": 0.544,
    "c6g.8xlarge": 1.088,
    # R5 (Memory Optimized)
    "r5.large": 0.126,
    "r5.xlarge": 0.252,
    "r5.2xlarge": 0.504,
    "r5.4xlarge": 1.008,
    "r5.8xlarge": 2.016,
    "r5.12xlarge": 3.024,
    # R6i (Intel, Memory Optimized)
    "r6i.large": 0.126,
    "r6i.xlarge": 0.252,
    "r6i.2xlarge": 0.504,
    "r6i.4xlarge": 1.008,
    # R6g (Graviton, Memory Optimized)
    "r6g.large": 0.1008,
    "r6g.xlarge": 0.2016,
    "r6g.2xlarge": 0.4032,
    "r6g.4xlarge": 0.8064,
    # GPU
    "g4dn.xlarge": 0.526,
    "g4dn.2xlarge": 0.752,
    "g4dn.4xlarge": 1.204,
    "g4dn.8xlarge": 2.264,
    "g4dn.12xlarge": 3.912,
    "g4dn.16xlarge": 4.528,
    "p3.2xlarge": 3.06,
    "p3.8xlarge": 12.24,
    "p3.16xlarge": 24.48,
    "p4d.24xlarge": 32.77,
}

# ── RDS Pricing (us-east-1, per hour) ────────────────────────────────────────
RDS_PRICING: dict[str, dict[str, float]] = {
    "db.t3.micro": {"single": 0.017, "multi_az": 0.034},
    "db.t3.small": {"single": 0.034, "multi_az": 0.068},
    "db.t3.medium": {"single": 0.068, "multi_az": 0.136},
    "db.t3.large": {"single": 0.136, "multi_az": 0.272},
    "db.t3.xlarge": {"single": 0.272, "multi_az": 0.544},
    "db.t3.2xlarge": {"single": 0.544, "multi_az": 1.088},
    "db.t4g.micro": {"single": 0.016, "multi_az": 0.032},
    "db.t4g.small": {"single": 0.032, "multi_az": 0.064},
    "db.t4g.medium": {"single": 0.065, "multi_az": 0.130},
    "db.m5.large": {"single": 0.171, "multi_az": 0.342},
    "db.m5.xlarge": {"single": 0.342, "multi_az": 0.684},
    "db.m5.2xlarge": {"single": 0.684, "multi_az": 1.368},
    "db.m5.4xlarge": {"single": 1.368, "multi_az": 2.736},
    "db.m5.8xlarge": {"single": 2.736, "multi_az": 5.472},
    "db.m6g.large": {"single": 0.152, "multi_az": 0.304},
    "db.m6g.xlarge": {"single": 0.304, "multi_az": 0.608},
    "db.m6g.2xlarge": {"single": 0.608, "multi_az": 1.216},
    "db.r5.large": {"single": 0.240, "multi_az": 0.480},
    "db.r5.xlarge": {"single": 0.480, "multi_az": 0.960},
    "db.r5.2xlarge": {"single": 0.960, "multi_az": 1.920},
    "db.r5.4xlarge": {"single": 1.920, "multi_az": 3.840},
    "db.r6g.large": {"single": 0.192, "multi_az": 0.384},
    "db.r6g.xlarge": {"single": 0.384, "multi_az": 0.768},
    "db.r6g.2xlarge": {"single": 0.768, "multi_az": 1.536},
}

# ── ElastiCache (Redis/Memcached) Pricing ─────────────────────────────────────
ELASTICACHE_PRICING: dict[str, float] = {
    "cache.t3.micro": 0.017,
    "cache.t3.small": 0.034,
    "cache.t3.medium": 0.068,
    "cache.t4g.micro": 0.016,
    "cache.t4g.small": 0.032,
    "cache.t4g.medium": 0.065,
    "cache.m5.large": 0.156,
    "cache.m5.xlarge": 0.312,
    "cache.m5.2xlarge": 0.624,
    "cache.r5.large": 0.166,
    "cache.r5.xlarge": 0.332,
    "cache.r5.2xlarge": 0.664,
    "cache.r6g.large": 0.149,
    "cache.r6g.xlarge": 0.298,
    "cache.r6g.2xlarge": 0.596,
}

# ── Storage Pricing ───────────────────────────────────────────────────────────
S3_PRICING = {
    "storage_gb_month": 0.023,  # First 50 TB
    "put_per_1000": 0.005,
    "get_per_1000": 0.0004,
    "transfer_out_gb": 0.09,  # First 10TB to internet
}

EBS_PRICING: dict[str, float] = {  # per GB-month
    "gp2": 0.10,
    "gp3": 0.08,
    "io1": 0.125,
    "io2": 0.125,
    "st1": 0.045,
    "sc1": 0.025,
    "standard": 0.05,
}

# ── Networking ────────────────────────────────────────────────────────────────
LB_PRICING = {
    "alb_per_hour": 0.0225,
    "nlb_per_hour": 0.0225,
    "clb_per_hour": 0.025,
    "lcu_per_hour": 0.008,  # ALB LCU
    "nlcu_per_hour": 0.006,  # NLB LCU
}

NAT_GATEWAY_PRICING = {
    "per_hour": 0.045,
    "per_gb_processed": 0.045,
}

# ── EKS ──────────────────────────────────────────────────────────────────────
EKS_CLUSTER_PER_HOUR = 0.10  # $0.10/hr per cluster

# ── Lambda ───────────────────────────────────────────────────────────────────
LAMBDA_PRICING = {
    "per_million_requests": 0.20,
    "per_gb_second": 0.0000166667,
    "free_tier_requests": 1_000_000,
    "free_tier_gb_seconds": 400_000,
}


@dataclass
class ResourceCost:
    """Cost estimate for a single resource."""

    resource_id: str
    resource_type: str
    resource_name: str
    monthly_cost_usd: float
    hourly_cost_usd: float
    cost_components: dict[str, float] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    confidence: str = "medium"  # high | medium | low
    pricing_source: str = "hardcoded"  # hardcoded | aws_api | estimated

    @property
    def annual_cost_usd(self) -> float:
        return self.monthly_cost_usd * 12


@dataclass
class CostEstimate:
    """Complete cost estimate for a Terraform plan."""

    resource_costs: list[ResourceCost] = field(default_factory=list)
    total_monthly_usd: float = 0.0
    total_annual_usd: float = 0.0
    by_category: dict[str, float] = field(default_factory=dict)
    by_resource_type: dict[str, float] = field(default_factory=dict)
    top_cost_drivers: list[ResourceCost] = field(default_factory=list)
    uncosted_resources: list[str] = field(default_factory=list)
    region: str = "us-east-1"

    def add_resource_cost(self, rc: ResourceCost) -> None:
        self.resource_costs.append(rc)
        self.total_monthly_usd += rc.monthly_cost_usd
        self.total_annual_usd = self.total_monthly_usd * 12

    def finalize(self, mapper: AWSResourceMapper) -> None:
        """Compute aggregations after all resources added."""
        # By resource type
        for rc in self.resource_costs:
            self.by_resource_type[rc.resource_type] = (
                self.by_resource_type.get(rc.resource_type, 0.0) + rc.monthly_cost_usd
            )

        # By category
        for rc in self.resource_costs:
            info = mapper.get_resource_info(rc.resource_type)
            cat = info.category.value if info else "other"
            self.by_category[cat] = self.by_category.get(cat, 0.0) + rc.monthly_cost_usd

        # Top cost drivers (top 5)
        self.top_cost_drivers = sorted(
            self.resource_costs, key=lambda x: x.monthly_cost_usd, reverse=True
        )[:5]


class CostCalculator:
    """Calculates estimated monthly costs for Terraform resources."""

    def __init__(self, region: str = "us-east-1") -> None:
        self.region = region
        self.mapper = AWSResourceMapper()
        self.logger = structlog.get_logger(__name__)

    @staticmethod
    def _safe_int(value: Any, default: int) -> int:
        """Convert value to int, returning default for unresolved Terraform references like ${var.xxx}."""
        try:
            return int(value or default)
        except (ValueError, TypeError):
            return default

    def calculate(self, plan: TerraformPlan) -> CostEstimate:
        """Calculate total cost estimate for a Terraform plan."""
        estimate = CostEstimate(region=self.region)

        for resource in plan.resources:
            if not resource.is_aws:
                continue

            rc = self._calculate_resource(resource, plan)
            if rc is not None:
                estimate.add_resource_cost(rc)
            else:
                estimate.uncosted_resources.append(resource.id)

        estimate.finalize(self.mapper)
        self.logger.info(
            "cost_calculated",
            total_monthly=f"${estimate.total_monthly_usd:.2f}",
            resources_costed=len(estimate.resource_costs),
            uncosted=len(estimate.uncosted_resources),
        )
        return estimate

    def _calculate_resource(
        self, resource: TerraformResource, plan: TerraformPlan
    ) -> ResourceCost | None:
        """Route to the appropriate cost calculator for resource type."""
        handlers: dict[str, Any] = {
            "aws_instance": self._cost_ec2,
            "aws_db_instance": self._cost_rds,
            "aws_rds_cluster_instance": self._cost_rds_aurora,
            "aws_s3_bucket": self._cost_s3,
            "aws_lambda_function": self._cost_lambda,
            "aws_lb": self._cost_lb,
            "aws_alb": self._cost_lb,
            "aws_elb": self._cost_elb,
            "aws_nat_gateway": self._cost_nat_gateway,
            "aws_elasticache_cluster": self._cost_elasticache,
            "aws_elasticache_replication_group": self._cost_elasticache_rg,
            "aws_ebs_volume": self._cost_ebs,
            "aws_eks_cluster": self._cost_eks_cluster,
            "aws_autoscaling_group": self._cost_asg,
        }

        handler = handlers.get(resource.resource_type)
        if handler:
            return handler(resource)
        return None

    def _make_cost(
        self,
        resource: TerraformResource,
        monthly: float,
        components: dict[str, float] | None = None,
        assumptions: list[str] | None = None,
        confidence: str = "medium",
    ) -> ResourceCost:
        return ResourceCost(
            resource_id=resource.id,
            resource_type=resource.resource_type,
            resource_name=resource.resource_name,
            monthly_cost_usd=round(monthly, 4),
            hourly_cost_usd=round(monthly / HOURS_PER_MONTH, 6),
            cost_components=components or {},
            assumptions=assumptions or [],
            confidence=confidence,
        )

    def _cost_ec2(self, resource: TerraformResource) -> ResourceCost | None:
        instance_type = resource.get("instance_type", "t3.micro")
        if isinstance(instance_type, list):
            instance_type = instance_type[0] if instance_type else "t3.micro"

        hourly = EC2_PRICING.get(str(instance_type), 0.096)
        monthly = hourly * HOURS_PER_MONTH

        # Count attached EBS volumes
        root_block = resource.get("root_block_device", {})
        if isinstance(root_block, list):
            root_block = root_block[0] if root_block else {}
        root_size = int(root_block.get("volume_size", 20))
        root_type = root_block.get("volume_type", "gp3")
        ebs_monthly = root_size * EBS_PRICING.get(str(root_type), 0.08)

        total = monthly + ebs_monthly
        assumptions = [f"On-demand pricing, {self.region}"]
        if str(instance_type) not in EC2_PRICING:
            assumptions.append(
                f"⚠️ Instance type '{instance_type}' not in price table, using m5.large default"
            )

        return self._make_cost(
            resource,
            total,
            components={
                "compute": round(monthly, 4),
                "ebs_root": round(ebs_monthly, 4),
            },
            assumptions=assumptions,
            confidence="high" if str(instance_type) in EC2_PRICING else "low",
        )

    def _cost_rds(self, resource: TerraformResource) -> ResourceCost | None:
        instance_class = resource.get("instance_class", "db.t3.micro")
        if isinstance(instance_class, list):
            instance_class = instance_class[0] if instance_class else "db.t3.micro"

        multi_az = resource.get("multi_az", False)
        if isinstance(multi_az, list):
            multi_az = multi_az[0] if multi_az else False

        pricing = RDS_PRICING.get(
            str(instance_class), {"single": 0.171, "multi_az": 0.342}
        )
        az_key = "multi_az" if multi_az else "single"
        hourly = pricing[az_key]
        compute_monthly = hourly * HOURS_PER_MONTH

        # Storage cost
        allocated_storage = self._safe_int(resource.get("allocated_storage", 20), 20)
        storage_type = resource.get("storage_type", "gp2") or "gp2"
        if isinstance(storage_type, list):
            storage_type = storage_type[0] if storage_type else "gp2"
        storage_monthly = allocated_storage * EBS_PRICING.get(str(storage_type), 0.10)

        # Multi-AZ doubles storage cost
        if multi_az:
            storage_monthly *= 2

        total = compute_monthly + storage_monthly
        return self._make_cost(
            resource,
            total,
            components={
                "compute": round(compute_monthly, 4),
                "storage": round(storage_monthly, 4),
            },
            assumptions=[
                f"{'Multi-AZ' if multi_az else 'Single-AZ'}, {self.region}",
                f"{allocated_storage}GB {storage_type} storage",
            ],
            confidence="high" if str(instance_class) in RDS_PRICING else "low",
        )

    def _cost_rds_aurora(self, resource: TerraformResource) -> ResourceCost | None:
        instance_class = resource.get("instance_class", "db.r5.large")
        if isinstance(instance_class, list):
            instance_class = instance_class[0] if instance_class else "db.r5.large"

        pricing = RDS_PRICING.get(
            str(instance_class), {"single": 0.240, "multi_az": 0.480}
        )
        hourly = pricing["single"]
        monthly = hourly * HOURS_PER_MONTH
        return self._make_cost(
            resource,
            monthly,
            assumptions=[
                "Aurora instance pricing (storage billed separately via cluster)"
            ],
        )

    def _cost_s3(self, resource: TerraformResource) -> ResourceCost | None:
        # S3 cost depends entirely on usage — estimate as near-zero for static resource
        # Note to users about variable costs
        return self._make_cost(
            resource,
            0.50,  # Minimum S3 cost estimate
            components={"storage_estimate": 0.50},
            assumptions=[
                "⚠️ ESTIMATION: S3 costs are usage-based. Estimate assumes ~22GB storage.",
                "Real cost depends on: storage volume, requests, data transfer.",
            ],
            confidence="low",
        )

    def _cost_lambda(self, resource: TerraformResource) -> ResourceCost | None:
        memory_mb = self._safe_int(resource.get("memory_size", 128), 128)
        timeout_sec = self._safe_int(resource.get("timeout", 3), 3)

        # Estimate: 1M requests/month, avg duration = timeout * 0.3
        estimated_requests = 1_000_000
        avg_duration_sec = timeout_sec * 0.3
        gb_seconds = (memory_mb / 1024) * avg_duration_sec * estimated_requests

        compute_cost = (
            max(0, gb_seconds - LAMBDA_PRICING["free_tier_gb_seconds"])
            * LAMBDA_PRICING["per_gb_second"]
        )
        request_cost = (
            max(0, estimated_requests - LAMBDA_PRICING["free_tier_requests"])
            / 1_000_000
            * LAMBDA_PRICING["per_million_requests"]
        )
        total = compute_cost + request_cost

        return self._make_cost(
            resource,
            total,
            components={
                "compute": round(compute_cost, 4),
                "requests": round(request_cost, 4),
            },
            assumptions=[
                f"⚠️ ESTIMATION: Assumes 1M requests/month, {memory_mb}MB, ~{avg_duration_sec:.1f}s avg duration.",
                "Actual cost depends on real invocation patterns.",
            ],
            confidence="low",
        )

    def _cost_lb(self, resource: TerraformResource) -> ResourceCost | None:
        lb_type = resource.get("load_balancer_type", "application")
        if isinstance(lb_type, list):
            lb_type = lb_type[0] if lb_type else "application"

        if str(lb_type) == "network":
            hourly = LB_PRICING["nlb_per_hour"]
        else:
            hourly = LB_PRICING["alb_per_hour"]

        monthly_fixed = hourly * HOURS_PER_MONTH
        # Estimate 5 LCUs
        monthly_lcu = 5 * LB_PRICING["lcu_per_hour"] * HOURS_PER_MONTH
        total = monthly_fixed + monthly_lcu

        return self._make_cost(
            resource,
            total,
            components={
                "fixed": round(monthly_fixed, 4),
                "lcu_estimate": round(monthly_lcu, 4),
            },
            assumptions=["⚠️ ESTIMATION: LCU cost assumes 5 LCUs (traffic-dependent)"],
        )

    def _cost_elb(self, resource: TerraformResource) -> ResourceCost | None:
        monthly = LB_PRICING["clb_per_hour"] * HOURS_PER_MONTH
        return self._make_cost(resource, monthly, assumptions=["Classic Load Balancer"])

    def _cost_nat_gateway(self, resource: TerraformResource) -> ResourceCost | None:
        connectivity = resource.get("connectivity_type", "public")
        if str(connectivity) == "private":
            # Private NAT gateways have no hourly charge, only data processing
            hourly = 0.0
        else:
            hourly = NAT_GATEWAY_PRICING["per_hour"]

        compute_monthly = hourly * HOURS_PER_MONTH
        # Estimate 100GB/month data processing
        data_monthly = 100 * NAT_GATEWAY_PRICING["per_gb_processed"]
        total = compute_monthly + data_monthly

        return self._make_cost(
            resource,
            total,
            components={
                "hourly": round(compute_monthly, 4),
                "data_processing": round(data_monthly, 4),
            },
            assumptions=["⚠️ ESTIMATION: Data processing assumes 100GB/month."],
        )

    def _cost_elasticache(self, resource: TerraformResource) -> ResourceCost | None:
        node_type = resource.get("node_type", "cache.t3.micro")
        if isinstance(node_type, list):
            node_type = node_type[0] if node_type else "cache.t3.micro"

        num_nodes = self._safe_int(resource.get("num_cache_nodes", 1), 1)
        hourly = ELASTICACHE_PRICING.get(str(node_type), 0.156)
        monthly = hourly * HOURS_PER_MONTH * num_nodes

        return self._make_cost(
            resource,
            monthly,
            components={
                "nodes": num_nodes,
                "per_node_monthly": round(hourly * HOURS_PER_MONTH, 4),
            },
            assumptions=[f"{num_nodes} node(s) of {node_type}"],
            confidence="high" if str(node_type) in ELASTICACHE_PRICING else "low",
        )

    def _cost_elasticache_rg(self, resource: TerraformResource) -> ResourceCost | None:
        node_type = resource.get("node_type", "cache.r6g.large")
        if isinstance(node_type, list):
            node_type = node_type[0] if node_type else "cache.r6g.large"

        num_clusters = self._safe_int(resource.get("num_cache_clusters", 2), 2)
        hourly = ELASTICACHE_PRICING.get(str(node_type), 0.149)
        monthly = hourly * HOURS_PER_MONTH * num_clusters

        return self._make_cost(
            resource,
            monthly,
            assumptions=[f"Redis replication group, {num_clusters} shards"],
        )

    def _cost_ebs(self, resource: TerraformResource) -> ResourceCost | None:
        size = self._safe_int(resource.get("size", 20), 20)
        volume_type = resource.get("type", "gp3") or "gp3"
        if isinstance(volume_type, list):
            volume_type = volume_type[0] if volume_type else "gp3"

        monthly = size * EBS_PRICING.get(str(volume_type), 0.08)
        iops_monthly = 0.0
        if str(volume_type) in ("io1", "io2"):
            iops = self._safe_int(resource.get("iops", 3000), 3000)
            iops_monthly = iops * 0.065  # $0.065 per provisioned IOPS/month

        return self._make_cost(
            resource,
            monthly + iops_monthly,
            components={"storage": round(monthly, 4), "iops": round(iops_monthly, 4)},
            assumptions=[f"{size}GB {volume_type} volume"],
        )

    def _cost_eks_cluster(self, resource: TerraformResource) -> ResourceCost | None:
        monthly = EKS_CLUSTER_PER_HOUR * HOURS_PER_MONTH
        return self._make_cost(
            resource,
            monthly,
            assumptions=[
                "EKS control plane only. Worker nodes (EC2/Fargate) billed separately."
            ],
            confidence="high",
        )

    def _cost_asg(self, resource: TerraformResource) -> ResourceCost | None:
        # ASG itself is free; estimate based on desired_capacity and launch template
        desired = self._safe_int(resource.get("desired_capacity", 1), 1)
        min_size = self._safe_int(resource.get("min_size", 1), 1)

        # Use desired_capacity or min as baseline
        count = max(desired, min_size)

        # Try to get instance type from mixed_instances_policy or launch config
        instance_type = "m5.large"  # default
        mixed_policy = resource.get("mixed_instances_policy", {})
        if isinstance(mixed_policy, list):
            mixed_policy = mixed_policy[0] if mixed_policy else {}

        if mixed_policy:
            lt = mixed_policy.get("launch_template", {})
            if isinstance(lt, list):
                lt = lt[0] if lt else {}
            overrides = lt.get("override", [])
            if overrides and isinstance(overrides, list):
                first = overrides[0] if isinstance(overrides[0], dict) else {}
                instance_type = first.get("instance_type", "m5.large")

        hourly = EC2_PRICING.get(str(instance_type), 0.096)
        monthly = hourly * HOURS_PER_MONTH * count

        return self._make_cost(
            resource,
            monthly,
            assumptions=[
                f"⚠️ ESTIMATION: Based on {count} x {instance_type} at desired/min capacity.",
                "Actual ASG capacity varies with scaling policies.",
            ],
            confidence="low",
        )
