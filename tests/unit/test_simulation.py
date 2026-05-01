"""Tests for what-if cost simulation."""

from __future__ import annotations

import pytest

from terrafinops.analysis.simulation import (
    CostSimulator,
    SimulationReport,
    SimulationResult,
    SimulationScenario,
)
from terrafinops.core.parser import TerraformPlan, TerraformResource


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


def _make_plan(*resources: TerraformResource) -> TerraformPlan:
    plan = TerraformPlan()
    for r in resources:
        plan.resources.append(r)
    return plan


@pytest.fixture
def basic_plan() -> TerraformPlan:
    return _make_plan(
        _make_resource(
            "aws_instance",
            "web",
            {
                "instance_type": "m5.2xlarge",
                "ami": "ami-123",
                "tags": {"Environment": "dev"},
            },
        ),
        _make_resource(
            "aws_db_instance",
            "db",
            {
                "instance_class": "db.t3.medium",
                "engine": "postgres",
                "username": "admin",
            },
        ),
    )


@pytest.fixture
def graviton_eligible_plan() -> TerraformPlan:
    """Plan with x86 instance eligible for Graviton migration."""
    return _make_plan(
        _make_resource(
            "aws_instance",
            "web",
            {
                "instance_type": "m5.xlarge",
                "ami": "ami-123",
                "tags": {"Environment": "prod"},
            },
        ),
    )


@pytest.fixture
def gp2_volume_plan() -> TerraformPlan:
    return _make_plan(
        _make_resource(
            "aws_ebs_volume",
            "data",
            {
                "size": 100,
                "type": "gp2",
            },
        ),
    )


class TestSimulationResult:
    def test_is_saving_positive_delta(self):
        r = SimulationResult(
            scenario=SimulationScenario.MIGRATE_GRAVITON,
            scenario_name="Test",
            baseline_monthly_usd=100.0,
            projected_monthly_usd=80.0,
            delta_usd=-20.0,
            delta_pct=-20.0,
            affected_resources=[],
            assumptions=[],
            implementation_effort="low",
        )
        assert r.is_saving

    def test_is_not_saving_positive_delta(self):
        r = SimulationResult(
            scenario=SimulationScenario.TRAFFIC_GROWTH_2X,
            scenario_name="Test",
            baseline_monthly_usd=100.0,
            projected_monthly_usd=200.0,
            delta_usd=100.0,
            delta_pct=100.0,
            affected_resources=[],
            assumptions=[],
            implementation_effort="low",
        )
        assert not r.is_saving

    def test_annual_savings_computed(self):
        r = SimulationResult(
            scenario=SimulationScenario.ENABLE_SAVINGS_PLANS,
            scenario_name="Test",
            baseline_monthly_usd=100.0,
            projected_monthly_usd=65.0,
            delta_usd=-35.0,
            delta_pct=-35.0,
            affected_resources=[],
            assumptions=[],
            implementation_effort="low",
        )
        assert abs(r.annual_savings_usd - 35.0 * 12) < 0.01


class TestCostSimulator:
    def setup_method(self):
        self.simulator = CostSimulator()

    def test_simulate_all_returns_report(self, basic_plan: TerraformPlan):
        report = self.simulator.simulate_all(basic_plan)
        assert isinstance(report, SimulationReport)
        assert len(report.results) == len(SimulationScenario)

    def test_all_scenarios_present(self, basic_plan: TerraformPlan):
        report = self.simulator.simulate_all(basic_plan)
        scenario_values = {r.scenario for r in report.results}
        for s in SimulationScenario:
            assert s in scenario_values

    def test_traffic_growth_2x_increases_cost(self, basic_plan: TerraformPlan):
        result = self.simulator.simulate(
            basic_plan, SimulationScenario.TRAFFIC_GROWTH_2X
        )
        assert result.delta_usd > 0  # traffic growth = higher cost
        assert not result.is_saving

    def test_traffic_growth_3x_more_than_2x(self, basic_plan: TerraformPlan):
        result_2x = self.simulator.simulate(
            basic_plan, SimulationScenario.TRAFFIC_GROWTH_2X
        )
        result_3x = self.simulator.simulate(
            basic_plan, SimulationScenario.TRAFFIC_GROWTH_3X
        )
        assert result_3x.projected_monthly_usd > result_2x.projected_monthly_usd

    def test_graviton_saves_money_when_eligible(
        self, graviton_eligible_plan: TerraformPlan
    ):
        result = self.simulator.simulate(
            graviton_eligible_plan, SimulationScenario.MIGRATE_GRAVITON
        )
        assert result.is_saving

    def test_graviton_no_affected_resources_for_arm64(self):
        # t4g is already Graviton — not eligible for migration
        plan = _make_plan(
            _make_resource(
                "aws_instance", "web", {"instance_type": "t4g.medium", "ami": "ami-123"}
            )
        )
        result = self.simulator.simulate(plan, SimulationScenario.MIGRATE_GRAVITON)
        assert result.affected_resources == []

    def test_savings_plans_always_reduces_cost(self, basic_plan: TerraformPlan):
        result = self.simulator.simulate(
            basic_plan, SimulationScenario.ENABLE_SAVINGS_PLANS
        )
        assert result.is_saving

    def test_gp3_migration_saves_with_gp2_volumes(self, gp2_volume_plan: TerraformPlan):
        result = self.simulator.simulate(
            gp2_volume_plan, SimulationScenario.MIGRATE_GP2_TO_GP3
        )
        assert len(result.affected_resources) >= 1

    def test_gp3_no_savings_without_gp2(self):
        plan = _make_plan(
            _make_resource("aws_ebs_volume", "data", {"size": 100, "type": "gp3"})
        )
        result = self.simulator.simulate(plan, SimulationScenario.MIGRATE_GP2_TO_GP3)
        assert result.affected_resources == []

    def test_spot_non_prod_excludes_production(self):
        plan = _make_plan(
            _make_resource(
                "aws_instance",
                "prod",
                {
                    "instance_type": "m5.large",
                    "tags": {"Environment": "prod"},
                },
            ),
        )
        result = self.simulator.simulate(plan, SimulationScenario.SPOT_NON_PROD)
        assert result.affected_resources == []

    def test_spot_non_prod_includes_dev(self):
        plan = _make_plan(
            _make_resource(
                "aws_instance",
                "dev",
                {
                    "instance_type": "m5.large",
                    "tags": {"Environment": "dev"},
                },
            ),
        )
        result = self.simulator.simulate(plan, SimulationScenario.SPOT_NON_PROD)
        assert len(result.affected_resources) >= 1

    def test_rightsize_affects_large_instances(self):
        plan = _make_plan(
            _make_resource(
                "aws_instance", "big", {"instance_type": "m5.8xlarge", "ami": "ami-123"}
            ),
        )
        result = self.simulator.simulate(plan, SimulationScenario.RIGHTSIZE_ALL)
        assert len(result.affected_resources) >= 1
        assert result.is_saving

    def test_rightsize_no_effect_on_small_instances(self):
        plan = _make_plan(
            _make_resource(
                "aws_instance", "small", {"instance_type": "t3.micro", "ami": "ami-123"}
            ),
        )
        result = self.simulator.simulate(plan, SimulationScenario.RIGHTSIZE_ALL)
        assert result.affected_resources == []

    def test_assumptions_are_non_empty(self, basic_plan: TerraformPlan):
        for scenario in SimulationScenario:
            result = self.simulator.simulate(basic_plan, scenario)
            assert len(result.assumptions) > 0

    def test_baseline_monthly_matches_report(self, basic_plan: TerraformPlan):
        report = self.simulator.simulate_all(basic_plan)
        for result in report.results:
            assert abs(result.baseline_monthly_usd - report.baseline_monthly_usd) < 0.01

    def test_effort_valid_values(self, basic_plan: TerraformPlan):
        report = self.simulator.simulate_all(basic_plan)
        valid_efforts = {"low", "medium", "high"}
        for result in report.results:
            assert result.implementation_effort in valid_efforts


class TestSimulationReport:
    def test_best_saving_returns_max_saving(self):
        r1 = SimulationResult(
            SimulationScenario.MIGRATE_GRAVITON, "G", 100, 80, -20, -20, [], [], "low"
        )
        r2 = SimulationResult(
            SimulationScenario.ENABLE_SAVINGS_PLANS,
            "SP",
            100,
            65,
            -35,
            -35,
            [],
            [],
            "low",
        )
        r3 = SimulationResult(
            SimulationScenario.TRAFFIC_GROWTH_2X, "2x", 100, 160, 60, 60, [], [], "low"
        )
        report = SimulationReport(results=[r1, r2, r3], baseline_monthly_usd=100.0)
        assert report.best_saving.scenario == SimulationScenario.ENABLE_SAVINGS_PLANS

    def test_total_potential_savings_sums_savings_only(self):
        r_saving = SimulationResult(
            SimulationScenario.MIGRATE_GRAVITON, "G", 100, 80, -20, -20, [], [], "low"
        )
        r_growth = SimulationResult(
            SimulationScenario.TRAFFIC_GROWTH_2X, "2x", 100, 160, 60, 60, [], [], "low"
        )
        report = SimulationReport(
            results=[r_saving, r_growth], baseline_monthly_usd=100.0
        )
        assert report.total_potential_savings_usd == 20.0
