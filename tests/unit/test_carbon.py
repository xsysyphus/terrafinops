"""Tests for carbon footprint estimator."""

from __future__ import annotations

from terrafinops.analysis.carbon import (
    REGION_CARBON_INTENSITY,
    CarbonFootprintEstimator,
    CarbonReport,
)
from terrafinops.core.parser import TerraformPlan, TerraformResource


def _make_plan(*resources: TerraformResource) -> TerraformPlan:
    plan = TerraformPlan()
    for r in resources:
        plan.resources.append(r)
    return plan


def _make_resource(
    resource_type: str,
    resource_name: str,
    config: dict | None = None,
) -> TerraformResource:
    return TerraformResource(
        resource_type=resource_type,
        resource_name=resource_name,
        config=config or {},
        file_path="test.tf",
    )


class TestRegionCarbonIntensity:
    def test_contains_major_regions(self):
        for region in ("us-east-1", "us-west-2", "eu-west-1", "eu-north-1"):
            assert region in REGION_CARBON_INTENSITY

    def test_eu_north_1_is_low_carbon(self):
        # Stockholm — nearly zero carbon
        assert REGION_CARBON_INTENSITY["eu-north-1"] < 20

    def test_us_east_1_moderate(self):
        assert 300 < REGION_CARBON_INTENSITY["us-east-1"] < 500

    def test_sa_east_1_hydro_low(self):
        # São Paulo — hydro
        assert REGION_CARBON_INTENSITY["sa-east-1"] < 150


class TestCarbonFootprintEstimator:
    def setup_method(self):
        self.estimator = CarbonFootprintEstimator()

    def test_empty_plan_returns_zero_carbon(self):
        plan = _make_plan()
        report = self.estimator.estimate(plan)
        assert report.total_kg_co2_per_month == 0.0
        assert report.total_kg_co2_per_year == 0.0

    def test_ec2_instance_generates_estimate(self):
        r = _make_resource("aws_instance", "web", {"instance_type": "m5.xlarge"})
        plan = _make_plan(r)
        report = self.estimator.estimate(plan, region="us-east-1")
        assert len(report.resource_estimates) == 1
        assert report.resource_estimates[0].estimated_watts > 0
        assert report.resource_estimates[0].kg_co2_per_month > 0

    def test_rds_instance_generates_estimate(self):
        r = _make_resource("aws_db_instance", "db", {"instance_class": "db.m5.large"})
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        assert len(report.resource_estimates) >= 1
        assert report.total_kg_co2_per_month > 0

    def test_rds_multi_az_double_watts(self):
        r_single = _make_resource(
            "aws_db_instance",
            "db1",
            {"instance_class": "db.m5.large", "multi_az": False},
        )
        r_multi = _make_resource(
            "aws_db_instance",
            "db2",
            {"instance_class": "db.m5.large", "multi_az": True},
        )

        plan_single = _make_plan(r_single)
        plan_multi = _make_plan(r_multi)

        report_single = self.estimator.estimate(plan_single)
        report_multi = self.estimator.estimate(plan_multi)

        single_watts = report_single.resource_estimates[0].estimated_watts
        multi_watts = report_multi.resource_estimates[0].estimated_watts
        assert abs(multi_watts - single_watts * 2) < 0.01

    def test_lambda_generates_minimal_estimate(self):
        r = _make_resource(
            "aws_lambda_function", "fn", {"memory_size": 512, "timeout": 60}
        )
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        # Lambda should generate a very small footprint
        assert len(report.resource_estimates) == 1
        assert report.resource_estimates[0].kg_co2_per_month >= 0

    def test_asg_generates_estimate(self):
        r = _make_resource(
            "aws_autoscaling_group", "asg", {"min_size": 2, "max_size": 10}
        )
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        assert len(report.resource_estimates) == 1

    def test_s3_bucket_not_included(self):
        r = _make_resource("aws_s3_bucket", "bucket", {})
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        assert len(report.resource_estimates) == 0

    def test_region_affects_carbon_intensity(self):
        r = _make_resource("aws_instance", "web", {"instance_type": "m5.large"})
        plan = _make_plan(r)

        report_clean = self.estimator.estimate(plan, region="eu-north-1")  # very clean
        report_dirty = self.estimator.estimate(plan, region="af-south-1")  # coal-heavy

        assert report_clean.total_kg_co2_per_month < report_dirty.total_kg_co2_per_month

    def test_annual_is_12x_monthly(self):
        r = _make_resource("aws_instance", "web", {"instance_type": "m5.large"})
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        assert (
            abs(report.total_kg_co2_per_year - report.total_kg_co2_per_month * 12)
            < 0.01
        )

    def test_equivalent_car_km_is_positive(self):
        r = _make_resource("aws_instance", "web", {"instance_type": "m5.large"})
        plan = _make_plan(r)
        report = self.estimator.estimate(plan)
        assert report.equivalent_car_km_per_year >= 0

    def test_top_emitters_returns_at_most_5(self):
        resources = [
            _make_resource("aws_instance", f"web_{i}", {"instance_type": "m5.xlarge"})
            for i in range(10)
        ]
        plan = _make_plan(*resources)
        report = self.estimator.estimate(plan)
        assert len(report.top_emitters) <= 5

    def test_compare_regions_returns_dict(self):
        r = _make_resource("aws_instance", "web", {"instance_type": "m5.large"})
        plan = _make_plan(r)
        result = self.estimator.compare_regions(
            plan, regions=["us-east-1", "eu-north-1"]
        )
        assert "us-east-1" in result
        assert "eu-north-1" in result
        assert isinstance(result["us-east-1"], CarbonReport)

    def test_flights_property(self):
        report = CarbonReport(
            resource_estimates=[],
            total_kg_co2_per_month=25.0,
            total_kg_co2_per_year=300.0,
            equivalent_car_km_per_year=1428,
            region="us-east-1",
            carbon_intensity_g_kwh=386,
        )
        # 300 kg CO2 / 250 kg per flight = 1.2
        assert abs(report.equivalent_flights_nyc_la - 1.2) < 0.01


class TestInstanceWatts:
    def setup_method(self):
        self.estimator = CarbonFootprintEstimator()

    def test_known_instance_type(self):
        watts, vcpus = self.estimator._instance_watts("m5.xlarge")
        assert watts > 0
        assert vcpus == 4

    def test_unknown_instance_type_uses_default(self):
        watts, vcpus = self.estimator._instance_watts("custom.large")
        assert watts > 0

    def test_empty_instance_type(self):
        watts, vcpus = self.estimator._instance_watts("")
        assert watts > 0

    def test_graviton_cheaper_than_x86_same_size(self):
        watts_x86, _ = self.estimator._instance_watts("m5.large")
        watts_graviton, _ = self.estimator._instance_watts("m6g.large")
        assert watts_graviton < watts_x86
