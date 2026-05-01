"""Carbon Footprint Estimator for AWS Terraform resources.

Estimates CO2 emissions based on:
- AWS region carbon intensity (gCO2eq/kWh) — electricitymap.org / US EPA 2024
- Instance power consumption (W) — SPECpower benchmarks
- Monthly uptime assumption (730h/month)
"""

from __future__ import annotations

from dataclasses import dataclass

import structlog

from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)

# Carbon intensity (gCO2eq/kWh) by AWS region — 2024 data
REGION_CARBON_INTENSITY: dict[str, float] = {
    "us-east-1": 386,  # Virginia — PJM grid
    "us-east-2": 410,  # Ohio — Midwest grid
    "us-west-1": 215,  # California — CAISO
    "us-west-2": 136,  # Oregon — hydro-heavy
    "ca-central-1": 30,  # Canada — hydro dominant
    "eu-west-1": 290,  # Ireland — wind energy
    "eu-west-2": 228,  # London
    "eu-west-3": 56,  # Paris — nuclear-heavy
    "eu-central-1": 338,  # Frankfurt
    "eu-north-1": 8,  # Stockholm — nearly zero carbon
    "eu-south-1": 233,  # Milan
    "ap-southeast-1": 493,  # Singapore — gas
    "ap-southeast-2": 650,  # Sydney — coal-heavy
    "ap-northeast-1": 467,  # Tokyo
    "ap-northeast-2": 415,  # Seoul
    "ap-northeast-3": 467,  # Osaka
    "ap-south-1": 708,  # Mumbai — coal-heavy
    "ap-east-1": 550,  # Hong Kong
    "sa-east-1": 95,  # São Paulo — hydro
    "me-south-1": 732,  # Bahrain
    "af-south-1": 928,  # Cape Town — coal
}

DEFAULT_CARBON_INTENSITY = 400.0  # gCO2eq/kWh global average

# Watts per vCPU by instance family (based on SPECpower + AWS Sustainability)
INSTANCE_POWER_WATTS_PER_VCPU: dict[str, float] = {
    # Burstable (low power, shared physical)
    "t3": 3.5,
    "t3a": 3.3,
    "t4g": 2.8,
    # General purpose x86
    "m5": 4.5,
    "m5a": 4.3,
    "m5n": 4.6,
    "m6i": 4.2,
    "m6a": 4.0,
    # General purpose Graviton (more efficient)
    "m6g": 3.2,
    "m7g": 2.9,
    # Compute optimized x86
    "c5": 5.0,
    "c5a": 4.8,
    "c5n": 5.2,
    "c6i": 4.8,
    "c6a": 4.6,
    # Compute optimized Graviton
    "c6g": 3.8,
    "c7g": 3.5,
    # Memory optimized x86
    "r5": 5.5,
    "r5a": 5.3,
    "r5n": 5.7,
    "r6i": 5.2,
    "r6a": 5.0,
    # Memory optimized Graviton
    "r6g": 4.0,
    "r7g": 3.8,
    # Memory intensive
    "x1": 8.0,
    "x2": 8.5,
    # GPU instances
    "g4dn": 12.0,
    "g5": 15.0,
    "p3": 20.0,
    "p4d": 30.0,
}

DEFAULT_WATTS_PER_VCPU = 5.0

# vCPU count per instance size
VCPU_BY_SIZE: dict[str, int] = {
    "nano": 2,
    "micro": 2,
    "small": 2,
    "medium": 2,
    "large": 2,
    "xlarge": 4,
    "2xlarge": 8,
    "4xlarge": 16,
    "8xlarge": 32,
    "12xlarge": 48,
    "16xlarge": 64,
    "24xlarge": 96,
    "32xlarge": 128,
    "metal": 128,
}

HOURS_PER_MONTH = 730.0
KG_CO2_PER_KM_CAR = 0.21  # kg CO2 per km — average gasoline car


@dataclass
class CarbonEstimate:
    """Carbon footprint estimate for a single resource."""

    resource_id: str
    resource_type: str
    kg_co2_per_month: float
    grams_co2_per_hour: float
    region: str
    carbon_intensity_g_kwh: float
    estimated_watts: float
    vcpu_count: int

    @property
    def kg_co2_per_year(self) -> float:
        return self.kg_co2_per_month * 12


@dataclass
class CarbonReport:
    """Aggregated carbon footprint for the entire plan."""

    resource_estimates: list[CarbonEstimate]
    total_kg_co2_per_month: float
    total_kg_co2_per_year: float
    equivalent_car_km_per_year: float  # total CO2 / 0.21 kg/km
    region: str
    carbon_intensity_g_kwh: float

    @property
    def equivalent_flights_nyc_la(self) -> float:
        """Equivalent transatlantic flights (NYC→LA ≈ 250 kg CO2 one-way)."""
        return round(self.total_kg_co2_per_year / 250.0, 1)

    @property
    def top_emitters(self) -> list[CarbonEstimate]:
        """Top 5 resources by monthly CO2 emission."""
        return sorted(
            self.resource_estimates,
            key=lambda x: x.kg_co2_per_month,
            reverse=True,
        )[:5]


class CarbonFootprintEstimator:
    """Estimates CO2 emissions from Terraform-defined AWS infrastructure."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def estimate(self, plan: TerraformPlan, region: str = "us-east-1") -> CarbonReport:
        """Estimate carbon footprint for all compute resources in the plan."""
        carbon_intensity = REGION_CARBON_INTENSITY.get(region, DEFAULT_CARBON_INTENSITY)
        estimates: list[CarbonEstimate] = []

        for resource in plan.get_aws_resources():
            est = self._estimate_resource(resource, region, carbon_intensity)
            if est is not None:
                estimates.append(est)

        total_monthly = sum(e.kg_co2_per_month for e in estimates)
        total_yearly = total_monthly * 12

        self.logger.info(
            "carbon_estimation_complete",
            resources=len(estimates),
            total_kg_co2_month=round(total_monthly, 2),
            region=region,
        )

        return CarbonReport(
            resource_estimates=estimates,
            total_kg_co2_per_month=round(total_monthly, 3),
            total_kg_co2_per_year=round(total_yearly, 3),
            equivalent_car_km_per_year=round(total_yearly / KG_CO2_PER_KM_CAR, 0),
            region=region,
            carbon_intensity_g_kwh=carbon_intensity,
        )

    def _estimate_resource(
        self,
        resource: object,
        region: str,
        carbon_intensity: float,
    ) -> CarbonEstimate | None:
        """Estimate carbon for a single resource (EC2, RDS, Lambda, ASG)."""
        resource_type = getattr(resource, "resource_type", "")
        resource_id = getattr(resource, "id", "unknown")

        watts, vcpus = 0.0, 0

        if resource_type == "aws_instance":
            instance_type = str(resource.get("instance_type", "t3.micro"))  # type: ignore[union-attr]
            watts, vcpus = self._instance_watts(instance_type)

        elif resource_type == "aws_db_instance":
            instance_class = str(resource.get("instance_class", "db.t3.micro"))  # type: ignore[union-attr]
            it = instance_class.replace("db.", "")
            watts, vcpus = self._instance_watts(it)
            multi_az = resource.get("multi_az", False)  # type: ignore[union-attr]
            if multi_az:
                watts *= 2  # standby instance consumes similar power

        elif resource_type == "aws_lambda_function":
            memory_mb = float(resource.get("memory_size", 128) or 128)  # type: ignore[union-attr]
            # Lambda: approx 0.5W per 128MB during execution; billed per 100ms
            # Assume 10% average utilization for estimation
            watts = (memory_mb / 128) * 0.5 * 0.1
            vcpus = 0

        elif resource_type == "aws_autoscaling_group":
            # Estimate based on average capacity
            min_size = int(resource.get("min_size", 1) or 1)  # type: ignore[union-attr]
            max_size = int(resource.get("max_size", 1) or 1)  # type: ignore[union-attr]
            avg_size = (min_size + max_size) / 2

            # Try to get instance type from launch template reference (best-effort)
            watts = avg_size * DEFAULT_WATTS_PER_VCPU * 2  # 2 vCPU default
            vcpus = int(avg_size * 2)

        else:
            return None

        if watts <= 0:
            return None

        # W → kWh/month → kg CO2/month
        kwh_per_month = (watts * HOURS_PER_MONTH) / 1000.0
        kg_co2_per_month = kwh_per_month * carbon_intensity / 1000.0  # g → kg
        grams_per_hour = watts * carbon_intensity / 1000.0  # g/h

        return CarbonEstimate(
            resource_id=resource_id,
            resource_type=resource_type,
            kg_co2_per_month=round(kg_co2_per_month, 4),
            grams_co2_per_hour=round(grams_per_hour, 4),
            region=region,
            carbon_intensity_g_kwh=carbon_intensity,
            estimated_watts=round(watts, 2),
            vcpu_count=vcpus,
        )

    def _instance_watts(self, instance_type: str) -> tuple[float, int]:
        """Return (estimated_watts, vcpu_count) for an instance type."""
        if not instance_type or "." not in instance_type:
            return DEFAULT_WATTS_PER_VCPU * 2, 2

        parts = instance_type.split(".")
        family = parts[0].lower()
        size = parts[-1].lower() if len(parts) > 1 else "medium"

        watts_per_vcpu = INSTANCE_POWER_WATTS_PER_VCPU.get(
            family, DEFAULT_WATTS_PER_VCPU
        )
        vcpus = VCPU_BY_SIZE.get(size, 4)
        total_watts = watts_per_vcpu * vcpus

        return total_watts, vcpus

    def compare_regions(
        self,
        plan: TerraformPlan,
        regions: list[str] | None = None,
    ) -> dict[str, CarbonReport]:
        """Compare carbon footprint across multiple regions."""
        if regions is None:
            regions = ["us-east-1", "us-west-2", "eu-north-1", "eu-west-1", "sa-east-1"]

        return {region: self.estimate(plan, region) for region in regions}
