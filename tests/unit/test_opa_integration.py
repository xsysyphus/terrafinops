"""Tests for OPA/built-in policy engine."""

from __future__ import annotations

from terrafinops.core.parser import TerraformPlan, TerraformResource
from terrafinops.policy.opa_integration import (
    PolicyEngine,
    PolicyResult,
    PolicyViolation,
)

# ──────────────────────────────────────────────────────────────────────────── #
# Helpers                                                                       #
# ──────────────────────────────────────────────────────────────────────────── #


def _resource(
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


def _plan(*resources: TerraformResource) -> TerraformPlan:
    plan = TerraformPlan()
    plan.resources = list(resources)
    return plan


FULL_TAGS = {"Environment": "dev", "Project": "myapp", "Owner": "team"}


# ──────────────────────────────────────────────────────────────────────────── #
# PolicyResult dataclass                                                        #
# ──────────────────────────────────────────────────────────────────────────── #


class TestPolicyResult:
    def test_defaults_to_passed_with_no_violations(self):
        result = PolicyResult()
        assert result.passed is True
        assert result.deny_count == 0
        assert result.warn_count == 0
        assert result.violations == []

    def test_deny_violation_sets_passed_false(self):
        result = PolicyResult()
        v = PolicyViolation("p1", "deny", "msg", "res", "rule")
        result.add_violation(v)
        assert result.passed is False

    def test_warn_violation_does_not_set_passed_false(self):
        result = PolicyResult()
        v = PolicyViolation("p1", "warn", "msg", "res", "rule")
        result.add_violation(v)
        assert result.passed is True

    def test_deny_count_property(self):
        result = PolicyResult()
        result.add_violation(PolicyViolation("p1", "deny", "m", "r", "rule1"))
        result.add_violation(PolicyViolation("p2", "warn", "m", "r", "rule2"))
        assert result.deny_count == 1

    def test_warn_count_property(self):
        result = PolicyResult()
        result.add_violation(PolicyViolation("p1", "deny", "m", "r", "rule1"))
        result.add_violation(PolicyViolation("p2", "warn", "m", "r", "rule2"))
        result.add_violation(PolicyViolation("p3", "warn", "m", "r", "rule3"))
        assert result.warn_count == 2


# ──────────────────────────────────────────────────────────────────────────── #
# Empty plan                                                                    #
# ──────────────────────────────────────────────────────────────────────────── #


class TestPolicyEngineEmptyPlan:
    def test_empty_plan_passes_all_policies(self):
        engine = PolicyEngine()
        result = engine.evaluate(_plan())
        assert result.passed is True
        assert result.violations == []

    def test_evaluate_returns_policy_result_instance(self):
        engine = PolicyEngine()
        result = engine.evaluate(_plan())
        assert isinstance(result, PolicyResult)

    def test_policies_evaluated_count(self):
        engine = PolicyEngine()
        result = engine.evaluate(_plan())
        # 4 built-in policies are always evaluated
        assert result.policies_evaluated == 4


# ──────────────────────────────────────────────────────────────────────────── #
# no_public_rds policy                                                          #
# ──────────────────────────────────────────────────────────────────────────── #


class TestNoPublicRdsPolicy:
    def test_public_rds_triggers_deny(self):
        engine = PolicyEngine()
        rds = _resource("aws_db_instance", "mydb", {"publicly_accessible": True})
        result = engine.evaluate(_plan(rds))
        assert any(v.rule_name == "no_public_rds" for v in result.violations)
        assert any(v.severity == "deny" for v in result.violations)

    def test_private_rds_passes_no_public_rule(self):
        engine = PolicyEngine()
        rds = _resource(
            "aws_db_instance",
            "mydb",
            {
                "publicly_accessible": False,
                "storage_encrypted": True,
                "deletion_protection": True,
                "tags": FULL_TAGS,
            },
        )
        result = engine.evaluate(_plan(rds), enabled_policies=["no_public_rds"])
        assert result.deny_count == 0

    def test_rds_without_publicly_accessible_field_passes(self):
        engine = PolicyEngine()
        rds = _resource("aws_db_instance", "mydb", {"instance_class": "db.t3.medium"})
        result = engine.evaluate(_plan(rds), enabled_policies=["no_public_rds"])
        assert all(v.rule_name != "no_public_rds" for v in result.violations)


# ──────────────────────────────────────────────────────────────────────────── #
# mandatory_tags policy                                                         #
# ──────────────────────────────────────────────────────────────────────────── #


class TestMandatoryTagsPolicy:
    def test_missing_tags_triggers_warn(self):
        engine = PolicyEngine()
        ec2 = _resource("aws_instance", "web", {"instance_type": "t3.micro"})
        result = engine.evaluate(_plan(ec2), enabled_policies=["mandatory_tags"])
        assert any(v.rule_name == "mandatory_tags" for v in result.violations)
        assert any(v.severity == "warn" for v in result.violations)

    def test_all_required_tags_present_no_violation(self):
        engine = PolicyEngine()
        ec2 = _resource(
            "aws_instance",
            "web",
            {
                "instance_type": "t3.micro",
                "tags": FULL_TAGS,
            },
        )
        result = engine.evaluate(_plan(ec2), enabled_policies=["mandatory_tags"])
        assert all(v.rule_name != "mandatory_tags" for v in result.violations)

    def test_partial_tags_triggers_warn(self):
        engine = PolicyEngine()
        # Only "Environment" tag — missing "Project" and "Owner"
        ec2 = _resource(
            "aws_instance",
            "web",
            {
                "tags": {"Environment": "dev"},
            },
        )
        result = engine.evaluate(_plan(ec2), enabled_policies=["mandatory_tags"])
        assert any(v.rule_name == "mandatory_tags" for v in result.violations)


# ──────────────────────────────────────────────────────────────────────────── #
# encrypted_storage policy                                                      #
# ──────────────────────────────────────────────────────────────────────────── #


class TestEncryptedStoragePolicy:
    def test_unencrypted_rds_triggers_warn(self):
        engine = PolicyEngine()
        rds = _resource("aws_db_instance", "mydb", {"storage_encrypted": False})
        result = engine.evaluate(_plan(rds), enabled_policies=["encrypted_storage"])
        assert any(v.rule_name == "encrypted_rds" for v in result.violations)

    def test_encrypted_rds_passes(self):
        engine = PolicyEngine()
        rds = _resource("aws_db_instance", "mydb", {"storage_encrypted": True})
        result = engine.evaluate(_plan(rds), enabled_policies=["encrypted_storage"])
        assert all(v.rule_name != "encrypted_rds" for v in result.violations)

    def test_unencrypted_ebs_triggers_warn(self):
        engine = PolicyEngine()
        vol = _resource("aws_ebs_volume", "data", {"encrypted": False, "size": 100})
        result = engine.evaluate(_plan(vol), enabled_policies=["encrypted_storage"])
        assert any(v.rule_name == "encrypted_ebs" for v in result.violations)

    def test_encrypted_ebs_passes(self):
        engine = PolicyEngine()
        vol = _resource("aws_ebs_volume", "data", {"encrypted": True, "size": 100})
        result = engine.evaluate(_plan(vol), enabled_policies=["encrypted_storage"])
        assert all(v.rule_name != "encrypted_ebs" for v in result.violations)


# ──────────────────────────────────────────────────────────────────────────── #
# deletion_protection_prod policy                                               #
# ──────────────────────────────────────────────────────────────────────────── #


class TestDeletionProtectionPolicy:
    def test_prod_rds_without_deletion_protection_triggers_deny(self):
        engine = PolicyEngine()
        rds = _resource(
            "aws_db_instance",
            "proddb",
            {
                "tags": {"Environment": "prod", "Project": "myapp", "Owner": "team"},
                "deletion_protection": False,
            },
        )
        result = engine.evaluate(
            _plan(rds), enabled_policies=["deletion_protection_prod"]
        )
        assert any(v.rule_name == "deletion_protection_prod" for v in result.violations)

    def test_prod_rds_with_deletion_protection_passes(self):
        engine = PolicyEngine()
        rds = _resource(
            "aws_db_instance",
            "proddb",
            {
                "tags": {"Environment": "prod", "Project": "myapp", "Owner": "team"},
                "deletion_protection": True,
            },
        )
        result = engine.evaluate(
            _plan(rds), enabled_policies=["deletion_protection_prod"]
        )
        assert all(v.rule_name != "deletion_protection_prod" for v in result.violations)

    def test_non_prod_rds_without_deletion_protection_passes(self):
        engine = PolicyEngine()
        rds = _resource(
            "aws_db_instance",
            "devdb",
            {
                "tags": {"Environment": "dev", "Project": "myapp", "Owner": "team"},
            },
        )
        result = engine.evaluate(
            _plan(rds), enabled_policies=["deletion_protection_prod"]
        )
        assert all(v.rule_name != "deletion_protection_prod" for v in result.violations)


# ──────────────────────────────────────────────────────────────────────────── #
# enabled_policies filter                                                       #
# ──────────────────────────────────────────────────────────────────────────── #


class TestEnabledPoliciesFilter:
    def test_filter_runs_only_specified_policies(self):
        engine = PolicyEngine()
        # RDS that is public AND unencrypted AND missing tags
        rds = _resource("aws_db_instance", "mydb", {"publicly_accessible": True})
        result = engine.evaluate(_plan(rds), enabled_policies=["no_public_rds"])

        rule_names = {v.rule_name for v in result.violations}
        assert "no_public_rds" in rule_names
        # mandatory_tags and encrypted_rds should NOT be evaluated
        assert "mandatory_tags" not in rule_names
        assert "encrypted_rds" not in rule_names

    def test_none_enabled_list_runs_all_builtin_policies(self):
        """When enabled_policies=None (default), all built-in policies run."""
        engine = PolicyEngine()
        rds = _resource("aws_db_instance", "mydb", {"publicly_accessible": True})
        result = engine.evaluate(_plan(rds), enabled_policies=None)
        # no_public_rds fires because enabled_policies=None means all run
        assert any(v.rule_name == "no_public_rds" for v in result.violations)
