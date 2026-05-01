"""Architecture Alternative Generator.

Analyzes Terraform infrastructure patterns and suggests
cost-effective architectural alternatives using AI-driven heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)


@dataclass
class ArchitectureAlternative:
    """A suggested architectural alternative."""

    id: str
    title: str
    current_pattern: str
    proposed_pattern: str
    rationale: str
    estimated_monthly_savings_usd: float
    estimated_monthly_cost_usd: float
    trade_offs: list[str]
    when_to_use: list[str]
    when_not_to_use: list[str]
    terraform_example: str | None = None
    complexity: str = "medium"  # low | medium | high
    tags: list[str] = field(default_factory=list)


class ArchitectureAdvisor:
    """Suggests architectural alternatives for cost optimization."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def suggest_alternatives(
        self, plan: TerraformPlan
    ) -> list[ArchitectureAlternative]:
        """Analyze plan and suggest architectural alternatives."""
        alternatives: list[ArchitectureAlternative] = []
        resource_types = {r.resource_type for r in plan.resources}

        checks = [
            self._check_ec2_to_lambda,
            self._check_rds_to_aurora_serverless,
            self._check_elasticache_sizing,
            self._check_ecs_to_fargate,
            self._check_multi_nat_to_endpoints,
        ]

        for check in checks:
            result = check(plan, resource_types)
            if result:
                alternatives.extend(result if isinstance(result, list) else [result])

        self.logger.info("alternatives_suggested", count=len(alternatives))
        return alternatives

    def _check_ec2_to_lambda(
        self, plan: TerraformPlan, resource_types: set[str]
    ) -> ArchitectureAlternative | None:
        """Check if EC2+ALB pattern could be serverless."""
        ec2s = plan.get_resources_by_type("aws_instance")
        albs = plan.get_resources_by_type("aws_lb") + plan.get_resources_by_type(
            "aws_alb"
        )

        if not (ec2s and albs):
            return None

        # Estimate current cost
        ec2_count = len(ec2s)
        current_est = ec2_count * 96.0 + len(albs) * 16.43  # rough estimates

        # Lambda + APIGW estimate for light workloads
        lambda_est = 5.0  # very low for typical API workloads

        if current_est < 200:  # Only suggest for smaller deployments
            return ArchitectureAlternative(
                id="ALT-001",
                title="EC2 + ALB → Lambda + API Gateway (Serverless API)",
                current_pattern=f"{ec2_count}x EC2 instances + {len(albs)}x Load Balancer(s)",
                proposed_pattern="AWS Lambda functions + Amazon API Gateway",
                rationale=(
                    "Your current pattern uses EC2 instances with a load balancer. "
                    "For APIs with variable or low traffic, Lambda + API Gateway "
                    "eliminates idle costs and scales automatically to zero."
                ),
                estimated_monthly_savings_usd=round(current_est - lambda_est, 2),
                estimated_monthly_cost_usd=lambda_est,
                trade_offs=[
                    "Cold starts may add 100-500ms latency for infrequently-called endpoints",
                    "Lambda has 15-minute max execution time limit",
                    "Payload size limited to 6MB (sync) / 256KB (async)",
                    "Requires code refactoring to Lambda handler pattern",
                ],
                when_to_use=[
                    "API traffic < 10,000 requests/minute average",
                    "Workloads with bursty or unpredictable traffic patterns",
                    "Stateless API endpoints",
                    "Event-driven processing (S3 events, SQS, etc.)",
                ],
                when_not_to_use=[
                    "Long-running computations (>15 minutes)",
                    "High-traffic APIs requiring consistent low latency",
                    "Stateful applications requiring local file system",
                    "GPU-accelerated workloads",
                ],
                terraform_example="""# Lambda + API Gateway pattern
resource "aws_lambda_function" "api" {
  function_name = "my-api"
  runtime       = "python3.12"
  handler       = "main.handler"
  memory_size   = 512
  timeout       = 30

  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  environment {
    variables = {
      DATABASE_URL = aws_db_instance.main.endpoint
    }
  }
}

resource "aws_apigatewayv2_api" "main" {
  name          = "my-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id             = aws_apigatewayv2_api.main.id
  integration_type   = "AWS_PROXY"
  integration_uri    = aws_lambda_function.api.invoke_arn
}

resource "aws_apigatewayv2_route" "default" {
  api_id    = aws_apigatewayv2_api.main.id
  route_key = "ANY /{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}""",
                complexity="medium",
                tags=["serverless", "lambda", "api-gateway", "cost-reduction"],
            )
        return None

    def _check_rds_to_aurora_serverless(
        self, plan: TerraformPlan, resource_types: set[str]
    ) -> ArchitectureAlternative | None:
        """Suggest Aurora Serverless v2 for variable workloads."""
        rds_instances = plan.get_resources_by_type("aws_db_instance")

        for rds in rds_instances:
            instance_class = str(rds.get("instance_class", ""))
            engine = str(rds.get("engine", "")).lower()
            tags = plan.get_tags(rds)
            env = tags.get("Environment", tags.get("environment", "")).lower()

            # Only suggest for compatible engines and non-production
            if engine in (
                "mysql",
                "postgres",
                "postgresql",
                "aurora-mysql",
                "aurora-postgresql",
            ):
                if env not in ("prod", "production"):
                    return ArchitectureAlternative(
                        id="ALT-002",
                        title=f"RDS → Aurora Serverless v2 for {rds.id}",
                        current_pattern=f"Always-on RDS {instance_class} ({engine})",
                        proposed_pattern="Aurora Serverless v2 (scales to zero in dev/staging)",
                        rationale=(
                            "Aurora Serverless v2 scales automatically between 0.5 and N ACUs. "
                            "For dev/staging environments that are idle overnight/weekends "
                            "(~60% of time), this can reduce database costs by 40-70%."
                        ),
                        estimated_monthly_savings_usd=40.0,
                        estimated_monthly_cost_usd=20.0,
                        trade_offs=[
                            "Cold start when scaling from 0: ~30 second connection delay",
                            "Aurora pricing model differs from RDS (ACU-hours)",
                            "Aurora Serverless v2 cannot scale to 0 automatically (min 0.5 ACU)",
                            "Migration requires data export/import from existing RDS",
                        ],
                        when_to_use=[
                            "Development and staging databases with intermittent usage",
                            "Workloads with unpredictable or highly variable query load",
                            "New applications without established traffic patterns",
                        ],
                        when_not_to_use=[
                            "Production databases with SLA requirements",
                            "Workloads requiring consistent sub-millisecond latency",
                            "Applications incompatible with Aurora MySQL/PostgreSQL",
                        ],
                        terraform_example="""resource "aws_rds_cluster" "serverless" {
  cluster_identifier     = "my-aurora-serverless"
  engine                 = "aurora-postgresql"
  engine_mode            = "provisioned"
  engine_version         = "15.4"
  database_name          = "myapp"
  master_username        = "admin"
  manage_master_user_password = true

  serverlessv2_scaling_configuration {
    min_capacity = 0.5  # ACUs
    max_capacity = 8.0  # ACUs
  }
}

resource "aws_rds_cluster_instance" "serverless" {
  cluster_identifier = aws_rds_cluster.serverless.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.serverless.engine
  engine_version     = aws_rds_cluster.serverless.engine_version
}""",
                        complexity="high",
                        tags=["rds", "aurora", "serverless", "dev-staging"],
                    )
        return None

    def _check_elasticache_sizing(
        self, plan: TerraformPlan, resource_types: set[str]
    ) -> ArchitectureAlternative | None:
        """Check ElastiCache for oversizing."""
        clusters = plan.get_resources_by_type("aws_elasticache_replication_group")
        if not clusters:
            return None

        for cluster in clusters:
            node_type = str(cluster.get("node_type", ""))
            if node_type.startswith("cache.r5") or node_type.startswith("cache.r6"):
                return ArchitectureAlternative(
                    id="ALT-003",
                    title=f"Rightsize ElastiCache {cluster.id}",
                    current_pattern=f"Memory-optimized ElastiCache {node_type}",
                    proposed_pattern="Graviton-based cache.r6g equivalent",
                    rationale=(
                        f"ElastiCache {node_type} uses x86 processors. "
                        "Graviton (r6g) offers equivalent performance at ~15% lower cost "
                        "with better price/memory ratio."
                    ),
                    estimated_monthly_savings_usd=20.0,
                    estimated_monthly_cost_usd=130.0,
                    trade_offs=[
                        "Requires cluster replacement (brief downtime with failover)"
                    ],
                    when_to_use=["Any Redis or Memcached workload on r5/m5 instances"],
                    when_not_to_use=[
                        "Windows-based applications (Graviton is Linux only)"
                    ],
                    complexity="low",
                    tags=["elasticache", "graviton", "redis"],
                )
        return None

    def _check_ecs_to_fargate(
        self, plan: TerraformPlan, resource_types: set[str]
    ) -> ArchitectureAlternative | None:
        """Check if ECS EC2 could use Fargate Spot."""
        ecs_services = plan.get_resources_by_type("aws_ecs_service")
        if not ecs_services:
            return None

        for service in ecs_services:
            launch_type = str(service.get("launch_type", "EC2")).upper()
            if launch_type == "EC2":
                return ArchitectureAlternative(
                    id="ALT-004",
                    title=f"ECS EC2 → Fargate Spot for {service.id}",
                    current_pattern="ECS Service on EC2 launch type",
                    proposed_pattern="ECS Service on Fargate Spot (for fault-tolerant workloads)",
                    rationale=(
                        "ECS on EC2 requires managing EC2 instances, ASGs, and cluster capacity. "
                        "Fargate Spot eliminates EC2 overhead and can save 70% vs on-demand Fargate "
                        "for interruption-tolerant workloads."
                    ),
                    estimated_monthly_savings_usd=30.0,
                    estimated_monthly_cost_usd=15.0,
                    trade_offs=[
                        "Fargate Spot can be interrupted (2-minute notice)",
                        "No control over underlying host",
                        "Higher per-vCPU/memory price vs EC2 (but no management overhead)",
                    ],
                    when_to_use=[
                        "Batch processing jobs",
                        "CI/CD runners and test environments",
                        "Stateless microservices that can restart gracefully",
                    ],
                    when_not_to_use=[
                        "Databases or stateful services",
                        "Production services with strict availability SLAs",
                    ],
                    terraform_example="""resource "aws_ecs_service" "example" {
  name            = "my-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = 2

  capacity_provider_strategy {
    capacity_provider = "FARGATE_SPOT"
    weight            = 80   # 80% Spot
    base              = 0
  }

  capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 20   # 20% on-demand fallback
    base              = 1    # At least 1 on-demand task
  }
}""",
                    complexity="medium",
                    tags=["ecs", "fargate", "spot", "containers"],
                )
        return None

    def _check_multi_nat_to_endpoints(
        self, plan: TerraformPlan, resource_types: set[str]
    ) -> ArchitectureAlternative | None:
        """Suggest VPC endpoints to reduce NAT traffic."""
        nat_gateways = plan.get_resources_by_type("aws_nat_gateway")
        vpc_endpoints = plan.get_resources_by_type("aws_vpc_endpoint")

        if len(nat_gateways) >= 2 and len(vpc_endpoints) < 3:
            monthly_nat_cost = len(nat_gateways) * 32.85
            return ArchitectureAlternative(
                id="ALT-005",
                title=f"Reduce NAT Gateway costs with VPC Endpoints ({len(nat_gateways)} NATs)",
                current_pattern=f"{len(nat_gateways)} NAT Gateways routing all private subnet traffic",
                proposed_pattern="NAT Gateways + VPC Endpoints for AWS service traffic",
                rationale=(
                    f"Your {len(nat_gateways)} NAT Gateways cost "
                    f"~${monthly_nat_cost:.0f}/month in fixed costs + $0.045/GB data processing. "
                    "AWS service traffic (S3, DynamoDB, ECR, CloudWatch) can bypass NAT "
                    "via free Gateway endpoints or low-cost Interface endpoints."
                ),
                estimated_monthly_savings_usd=monthly_nat_cost * 0.4,
                estimated_monthly_cost_usd=monthly_nat_cost * 0.6,
                trade_offs=[
                    "Interface endpoints (PrivateLink) cost ~$7.30/month per AZ per endpoint",
                    "Gateway endpoints (S3/DynamoDB) are free but require route table updates",
                    "ECR endpoints require all ECR endpoint types for full functionality",
                ],
                when_to_use=[
                    "High S3 or DynamoDB traffic from private subnets",
                    "ECS/EKS workloads pulling images from ECR",
                    "Applications sending many CloudWatch metrics/logs",
                ],
                when_not_to_use=[
                    "Low-traffic environments where endpoint management overhead > savings",
                    "Environments using third-party services requiring internet egress",
                ],
                terraform_example="""# FREE: S3 Gateway Endpoint
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = aws_route_table.private[*].id
}

# FREE: DynamoDB Gateway Endpoint
resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.aws_region}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = aws_route_table.private[*].id
}""",
                complexity="low",
                tags=["networking", "nat-gateway", "vpc-endpoint", "quick-win"],
            )
        return None
