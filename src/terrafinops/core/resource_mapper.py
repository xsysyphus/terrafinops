"""AWS resource mapping — translates Terraform resource types to cloud resource metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class CloudProvider(StrEnum):
    AWS = "aws"
    AZURE = "azure"
    GCP = "gcp"
    UNKNOWN = "unknown"


class ResourceCategory(StrEnum):
    COMPUTE = "compute"
    DATABASE = "database"
    STORAGE = "storage"
    NETWORKING = "networking"
    SERVERLESS = "serverless"
    CONTAINER = "container"
    CACHE = "cache"
    QUEUE = "queue"
    CDN = "cdn"
    SECURITY = "security"
    MONITORING = "monitoring"
    OTHER = "other"


@dataclass
class ResourceInfo:
    """Metadata about a mapped cloud resource."""

    terraform_type: str
    service_name: str
    category: ResourceCategory
    provider: CloudProvider
    display_name: str
    billable: bool = True
    cost_dimensions: list[str] = field(default_factory=list)
    tags_field: str = "tags"
    description: str = ""

    def __repr__(self) -> str:
        return f"ResourceInfo({self.service_name}: {self.display_name})"


# AWS resource type registry
AWS_RESOURCE_REGISTRY: dict[str, ResourceInfo] = {
    # ── Compute ──────────────────────────────────────────────────────────────
    "aws_instance": ResourceInfo(
        terraform_type="aws_instance",
        service_name="EC2",
        category=ResourceCategory.COMPUTE,
        provider=CloudProvider.AWS,
        display_name="EC2 Instance",
        cost_dimensions=["instance_type", "ami", "ebs_optimized"],
        description="Amazon EC2 virtual machine instance",
    ),
    "aws_launch_template": ResourceInfo(
        terraform_type="aws_launch_template",
        service_name="EC2",
        category=ResourceCategory.COMPUTE,
        provider=CloudProvider.AWS,
        display_name="EC2 Launch Template",
        billable=False,
        cost_dimensions=["instance_type"],
    ),
    "aws_autoscaling_group": ResourceInfo(
        terraform_type="aws_autoscaling_group",
        service_name="EC2 Auto Scaling",
        category=ResourceCategory.COMPUTE,
        provider=CloudProvider.AWS,
        display_name="Auto Scaling Group",
        cost_dimensions=["min_size", "max_size", "desired_capacity"],
    ),
    "aws_spot_instance_request": ResourceInfo(
        terraform_type="aws_spot_instance_request",
        service_name="EC2 Spot",
        category=ResourceCategory.COMPUTE,
        provider=CloudProvider.AWS,
        display_name="EC2 Spot Instance",
        cost_dimensions=["instance_type", "spot_price"],
    ),
    # ── Serverless ───────────────────────────────────────────────────────────
    "aws_lambda_function": ResourceInfo(
        terraform_type="aws_lambda_function",
        service_name="Lambda",
        category=ResourceCategory.SERVERLESS,
        provider=CloudProvider.AWS,
        display_name="Lambda Function",
        cost_dimensions=["memory_size", "timeout", "architectures"],
        description="AWS Lambda serverless function",
    ),
    # ── Database ─────────────────────────────────────────────────────────────
    "aws_db_instance": ResourceInfo(
        terraform_type="aws_db_instance",
        service_name="RDS",
        category=ResourceCategory.DATABASE,
        provider=CloudProvider.AWS,
        display_name="RDS Instance",
        cost_dimensions=["instance_class", "engine", "multi_az", "allocated_storage"],
        description="Amazon RDS relational database instance",
    ),
    "aws_rds_cluster": ResourceInfo(
        terraform_type="aws_rds_cluster",
        service_name="Aurora",
        category=ResourceCategory.DATABASE,
        provider=CloudProvider.AWS,
        display_name="Aurora Cluster",
        cost_dimensions=["engine", "engine_mode", "database_name"],
    ),
    "aws_rds_cluster_instance": ResourceInfo(
        terraform_type="aws_rds_cluster_instance",
        service_name="Aurora",
        category=ResourceCategory.DATABASE,
        provider=CloudProvider.AWS,
        display_name="Aurora Cluster Instance",
        cost_dimensions=["instance_class", "engine"],
    ),
    "aws_dynamodb_table": ResourceInfo(
        terraform_type="aws_dynamodb_table",
        service_name="DynamoDB",
        category=ResourceCategory.DATABASE,
        provider=CloudProvider.AWS,
        display_name="DynamoDB Table",
        cost_dimensions=["billing_mode", "read_capacity", "write_capacity"],
    ),
    "aws_elasticache_cluster": ResourceInfo(
        terraform_type="aws_elasticache_cluster",
        service_name="ElastiCache",
        category=ResourceCategory.CACHE,
        provider=CloudProvider.AWS,
        display_name="ElastiCache Cluster",
        cost_dimensions=["node_type", "num_cache_nodes", "engine"],
    ),
    "aws_elasticache_replication_group": ResourceInfo(
        terraform_type="aws_elasticache_replication_group",
        service_name="ElastiCache",
        category=ResourceCategory.CACHE,
        provider=CloudProvider.AWS,
        display_name="ElastiCache Replication Group",
        cost_dimensions=["node_type", "num_cache_clusters"],
    ),
    # ── Storage ──────────────────────────────────────────────────────────────
    "aws_s3_bucket": ResourceInfo(
        terraform_type="aws_s3_bucket",
        service_name="S3",
        category=ResourceCategory.STORAGE,
        provider=CloudProvider.AWS,
        display_name="S3 Bucket",
        cost_dimensions=["bucket"],
        description="Amazon S3 storage bucket",
    ),
    "aws_ebs_volume": ResourceInfo(
        terraform_type="aws_ebs_volume",
        service_name="EBS",
        category=ResourceCategory.STORAGE,
        provider=CloudProvider.AWS,
        display_name="EBS Volume",
        cost_dimensions=["size", "type", "iops"],
    ),
    "aws_efs_file_system": ResourceInfo(
        terraform_type="aws_efs_file_system",
        service_name="EFS",
        category=ResourceCategory.STORAGE,
        provider=CloudProvider.AWS,
        display_name="EFS File System",
        cost_dimensions=["throughput_mode", "performance_mode"],
    ),
    # ── Networking ───────────────────────────────────────────────────────────
    "aws_lb": ResourceInfo(
        terraform_type="aws_lb",
        service_name="ALB/NLB",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="Load Balancer",
        cost_dimensions=["load_balancer_type", "internal"],
        description="Application or Network Load Balancer",
    ),
    "aws_alb": ResourceInfo(
        terraform_type="aws_alb",
        service_name="ALB",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="Application Load Balancer",
        cost_dimensions=["load_balancer_type"],
    ),
    "aws_elb": ResourceInfo(
        terraform_type="aws_elb",
        service_name="ELB Classic",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="Classic Load Balancer",
        cost_dimensions=[],
    ),
    "aws_nat_gateway": ResourceInfo(
        terraform_type="aws_nat_gateway",
        service_name="NAT Gateway",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="NAT Gateway",
        cost_dimensions=["connectivity_type"],
        description="NAT Gateway for private subnet internet access",
    ),
    "aws_vpc": ResourceInfo(
        terraform_type="aws_vpc",
        service_name="VPC",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="VPC",
        billable=False,
        cost_dimensions=[],
    ),
    "aws_vpc_peering_connection": ResourceInfo(
        terraform_type="aws_vpc_peering_connection",
        service_name="VPC Peering",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="VPC Peering Connection",
        cost_dimensions=[],
    ),
    "aws_dx_connection": ResourceInfo(
        terraform_type="aws_dx_connection",
        service_name="Direct Connect",
        category=ResourceCategory.NETWORKING,
        provider=CloudProvider.AWS,
        display_name="Direct Connect Connection",
        cost_dimensions=["bandwidth"],
    ),
    # ── Containers ───────────────────────────────────────────────────────────
    "aws_ecs_service": ResourceInfo(
        terraform_type="aws_ecs_service",
        service_name="ECS",
        category=ResourceCategory.CONTAINER,
        provider=CloudProvider.AWS,
        display_name="ECS Service",
        cost_dimensions=["launch_type", "desired_count"],
    ),
    "aws_ecs_cluster": ResourceInfo(
        terraform_type="aws_ecs_cluster",
        service_name="ECS",
        category=ResourceCategory.CONTAINER,
        provider=CloudProvider.AWS,
        display_name="ECS Cluster",
        billable=False,
        cost_dimensions=[],
    ),
    "aws_eks_cluster": ResourceInfo(
        terraform_type="aws_eks_cluster",
        service_name="EKS",
        category=ResourceCategory.CONTAINER,
        provider=CloudProvider.AWS,
        display_name="EKS Cluster",
        cost_dimensions=["name"],
        description="Amazon EKS Kubernetes cluster",
    ),
    "aws_eks_node_group": ResourceInfo(
        terraform_type="aws_eks_node_group",
        service_name="EKS",
        category=ResourceCategory.CONTAINER,
        provider=CloudProvider.AWS,
        display_name="EKS Node Group",
        cost_dimensions=["instance_types", "scaling_config"],
    ),
    # ── CDN ──────────────────────────────────────────────────────────────────
    "aws_cloudfront_distribution": ResourceInfo(
        terraform_type="aws_cloudfront_distribution",
        service_name="CloudFront",
        category=ResourceCategory.CDN,
        provider=CloudProvider.AWS,
        display_name="CloudFront Distribution",
        cost_dimensions=["price_class"],
    ),
    # ── Queue / Messaging ────────────────────────────────────────────────────
    "aws_sqs_queue": ResourceInfo(
        terraform_type="aws_sqs_queue",
        service_name="SQS",
        category=ResourceCategory.QUEUE,
        provider=CloudProvider.AWS,
        display_name="SQS Queue",
        cost_dimensions=["fifo_queue", "message_retention_seconds"],
    ),
    "aws_sns_topic": ResourceInfo(
        terraform_type="aws_sns_topic",
        service_name="SNS",
        category=ResourceCategory.QUEUE,
        provider=CloudProvider.AWS,
        display_name="SNS Topic",
        cost_dimensions=[],
    ),
    # ── Security ─────────────────────────────────────────────────────────────
    "aws_wafv2_web_acl": ResourceInfo(
        terraform_type="aws_wafv2_web_acl",
        service_name="WAF v2",
        category=ResourceCategory.SECURITY,
        provider=CloudProvider.AWS,
        display_name="WAF Web ACL",
        cost_dimensions=["scope"],
    ),
    "aws_shield_protection": ResourceInfo(
        terraform_type="aws_shield_protection",
        service_name="Shield",
        category=ResourceCategory.SECURITY,
        provider=CloudProvider.AWS,
        display_name="Shield Protection",
        cost_dimensions=[],
    ),
    # ── Monitoring ───────────────────────────────────────────────────────────
    "aws_cloudwatch_metric_alarm": ResourceInfo(
        terraform_type="aws_cloudwatch_metric_alarm",
        service_name="CloudWatch",
        category=ResourceCategory.MONITORING,
        provider=CloudProvider.AWS,
        display_name="CloudWatch Alarm",
        cost_dimensions=[],
    ),
}


class AWSResourceMapper:
    """Maps Terraform resource types to AWS service metadata."""

    def __init__(self) -> None:
        self._registry = AWS_RESOURCE_REGISTRY

    def get_resource_info(self, resource_type: str) -> ResourceInfo | None:
        return self._registry.get(resource_type)

    def is_known_resource(self, resource_type: str) -> bool:
        return resource_type in self._registry

    def get_by_category(self, category: ResourceCategory) -> list[ResourceInfo]:
        return [r for r in self._registry.values() if r.category == category]

    def get_billable_types(self) -> list[str]:
        return [k for k, v in self._registry.items() if v.billable]

    def extract_instance_type(
        self, resource_type: str, config: dict[str, Any]
    ) -> str | None:
        """Extract the instance/node type from resource config."""
        type_fields = {
            "aws_instance": "instance_type",
            "aws_db_instance": "instance_class",
            "aws_rds_cluster_instance": "instance_class",
            "aws_elasticache_cluster": "node_type",
            "aws_elasticache_replication_group": "node_type",
        }
        field = type_fields.get(resource_type)
        if field:
            value = config.get(field)
            if isinstance(value, list):
                return value[0] if value else None
            return str(value) if value else None
        return None

    def get_provider(self, resource_type: str) -> CloudProvider:
        info = self._registry.get(resource_type)
        if info:
            return info.provider
        if resource_type.startswith("aws_"):
            return CloudProvider.AWS
        if resource_type.startswith("azurerm_"):
            return CloudProvider.AZURE
        if resource_type.startswith("google_"):
            return CloudProvider.GCP
        return CloudProvider.UNKNOWN
