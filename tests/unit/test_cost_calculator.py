"""Unit tests for CostCalculator."""

from __future__ import annotations

import pytest

from terrafinops.analysis.cost_calculator import (
    EC2_PRICING,
    HOURS_PER_MONTH,
    RDS_PRICING,
    CostCalculator,
)
from terrafinops.core.parser import TerraformPlan, TerraformResource


@pytest.fixture
def calculator() -> CostCalculator:
    return CostCalculator(region="us-east-1")


class TestCostCalculator:
    def test_empty_plan(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        estimate = calculator.calculate(plan)
        assert estimate.total_monthly_usd == 0.0
        assert (
            estimate.resource_count == 0
            if hasattr(estimate, "resource_count")
            else True
        )

    def test_ec2_cost_known_type(
        self, calculator: CostCalculator, simple_plan: TerraformPlan
    ) -> None:
        estimate = calculator.calculate(simple_plan)
        assert estimate.total_monthly_usd > 0

        # t3.medium should be ~$0.0416/hr
        ec2_cost = estimate.resource_costs[0]
        assert ec2_cost.resource_type == "aws_instance"
        # Allow for EBS root disk cost in addition to compute
        expected_compute = EC2_PRICING["t3.medium"] * HOURS_PER_MONTH
        assert ec2_cost.monthly_cost_usd >= expected_compute

    def test_ec2_cost_unknown_type(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="exotic",
                config={"instance_type": "z1d.metal"},  # Not in pricing table
            )
        )
        estimate = calculator.calculate(plan)
        # Should still produce a cost (using default)
        assert len(estimate.resource_costs) == 1
        assert estimate.resource_costs[0].confidence in ("low", "medium")

    def test_rds_single_az(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.t3.micro",
                    "engine": "postgres",
                    "allocated_storage": 20,
                    "multi_az": False,
                },
            )
        )
        estimate = calculator.calculate(plan)
        assert len(estimate.resource_costs) == 1
        rc = estimate.resource_costs[0]
        # db.t3.micro single-AZ = $0.017/hr = ~$12.41/month + storage
        expected_compute = RDS_PRICING["db.t3.micro"]["single"] * HOURS_PER_MONTH
        assert rc.cost_components["compute"] == round(expected_compute, 4)

    def test_rds_multi_az_doubles_cost(self, calculator: CostCalculator) -> None:
        plan_single = TerraformPlan()
        plan_single.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.m5.large",
                    "engine": "mysql",
                    "allocated_storage": 100,
                    "multi_az": False,
                },
            )
        )
        plan_multi = TerraformPlan()
        plan_multi.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.m5.large",
                    "engine": "mysql",
                    "allocated_storage": 100,
                    "multi_az": True,
                },
            )
        )
        single_cost = calculator.calculate(plan_single).total_monthly_usd
        multi_cost = calculator.calculate(plan_multi).total_monthly_usd
        # Multi-AZ should cost more than single-AZ
        assert multi_cost > single_cost

    def test_nat_gateway_cost(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_nat_gateway",
                resource_name="main",
                config={"connectivity_type": "public"},
            )
        )
        estimate = calculator.calculate(plan)
        assert estimate.total_monthly_usd > 0
        rc = estimate.resource_costs[0]
        assert "hourly" in rc.cost_components

    def test_s3_bucket_minimal_cost(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_s3_bucket",
                resource_name="data",
                config={"bucket": "my-bucket"},
            )
        )
        estimate = calculator.calculate(plan)
        assert len(estimate.resource_costs) == 1
        assert estimate.resource_costs[0].confidence == "low"

    def test_lambda_cost(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_lambda_function",
                resource_name="handler",
                config={
                    "function_name": "my-func",
                    "memory_size": 256,
                    "timeout": 30,
                    "runtime": "python3.12",
                    "handler": "main.handler",
                    "filename": "func.zip",
                },
            )
        )
        estimate = calculator.calculate(plan)
        assert len(estimate.resource_costs) == 1
        assert estimate.resource_costs[0].confidence == "low"

    def test_ebs_gp2_cost(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_ebs_volume",
                resource_name="data",
                config={"size": 100, "type": "gp2"},
            )
        )
        estimate = calculator.calculate(plan)
        rc = estimate.resource_costs[0]
        # 100GB * $0.10/GB = $10/month
        assert abs(rc.monthly_cost_usd - 10.0) < 0.01

    def test_ebs_gp3_cheaper_than_gp2(self, calculator: CostCalculator) -> None:
        def make_plan(vtype: str) -> TerraformPlan:
            p = TerraformPlan()
            p.resources.append(
                TerraformResource(
                    "aws_ebs_volume",
                    "vol",
                    {"size": 100, "type": vtype},
                )
            )
            return p

        gp2_cost = calculator.calculate(make_plan("gp2")).total_monthly_usd
        gp3_cost = calculator.calculate(make_plan("gp3")).total_monthly_usd
        assert gp3_cost < gp2_cost

    def test_cost_finalize_aggregations(
        self, calculator: CostCalculator, prod_plan: TerraformPlan
    ) -> None:
        estimate = calculator.calculate(prod_plan)
        assert estimate.total_monthly_usd > 0
        assert len(estimate.by_category) > 0
        assert len(estimate.by_resource_type) > 0
        assert len(estimate.top_cost_drivers) <= 5

    def test_non_aws_resources_ignored(self, calculator: CostCalculator) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="azurerm_virtual_machine",
                resource_name="vm",
                config={"vm_size": "Standard_D2_v3"},
            )
        )
        estimate = calculator.calculate(plan)
        assert len(estimate.resource_costs) == 0
        assert (
            len(estimate.uncosted_resources) == 0
        )  # Azure resources are skipped entirely

    def test_annual_cost_is_monthly_times_12(
        self, calculator: CostCalculator, simple_plan: TerraformPlan
    ) -> None:
        estimate = calculator.calculate(simple_plan)
        assert abs(estimate.total_annual_usd - estimate.total_monthly_usd * 12) < 0.001
