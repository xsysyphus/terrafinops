"""Terraform State Parser.

Parses terraform.tfstate (v4 format) to identify:
- Resources currently tracked in state
- Drift between state and a TerraformPlan (planned vs actual)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)


@dataclass
class StateResource:
    """A single resource tracked in Terraform state (v4 format)."""

    resource_type: str
    resource_name: str
    provider: str
    instances: list[dict[str, Any]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.resource_type}.{self.resource_name}"

    def get_attribute(self, key: str, default: Any = None) -> Any:
        """Get an attribute from the first instance (most common case)."""
        if not self.instances:
            return default
        return self.instances[0].get("attributes", {}).get(key, default)


@dataclass
class TerraformState:
    """Parsed terraform.tfstate contents."""

    version: int
    resources: list[StateResource] = field(default_factory=list)

    @property
    def resource_count(self) -> int:
        return len(self.resources)

    def get_by_type(self, resource_type: str) -> list[StateResource]:
        return [r for r in self.resources if r.resource_type == resource_type]

    def get_by_id(self, resource_id: str) -> StateResource | None:
        for r in self.resources:
            if r.id == resource_id:
                return r
        return None

    def resource_ids(self) -> set[str]:
        return {r.id for r in self.resources}


@dataclass
class DriftReport:
    """Compares a TerraformPlan (desired state) with TerraformState (actual)."""

    plan_only: list[str]  # resources planned but not in state (new)
    state_only: list[str]  # resources in state but not planned (orphaned)
    common: list[str]  # resources in both plan and state

    @property
    def has_drift(self) -> bool:
        return bool(self.plan_only or self.state_only)

    def summary(self) -> dict[str, Any]:
        return {
            "has_drift": self.has_drift,
            "plan_only_count": len(self.plan_only),
            "state_only_count": len(self.state_only),
            "common_count": len(self.common),
            "plan_only": self.plan_only,
            "state_only": self.state_only,
        }


class StateParser:
    """Parses Terraform state files (v4 JSON format)."""

    def parse_file(self, path: str | Path) -> TerraformState:
        """Parse a terraform.tfstate file from disk."""
        path = Path(path)
        try:
            with open(path) as f:
                data = json.load(f)
        except FileNotFoundError as e:
            raise FileNotFoundError(f"State file not found: {path}") from e
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in state file {path}: {e}") from e

        return self.parse_json(data)

    def parse_json(self, data: dict[str, Any]) -> TerraformState:
        """Parse a Terraform state dictionary (v4 format).

        State v4 format:
        {
          "version": 4,
          "resources": [
            {
              "type": "aws_instance",
              "name": "web",
              "provider": "provider[\\"registry.terraform.io/hashicorp/aws\\"]",
              "instances": [{"attributes": {...}}]
            }
          ]
        }
        """
        version = data.get("version", 0)
        raw_resources = data.get("resources", [])

        resources: list[StateResource] = []
        for raw in raw_resources:
            # Skip data sources and modules (mode != "managed")
            mode = raw.get("mode", "managed")
            if mode != "managed":
                continue

            resource_type = raw.get("type", "")
            resource_name = raw.get("name", "")
            provider = raw.get("provider", "")
            instances = raw.get("instances", [])

            if not resource_type or not resource_name:
                continue

            resources.append(
                StateResource(
                    resource_type=resource_type,
                    resource_name=resource_name,
                    provider=provider,
                    instances=instances,
                )
            )

        state = TerraformState(version=version, resources=resources)
        logger.info(
            "state_parsed",
            version=version,
            resource_count=len(resources),
        )
        return state


class StateAnalyzer:
    """Compares a TerraformPlan with a TerraformState to detect drift."""

    def compare(self, plan: TerraformPlan, state: TerraformState) -> DriftReport:
        """Return a DriftReport showing differences between plan and state.

        Args:
            plan: The desired infrastructure (from .tf files).
            state: The actual infrastructure (from terraform.tfstate).

        Returns:
            DriftReport with plan_only, state_only, and common resource IDs.
        """
        plan_ids = {r.id for r in plan.resources}
        state_ids = state.resource_ids()

        plan_only = sorted(plan_ids - state_ids)
        state_only = sorted(state_ids - plan_ids)
        common = sorted(plan_ids & state_ids)

        report = DriftReport(
            plan_only=plan_only,
            state_only=state_only,
            common=common,
        )

        logger.info(
            "drift_analysis_complete",
            plan_resources=len(plan_ids),
            state_resources=len(state_ids),
            plan_only=len(plan_only),
            state_only=len(state_only),
            common=len(common),
            has_drift=report.has_drift,
        )
        return report
