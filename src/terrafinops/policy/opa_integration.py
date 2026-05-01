"""Open Policy Agent (OPA) integration for policy enforcement.

Supports both:
1. Subprocess OPA binary (production)
2. Embedded rule evaluation (no OPA binary required)
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import structlog

from terrafinops.core.parser import TerraformPlan

logger = structlog.get_logger(__name__)


@dataclass
class PolicyViolation:
    """A policy violation detected during evaluation."""

    policy_id: str
    severity: str  # "deny" | "warn"
    message: str
    resource_id: str
    rule_name: str


@dataclass
class PolicyResult:
    """Result of policy evaluation."""

    violations: list[PolicyViolation] = field(default_factory=list)
    passed: bool = True
    policies_evaluated: int = 0

    def add_violation(self, violation: PolicyViolation) -> None:
        self.violations.append(violation)
        if violation.severity == "deny":
            self.passed = False

    @property
    def deny_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "deny")

    @property
    def warn_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "warn")


# Built-in policies (embedded, no OPA binary required)
BUILTIN_POLICIES = {
    "mandatory_tags": {
        "description": "All billable resources must have required tags",
        "severity": "warn",
        "required_tags": ["Environment", "Project", "Owner"],
    },
    "no_public_rds": {
        "description": "RDS instances must not be publicly accessible",
        "severity": "deny",
    },
    "encrypted_storage": {
        "description": "EBS volumes and RDS must be encrypted",
        "severity": "warn",
    },
    "deletion_protection_prod": {
        "description": "Production databases must have deletion protection",
        "severity": "deny",
    },
}


class PolicyEngine:
    """Evaluates FinOps policies against Terraform plans."""

    def __init__(self, opa_binary: str | None = None) -> None:
        self.opa_binary = opa_binary
        self.logger = structlog.get_logger(__name__)

    def evaluate(
        self,
        plan: TerraformPlan,
        policy_dir: Path | None = None,
        enabled_policies: list[str] | None = None,
    ) -> PolicyResult:
        """Evaluate all policies against the Terraform plan."""
        result = PolicyResult()

        # Always run built-in policies
        builtin_violations = self._run_builtin_policies(plan, enabled_policies)
        for v in builtin_violations:
            result.add_violation(v)
        result.policies_evaluated += len(BUILTIN_POLICIES)

        # Run OPA policies if binary available
        if self.opa_binary and policy_dir and policy_dir.exists():
            opa_violations = self._run_opa_policies(plan, policy_dir)
            for v in opa_violations:
                result.add_violation(v)

        self.logger.info(
            "policy_evaluation_complete",
            violations=len(result.violations),
            passed=result.passed,
            deny_count=result.deny_count,
            warn_count=result.warn_count,
        )
        return result

    def _run_builtin_policies(
        self, plan: TerraformPlan, enabled: list[str] | None
    ) -> list[PolicyViolation]:
        """Run embedded policy checks."""
        violations: list[PolicyViolation] = []
        checks = {
            "mandatory_tags": self._check_mandatory_tags,
            "no_public_rds": self._check_no_public_rds,
            "encrypted_storage": self._check_encrypted_storage,
            "deletion_protection_prod": self._check_deletion_protection,
        }

        for policy_id, check_fn in checks.items():
            if enabled and policy_id not in enabled:
                continue
            violations.extend(check_fn(plan, policy_id))

        return violations

    def _check_mandatory_tags(
        self, plan: TerraformPlan, policy_id: str
    ) -> list[PolicyViolation]:
        required = {"Environment", "Project", "Owner"}
        violations: list[PolicyViolation] = []

        for resource in plan.get_aws_resources():
            tags = plan.get_tags(resource)
            missing = required - set(tags.keys())
            if missing:
                violations.append(
                    PolicyViolation(
                        policy_id=policy_id,
                        severity="warn",
                        message=f"Missing required tags: {', '.join(sorted(missing))}",
                        resource_id=resource.id,
                        rule_name="mandatory_tags",
                    )
                )
        return violations

    def _check_no_public_rds(
        self, plan: TerraformPlan, policy_id: str
    ) -> list[PolicyViolation]:
        violations: list[PolicyViolation] = []
        for resource in plan.get_resources_by_type("aws_db_instance"):
            if resource.get("publicly_accessible"):
                violations.append(
                    PolicyViolation(
                        policy_id=policy_id,
                        severity="deny",
                        message="RDS instance must not be publicly accessible",
                        resource_id=resource.id,
                        rule_name="no_public_rds",
                    )
                )
        return violations

    def _check_encrypted_storage(
        self, plan: TerraformPlan, policy_id: str
    ) -> list[PolicyViolation]:
        violations: list[PolicyViolation] = []

        for resource in plan.get_resources_by_type("aws_db_instance"):
            if not resource.get("storage_encrypted", False):
                violations.append(
                    PolicyViolation(
                        policy_id=policy_id,
                        severity="warn",
                        message="RDS instance storage is not encrypted",
                        resource_id=resource.id,
                        rule_name="encrypted_rds",
                    )
                )

        for resource in plan.get_resources_by_type("aws_ebs_volume"):
            if not resource.get("encrypted", False):
                violations.append(
                    PolicyViolation(
                        policy_id=policy_id,
                        severity="warn",
                        message="EBS volume is not encrypted",
                        resource_id=resource.id,
                        rule_name="encrypted_ebs",
                    )
                )
        return violations

    def _check_deletion_protection(
        self, plan: TerraformPlan, policy_id: str
    ) -> list[PolicyViolation]:
        violations: list[PolicyViolation] = []
        for resource in plan.get_resources_by_type("aws_db_instance"):
            tags = plan.get_tags(resource)
            env = tags.get("Environment", tags.get("environment", "")).lower()
            if env in ("prod", "production") and not resource.get(
                "deletion_protection"
            ):
                violations.append(
                    PolicyViolation(
                        policy_id=policy_id,
                        severity="deny",
                        message="Production RDS instance must have deletion_protection = true",
                        resource_id=resource.id,
                        rule_name="deletion_protection_prod",
                    )
                )
        return violations

    def _run_opa_policies(
        self, plan: TerraformPlan, policy_dir: Path
    ) -> list[PolicyViolation]:
        """Run OPA binary with .rego policies."""
        violations: list[PolicyViolation] = []

        # Serialize plan to JSON for OPA input
        plan_data = {
            "resources": [
                {
                    "id": r.id,
                    "type": r.resource_type,
                    "name": r.resource_name,
                    "config": r.config,
                }
                for r in plan.resources
            ]
        }

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"input": plan_data}, f)
            input_file = f.name

        try:
            result = subprocess.run(
                [
                    self.opa_binary,
                    "eval",
                    "--input",
                    input_file,
                    "--data",
                    str(policy_dir),
                    "--format",
                    "json",
                    "data.terrafinops.deny",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )

            if result.returncode == 0:
                output = json.loads(result.stdout)
                for binding in output.get("result", []):
                    for expr in binding.get("expressions", []):
                        for msg in expr.get("value", []):
                            violations.append(
                                PolicyViolation(
                                    policy_id="opa",
                                    severity="deny",
                                    message=str(msg),
                                    resource_id="unknown",
                                    rule_name="opa_policy",
                                )
                            )
        except subprocess.TimeoutExpired:
            self.logger.error("opa_timeout")
        except Exception as e:
            self.logger.error("opa_error", error=str(e))
        finally:
            Path(input_file).unlink(missing_ok=True)

        return violations
