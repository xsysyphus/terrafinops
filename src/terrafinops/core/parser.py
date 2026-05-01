"""Terraform HCL/JSON parser for TerraFinOps Intelligence.

Supports:
- Terraform HCL (.tf) files via python-hcl2
- Terraform plan JSON output (terraform show -json tfplan)
- Recursive directory scanning
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import hcl2
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class TerraformResource:
    """Represents a parsed Terraform resource block."""

    resource_type: str
    resource_name: str
    config: dict[str, Any]
    file_path: str = ""

    @property
    def id(self) -> str:
        return f"{self.resource_type}.{self.resource_name}"

    @property
    def is_aws(self) -> bool:
        return self.resource_type.startswith("aws_")

    @property
    def is_azure(self) -> bool:
        return self.resource_type.startswith("azurerm_")

    @property
    def is_gcp(self) -> bool:
        return self.resource_type.startswith("google_")

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def __repr__(self) -> str:
        return f"TerraformResource({self.resource_type}.{self.resource_name})"


@dataclass
class TerraformPlan:
    """Represents a parsed Terraform configuration or plan."""

    resources: list[TerraformResource] = field(default_factory=list)
    variables: dict[str, Any] = field(default_factory=dict)
    locals: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)
    data_sources: list[TerraformResource] = field(default_factory=list)
    modules: dict[str, Any] = field(default_factory=dict)
    source_files: list[str] = field(default_factory=list)
    provider_configs: dict[str, Any] = field(default_factory=dict)

    @property
    def resource_count(self) -> int:
        return len(self.resources)

    def get_resources_by_type(self, resource_type: str) -> list[TerraformResource]:
        return [r for r in self.resources if r.resource_type == resource_type]

    def get_aws_resources(self) -> list[TerraformResource]:
        return [r for r in self.resources if r.is_aws]

    def get_azure_resources(self) -> list[TerraformResource]:
        return [r for r in self.resources if r.is_azure]

    def get_gcp_resources(self) -> list[TerraformResource]:
        return [r for r in self.resources if r.is_gcp]

    def get_resource(self, resource_id: str) -> TerraformResource | None:
        for resource in self.resources:
            if resource.id == resource_id:
                return resource
        return None

    def get_tags(self, resource: TerraformResource) -> dict[str, str]:
        """Extract tags from a resource config."""
        tags = resource.config.get("tags", {})
        if isinstance(tags, list):
            tags = tags[0] if tags else {}
        return tags if isinstance(tags, dict) else {}

    def summary(self) -> dict[str, Any]:
        type_counts: dict[str, int] = {}
        for r in self.resources:
            type_counts[r.resource_type] = type_counts.get(r.resource_type, 0) + 1
        return {
            "total_resources": self.resource_count,
            "source_files": len(self.source_files),
            "resource_types": type_counts,
            "aws_resources": len(self.get_aws_resources()),
            "variables": len(self.variables),
        }


class TerraformParser:
    """Parser for Terraform HCL files and plan JSON output."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)

    def parse_directory(self, path: str | Path) -> TerraformPlan:
        """Parse all .tf files in a directory (recursive)."""
        plan = TerraformPlan()
        path = Path(path)

        if not path.exists():
            raise FileNotFoundError(f"Path not found: {path}")

        tf_files = sorted(path.rglob("*.tf"))
        if not tf_files:
            self.logger.warning("no_tf_files_found", path=str(path))
            return plan

        self.logger.info("parsing_directory", path=str(path), file_count=len(tf_files))

        for tf_file in tf_files:
            # Skip .terraform directory (downloaded providers/modules)
            if ".terraform" in tf_file.parts:
                continue
            try:
                self._parse_file(tf_file, plan)
                plan.source_files.append(str(tf_file))
            except Exception as e:
                self.logger.error("parse_error", file=str(tf_file), error=str(e))

        self.logger.info(
            "parsing_complete",
            resource_count=plan.resource_count,
            files_parsed=len(plan.source_files),
        )
        return plan

    def parse_file(self, file_path: str | Path) -> TerraformPlan:
        """Parse a single .tf file."""
        plan = TerraformPlan()
        file_path = Path(file_path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        self._parse_file(file_path, plan)
        plan.source_files.append(str(file_path))
        return plan

    def parse_plan_json(self, plan_input: str | Path | dict[str, Any]) -> TerraformPlan:
        """Parse terraform plan JSON output.

        Generate with: terraform plan -out=tfplan && terraform show -json tfplan
        """
        plan = TerraformPlan()

        if isinstance(plan_input, Path):
            with open(plan_input) as f:
                data: dict[str, Any] = json.load(f)
        elif isinstance(plan_input, str):
            # Could be a file path or JSON string
            path = Path(plan_input)
            if path.exists():
                with open(path) as f:
                    data = json.load(f)
            else:
                data = json.loads(plan_input)
        else:
            data = plan_input

        # Parse planned values (what will be created/changed)
        planned_values = data.get("planned_values", {})
        root_module = planned_values.get("root_module", {})
        self._parse_module_resources(root_module, plan, "")

        # Also parse resource changes for more detail
        resource_changes = data.get("resource_changes", [])
        for change in resource_changes:
            if change.get("change", {}).get("actions", []) in [
                ["create"],
                ["create", "delete"],
            ]:
                # Only count resources being created
                pass

        self.logger.info(
            "plan_json_parsed",
            resource_count=plan.resource_count,
            format_version=data.get("format_version", "unknown"),
        )
        return plan

    def _parse_file(self, file_path: Path, plan: TerraformPlan) -> None:
        """Parse a single .tf file and add resources to plan."""
        with open(file_path, encoding="utf-8") as f:
            try:
                data = hcl2.load(f)
            except Exception as e:
                self.logger.error("hcl2_parse_error", file=str(file_path), error=str(e))
                return

        # Parse resource blocks
        for resource_block in data.get("resource", []):
            for resource_type, resources in resource_block.items():
                for resource_name, config in resources.items():
                    normalized = self._normalize_config(config)
                    resource = TerraformResource(
                        resource_type=self._strip_ident(resource_type),
                        resource_name=self._strip_ident(resource_name),
                        config=normalized,
                        file_path=str(file_path),
                    )
                    plan.resources.append(resource)
                    self.logger.debug(
                        "resource_parsed",
                        resource_id=resource.id,
                        file=file_path.name,
                    )

        # Parse variable blocks
        for var_block in data.get("variable", []):
            for var_name, var_config in var_block.items():
                plan.variables[self._strip_ident(var_name)] = self._normalize_config(
                    var_config
                )

        # Parse locals
        for locals_block in data.get("locals", []):
            plan.locals.update(locals_block)

        # Parse outputs
        for output_block in data.get("output", []):
            for output_name, output_config in output_block.items():
                plan.outputs[self._strip_ident(output_name)] = self._normalize_config(
                    output_config
                )

        # Parse data sources
        for data_block in data.get("data", []):
            for data_type, data_sources in data_block.items():
                for data_name, config in data_sources.items():
                    resource = TerraformResource(
                        resource_type=self._strip_ident(data_type),
                        resource_name=self._strip_ident(data_name),
                        config=self._normalize_config(config),
                        file_path=str(file_path),
                    )
                    plan.data_sources.append(resource)

        # Parse provider configs
        for provider_block in data.get("provider", []):
            for provider_name, provider_config in provider_block.items():
                plan.provider_configs[self._strip_ident(provider_name)] = (
                    self._normalize_config(provider_config)
                )

    @staticmethod
    def _strip_ident(value: str) -> str:
        """Strip surrounding double-quotes from an HCL identifier or string value.

        Some python-hcl2 versions return '"name"' instead of 'name'.
        """
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            return value[1:-1]
        return value

    def _strip_value(self, value: Any) -> Any:
        """Recursively strip surrounding quotes from string values in config.

        Needed because some python-hcl2 versions quote all string scalars.
        """
        if isinstance(value, str):
            return self._strip_ident(value)
        if isinstance(value, dict):
            return {k: self._strip_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._strip_value(item) for item in value]
        return value

    def _normalize_config(self, config: Any) -> dict[str, Any]:
        """Normalize HCL2 parsed config (handles list-wrapped dicts and quoted values)."""
        if isinstance(config, list):
            if len(config) == 1 and isinstance(config[0], dict):
                raw = config[0]
            else:
                return {}
        elif isinstance(config, dict):
            raw = config
        else:
            return {}
        return {k: self._strip_value(v) for k, v in raw.items()}

    def _parse_module_resources(
        self, module: dict[str, Any], plan: TerraformPlan, prefix: str
    ) -> None:
        """Recursively parse resources from terraform plan JSON module."""
        for resource in module.get("resources", []):
            resource_type = resource.get("type", "")
            resource_name = resource.get("name", "")
            values = resource.get("values", {})
            address = resource.get("address", "")

            tf_resource = TerraformResource(
                resource_type=resource_type,
                resource_name=resource_name,
                config=values if isinstance(values, dict) else {},
                file_path=f"plan:{address}",
            )
            plan.resources.append(tf_resource)

        # Recursively parse child modules
        for child_module in module.get("child_modules", []):
            child_address = child_module.get("address", "")
            self._parse_module_resources(child_module, plan, child_address)
