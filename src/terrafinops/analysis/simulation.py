"""What-If Cost Simulation Engine.

Simulates cost impact of infrastructure changes without modifying Terraform:
- Traffic growth projections
- Graviton migration
- Rightsizing all oversized instances
- Savings Plans / Reserved Instances
- EBS gp2 → gp3 migration
- Spot instances for non-critical workloads
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import structlog

from terrafinops.analysis.cost_calculator import CostCalculator, CostEstimate
from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)


class SimulationScenario(StrEnum):
    TRAFFIC_GROWTH_2X = "traffic_growth_2x"
    TRAFFIC_GROWTH_3X = "traffic_growth_3x"
    MIGRATE_GRAVITON = "migrate_graviton"
    RIGHTSIZE_ALL = "rightsize_all"
    ENABLE_SAVINGS_PLANS = "enable_savings_plans"
    MIGRATE_GP2_TO_GP3 = "migrate_gp2_to_gp3"
    SPOT_NON_PROD = "spot_non_prod"


# Graviton upgrade mapping: x86 family → graviton family
GRAVITON_MAP = {
    "m5": "m6g",
    "m5a": "m6g",
    "m6i": "m6g",
    "c5": "c6g",
    "c5a": "c6g",
    "c6i": "c6g",
    "r5": "r6g",
    "r5a": "r6g",
    "r6i": "r6g",
    "t3": "t4g",
    "t3a": "t4g",
}

# Graviton price discount vs equivalent x86 (approximate)
GRAVITON_DISCOUNT = 0.20  # 20% cheaper on average

# Rightsizing: one tier down for large+ instances
DOWNSIZE_MAP = {
    "2xlarge": "xlarge",
    "4xlarge": "2xlarge",
    "8xlarge": "4xlarge",
    "12xlarge": "8xlarge",
    "16xlarge": "12xlarge",
    "24xlarge": "16xlarge",
    "32xlarge": "24xlarge",
}
DOWNSIZE_COST_RATIO = 0.55  # roughly half the cost per step down

# gp2 → gp3 savings (gp3 is ~20% cheaper for same IOPS)
GP3_DISCOUNT = 0.20

# Savings Plans discount vs on-demand
SAVINGS_PLAN_DISCOUNT = 0.35  # ~35% for 1-year no-upfront

# Spot discount for non-prod
SPOT_DISCOUNT = 0.70  # ~70% cheaper than on-demand


@dataclass
class SimulationResult:
    """Result of a single what-if simulation scenario."""

    scenario: SimulationScenario
    scenario_name: str
    baseline_monthly_usd: float
    projected_monthly_usd: float
    delta_usd: float
    delta_pct: float
    affected_resources: list[str]
    assumptions: list[str]
    implementation_effort: str  # "low" | "medium" | "high"

    @property
    def is_saving(self) -> bool:
        return self.delta_usd < 0

    @property
    def annual_savings_usd(self) -> float:
        return abs(self.delta_usd) * 12 if self.is_saving else 0.0


@dataclass
class SimulationReport:
    """Aggregated simulation results for all scenarios."""

    results: list[SimulationResult]
    baseline_monthly_usd: float

    @property
    def best_saving(self) -> SimulationResult | None:
        savings = [r for r in self.results if r.is_saving]
        return max(savings, key=lambda r: abs(r.delta_usd)) if savings else None

    @property
    def total_potential_savings_usd(self) -> float:
        """Sum of all savings (non-overlapping scenarios — best case)."""
        return sum(abs(r.delta_usd) for r in self.results if r.is_saving)


class CostSimulator:
    """Simulates cost impact of infrastructure optimization scenarios."""

    def __init__(self, calculator: CostCalculator | None = None) -> None:
        self._calc = calculator or CostCalculator()
        self.logger = structlog.get_logger(__name__)

    def simulate_all(self, plan: TerraformPlan) -> SimulationReport:
        """Run all simulation scenarios and return combined report."""
        baseline = self._calc.calculate(plan)
        results = []

        scenario_methods = [
            (SimulationScenario.TRAFFIC_GROWTH_2X, self._simulate_traffic_growth_2x),
            (SimulationScenario.TRAFFIC_GROWTH_3X, self._simulate_traffic_growth_3x),
            (SimulationScenario.MIGRATE_GRAVITON, self._simulate_graviton),
            (SimulationScenario.RIGHTSIZE_ALL, self._simulate_rightsize),
            (SimulationScenario.ENABLE_SAVINGS_PLANS, self._simulate_savings_plans),
            (SimulationScenario.MIGRATE_GP2_TO_GP3, self._simulate_gp3),
            (SimulationScenario.SPOT_NON_PROD, self._simulate_spot_non_prod),
        ]

        for scenario, method in scenario_methods:
            try:
                result = method(plan, baseline)
                results.append(result)
            except Exception as e:
                self.logger.warning("simulation_error", scenario=scenario, error=str(e))

        self.logger.info(
            "simulation_complete",
            scenarios=len(results),
            baseline_usd=baseline.total_monthly_usd,
        )

        return SimulationReport(
            results=results,
            baseline_monthly_usd=baseline.total_monthly_usd,
        )

    def simulate(
        self, plan: TerraformPlan, scenario: SimulationScenario
    ) -> SimulationResult:
        """Run a single simulation scenario."""
        baseline = self._calc.calculate(plan)

        dispatch = {
            SimulationScenario.TRAFFIC_GROWTH_2X: self._simulate_traffic_growth_2x,
            SimulationScenario.TRAFFIC_GROWTH_3X: self._simulate_traffic_growth_3x,
            SimulationScenario.MIGRATE_GRAVITON: self._simulate_graviton,
            SimulationScenario.RIGHTSIZE_ALL: self._simulate_rightsize,
            SimulationScenario.ENABLE_SAVINGS_PLANS: self._simulate_savings_plans,
            SimulationScenario.MIGRATE_GP2_TO_GP3: self._simulate_gp3,
            SimulationScenario.SPOT_NON_PROD: self._simulate_spot_non_prod,
        }
        return dispatch[scenario](plan, baseline)

    # ------------------------------------------------------------------ #
    # Private simulation methods                                          #
    # ------------------------------------------------------------------ #

    def _simulate_traffic_growth_2x(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        return self._simulate_traffic_growth(plan, baseline, factor=2.0)

    def _simulate_traffic_growth_3x(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        return self._simulate_traffic_growth(plan, baseline, factor=3.0)

    def _simulate_traffic_growth(
        self, plan: TerraformPlan, baseline: CostEstimate, factor: float
    ) -> SimulationResult:
        """Estimate cost if traffic doubles/triples (EC2, Lambda, ALB scale)."""
        scenario = (
            SimulationScenario.TRAFFIC_GROWTH_2X
            if factor == 2.0
            else SimulationScenario.TRAFFIC_GROWTH_3X
        )
        baseline_usd = baseline.total_monthly_usd

        # Compute resources scale linearly, DB and storage less so
        compute_pct = 0.60  # rough: 60% of infra is compute
        db_pct = 0.30  # DB scales partially (read replicas, connection pools)
        fixed_pct = 0.10  # Storage, DNS, monitoring — mostly fixed

        projected = baseline_usd * (
            compute_pct * factor + db_pct * (1 + (factor - 1) * 0.4) + fixed_pct
        )

        affected = [
            r.id
            for r in plan.get_resources_by_type("aws_instance")
            + plan.get_resources_by_type("aws_lambda_function")
            + plan.get_resources_by_type("aws_autoscaling_group")
        ]

        return self._make_result(
            scenario=scenario,
            scenario_name=f"Traffic Growth {int(factor)}x",
            baseline=baseline_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                f"Traffic grows {int(factor)}x from current baseline",
                "EC2/Lambda/ASG scale proportionally with traffic",
                "RDS scales to ~40% of traffic factor (read replicas, connection pooling)",
                "Storage and monitoring costs remain relatively fixed",
                "⚠️ ESTIMATION — actual scale depends on Auto Scaling policies",
            ],
            effort="low",
        )

    def _simulate_graviton(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        """Estimate savings from migrating x86 EC2/RDS to Graviton."""
        affected = []
        total_ec2_cost = 0.0

        by_resource = {rc.resource_id: rc for rc in baseline.resource_costs}
        for r in plan.get_resources_by_type("aws_instance"):
            it = str(r.get("instance_type", ""))
            family = it.split(".")[0].lower() if "." in it else ""
            if family in GRAVITON_MAP:
                affected.append(r.id)
                cost = by_resource.get(r.id)
                if cost:
                    total_ec2_cost += cost.monthly_cost_usd

        if not affected:
            # Still show the scenario with zero savings
            return self._make_result(
                scenario=SimulationScenario.MIGRATE_GRAVITON,
                scenario_name="Migrate to Graviton (ARM64)",
                baseline=baseline.total_monthly_usd,
                projected=baseline.total_monthly_usd,
                affected=[],
                assumptions=["No eligible x86 EC2 instances found in plan"],
                effort="low",
            )

        savings = total_ec2_cost * GRAVITON_DISCOUNT
        projected = baseline.total_monthly_usd - savings

        return self._make_result(
            scenario=SimulationScenario.MIGRATE_GRAVITON,
            scenario_name="Migrate to Graviton (ARM64)",
            baseline=baseline.total_monthly_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                f"Migrating {len(affected)} EC2 instances to Graviton equivalents",
                f"Average ~{int(GRAVITON_DISCOUNT * 100)}% cost reduction for Graviton vs x86",
                "Workloads must be ARM64 compatible (most Linux apps, Docker images)",
                "Same or better performance at lower cost (AWS data)",
            ],
            effort="medium",
        )

    def _simulate_rightsize(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        """Estimate savings from downsizing large instances one tier."""
        affected = []
        savings = 0.0

        large_sizes = set(DOWNSIZE_MAP.keys())

        by_resource = {rc.resource_id: rc for rc in baseline.resource_costs}
        for r in plan.get_resources_by_type("aws_instance"):
            it = str(r.get("instance_type", ""))
            size = it.split(".")[-1].lower() if "." in it else ""
            if size in large_sizes:
                affected.append(r.id)
                cost = by_resource.get(r.id)
                if cost:
                    savings += cost.monthly_cost_usd * (1 - DOWNSIZE_COST_RATIO)

        projected = baseline.total_monthly_usd - savings

        return self._make_result(
            scenario=SimulationScenario.RIGHTSIZE_ALL,
            scenario_name="Rightsize Oversized Instances",
            baseline=baseline.total_monthly_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                f"Downsizing {len(affected)} large EC2 instances one tier (e.g., 4xlarge → 2xlarge)",
                "Assumes workloads are not CPU/memory constrained",
                "Validate with CloudWatch CPU/memory metrics before applying",
                "⚠️ ESTIMATION — requires actual utilization data for accuracy",
            ],
            effort="medium",
        )

    def _simulate_savings_plans(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        """Estimate savings from 1-year Compute Savings Plans."""
        # Savings Plans apply to EC2, Lambda, Fargate
        compute_resources = plan.get_resources_by_type(
            "aws_instance"
        ) + plan.get_resources_by_type("aws_lambda_function")
        affected = [r.id for r in compute_resources]

        # Estimate compute portion of total cost (~60% typical)
        compute_cost = baseline.total_monthly_usd * 0.60
        savings = compute_cost * SAVINGS_PLAN_DISCOUNT
        projected = baseline.total_monthly_usd - savings

        return self._make_result(
            scenario=SimulationScenario.ENABLE_SAVINGS_PLANS,
            scenario_name="Enable 1-Year Compute Savings Plans",
            baseline=baseline.total_monthly_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                "1-year Compute Savings Plan, no-upfront payment option",
                f"~{int(SAVINGS_PLAN_DISCOUNT * 100)}% discount on eligible compute (EC2, Lambda, Fargate)",
                "Assumes 60% of total cost is compute-eligible",
                "Commitment required: minimum 1 year",
                "Use AWS Cost Explorer → Savings Plans recommendations for exact sizing",
            ],
            effort="low",
        )

    def _simulate_gp3(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        """Estimate savings from migrating EBS gp2 → gp3."""
        affected = []

        for r in plan.get_resources_by_type("aws_ebs_volume"):
            vol_type = str(r.get("type", "gp2")).lower()
            if vol_type == "gp2":
                affected.append(r.id)

        # Also check EC2 root volumes (often gp2 by default)
        for r in plan.get_resources_by_type("aws_instance"):
            root_block = r.get("root_block_device", {})
            if isinstance(root_block, dict):
                if root_block.get("volume_type", "gp2") == "gp2":
                    affected.append(r.id)
            elif isinstance(root_block, list) and root_block:
                if root_block[0].get("volume_type", "gp2") == "gp2":
                    affected.append(r.id)

        if not affected:
            return self._make_result(
                scenario=SimulationScenario.MIGRATE_GP2_TO_GP3,
                scenario_name="Migrate EBS gp2 → gp3",
                baseline=baseline.total_monthly_usd,
                projected=baseline.total_monthly_usd,
                affected=[],
                assumptions=["No gp2 volumes found — already using gp3 or other types"],
                effort="low",
            )

        # EBS cost is typically 5-10% of compute bill
        ebs_estimated = baseline.total_monthly_usd * 0.08
        savings = ebs_estimated * GP3_DISCOUNT
        projected = baseline.total_monthly_usd - savings

        return self._make_result(
            scenario=SimulationScenario.MIGRATE_GP2_TO_GP3,
            scenario_name="Migrate EBS gp2 → gp3",
            baseline=baseline.total_monthly_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                f"{len(affected)} gp2 volumes identified for migration",
                "gp3 costs $0.08/GB vs gp2 $0.10/GB (~20% cheaper)",
                "gp3 includes 3,000 IOPS free (gp2 charges for provisioned IOPS separately)",
                "Zero downtime migration — can convert live volumes",
                "⚠️ EBS costs estimated as ~8% of total infrastructure cost",
            ],
            effort="low",
        )

    def _simulate_spot_non_prod(
        self, plan: TerraformPlan, baseline: CostEstimate
    ) -> SimulationResult:
        """Estimate savings from using Spot for non-production EC2."""
        affected = []

        for r in plan.get_resources_by_type("aws_instance"):
            tags = {}
            raw_tags = r.get("tags", {})
            if isinstance(raw_tags, dict):
                tags = raw_tags
            elif isinstance(raw_tags, list) and raw_tags:
                tags = raw_tags[0] if isinstance(raw_tags[0], dict) else {}

            env = tags.get("Environment", tags.get("environment", "")).lower()
            if env not in ("prod", "production"):
                affected.append(r.id)

        if not affected:
            return self._make_result(
                scenario=SimulationScenario.SPOT_NON_PROD,
                scenario_name="Spot Instances for Non-Production",
                baseline=baseline.total_monthly_usd,
                projected=baseline.total_monthly_usd,
                affected=[],
                assumptions=[
                    "All EC2 instances are tagged as production — Spot not recommended"
                ],
                effort="low",
            )

        by_resource = {rc.resource_id: rc for rc in baseline.resource_costs}
        non_prod_cost = sum(
            by_resource[r.id].monthly_cost_usd
            for r in plan.get_resources_by_type("aws_instance")
            if r.id in affected and r.id in by_resource
        )
        savings = non_prod_cost * SPOT_DISCOUNT
        projected = baseline.total_monthly_usd - savings

        return self._make_result(
            scenario=SimulationScenario.SPOT_NON_PROD,
            scenario_name="Spot Instances for Non-Production",
            baseline=baseline.total_monthly_usd,
            projected=projected,
            affected=affected,
            assumptions=[
                f"{len(affected)} non-production EC2 instances eligible for Spot",
                f"~{int(SPOT_DISCOUNT * 100)}% average Spot discount vs On-Demand",
                "Dev/staging workloads can tolerate occasional interruptions",
                "Use mixed On-Demand (base) + Spot (burst) via ASG for resilience",
            ],
            effort="medium",
        )

    @staticmethod
    def _make_result(
        scenario: SimulationScenario,
        scenario_name: str,
        baseline: float,
        projected: float,
        affected: list[str],
        assumptions: list[str],
        effort: str,
    ) -> SimulationResult:
        delta = projected - baseline
        delta_pct = (delta / baseline * 100) if baseline > 0 else 0.0
        return SimulationResult(
            scenario=scenario,
            scenario_name=scenario_name,
            baseline_monthly_usd=round(baseline, 2),
            projected_monthly_usd=round(projected, 2),
            delta_usd=round(delta, 2),
            delta_pct=round(delta_pct, 1),
            affected_resources=affected,
            assumptions=assumptions,
            implementation_effort=effort,
        )
