"""Pytest configuration and shared fixtures for TerraFinOps test suite."""

from __future__ import annotations

from pathlib import Path

import pytest

from terrafinops.core.parser import TerraformParser, TerraformPlan, TerraformResource

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def parser() -> TerraformParser:
    return TerraformParser()


@pytest.fixture
def sample_tf_path() -> Path:
    return FIXTURES_DIR / "sample.tf"


@pytest.fixture
def sample_plan_json_path() -> Path:
    return FIXTURES_DIR / "sample_plan.json"


@pytest.fixture
def simple_plan() -> TerraformPlan:
    """A minimal plan with a single EC2 instance."""
    plan = TerraformPlan()
    plan.resources.append(
        TerraformResource(
            resource_type="aws_instance",
            resource_name="web",
            config={
                "instance_type": "t3.medium",
                "ami": "ami-12345678",
                "monitoring": True,
                "tags": {
                    "Environment": "dev",
                    "Project": "test",
                    "Owner": "team@example.com",
                    "CostCenter": "CC-001",
                },
            },
        )
    )
    return plan


@pytest.fixture
def prod_plan() -> TerraformPlan:
    """A production-like plan with multiple resource types."""
    plan = TerraformPlan()

    # EC2
    plan.resources.append(
        TerraformResource(
            resource_type="aws_instance",
            resource_name="app",
            config={
                "instance_type": "m5.xlarge",
                "ami": "ami-12345678",
                "monitoring": False,
                "tags": {
                    "Environment": "production",
                    "Project": "myapp",
                    "Owner": "ops@example.com",
                },
            },
        )
    )

    # RDS
    plan.resources.append(
        TerraformResource(
            resource_type="aws_db_instance",
            resource_name="primary",
            config={
                "instance_class": "db.m5.large",
                "engine": "postgres",
                "allocated_storage": 100,
                "multi_az": True,
                "storage_encrypted": True,
                "deletion_protection": True,
                "backup_retention_period": 7,
                "publicly_accessible": False,
                "tags": {"Environment": "production", "Project": "myapp"},
            },
        )
    )

    # ALB
    plan.resources.append(
        TerraformResource(
            resource_type="aws_lb",
            resource_name="main",
            config={
                "load_balancer_type": "application",
                "internal": False,
                "tags": {"Environment": "production"},
            },
        )
    )

    # NAT Gateway
    plan.resources.append(
        TerraformResource(
            resource_type="aws_nat_gateway",
            resource_name="main",
            config={"connectivity_type": "public", "tags": {}},
        )
    )

    # S3
    plan.resources.append(
        TerraformResource(
            resource_type="aws_s3_bucket",
            resource_name="assets",
            config={"bucket": "my-assets", "tags": {"Environment": "production"}},
        )
    )

    return plan


@pytest.fixture
def problematic_plan() -> TerraformPlan:
    """A plan with intentional anti-patterns for risk detection testing."""
    plan = TerraformPlan()

    # EC2 without tags
    plan.resources.append(
        TerraformResource(
            resource_type="aws_instance",
            resource_name="web",
            config={"instance_type": "m5.8xlarge", "ami": "ami-12345678"},
        )
    )

    # RDS with issues
    plan.resources.append(
        TerraformResource(
            resource_type="aws_db_instance",
            resource_name="db",
            config={
                "instance_class": "db.m5.large",
                "engine": "mysql",
                "allocated_storage": 50,
                "multi_az": False,
                "storage_encrypted": False,
                "deletion_protection": False,
                "backup_retention_period": 0,
                "publicly_accessible": True,
                "tags": {"Environment": "production"},
            },
        )
    )

    # Lambda with high memory + long timeout
    plan.resources.append(
        TerraformResource(
            resource_type="aws_lambda_function",
            resource_name="processor",
            config={
                "function_name": "data-processor",
                "memory_size": 2048,
                "timeout": 900,
                "runtime": "python3.12",
                "handler": "main.handler",
                "filename": "function.zip",
            },
        )
    )

    # ASG with dangerous settings
    plan.resources.append(
        TerraformResource(
            resource_type="aws_autoscaling_group",
            resource_name="workers",
            config={
                "min_size": 1,
                "max_size": 100,
                "desired_capacity": 2,
                "tags": [],
            },
        )
    )

    return plan
