"""Tests for Terraform state parser and drift analysis."""

from __future__ import annotations

import json

import pytest

from terrafinops.core.parser import TerraformPlan, TerraformResource
from terrafinops.core.state_parser import (
    DriftReport,
    StateAnalyzer,
    StateParser,
    StateResource,
    TerraformState,
)

# ──────────────────────────────────────────────────────────────────────────── #
# Helpers                                                                       #
# ──────────────────────────────────────────────────────────────────────────── #


def _state_json(resources: list[dict]) -> dict:
    """Build a minimal terraform.tfstate dict."""
    return {
        "version": 4,
        "terraform_version": "1.5.0",
        "resources": resources,
    }


def _resource_entry(
    rtype: str,
    name: str,
    attributes: dict | None = None,
    mode: str = "managed",
    provider: str = 'provider["registry.terraform.io/hashicorp/aws"]',
) -> dict:
    return {
        "mode": mode,
        "type": rtype,
        "name": name,
        "provider": provider,
        "instances": [{"attributes": attributes or {}}],
    }


def _plan_resource(rtype: str, name: str) -> TerraformResource:
    return TerraformResource(
        resource_type=rtype,
        resource_name=name,
        config={},
        file_path="main.tf",
    )


def _make_plan(*resources: TerraformResource) -> TerraformPlan:
    plan = TerraformPlan()
    plan.resources = list(resources)
    return plan


# ──────────────────────────────────────────────────────────────────────────── #
# StateResource                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #


class TestStateResource:
    def test_id_property(self):
        r = StateResource("aws_instance", "web", "provider")
        assert r.id == "aws_instance.web"

    def test_get_attribute_from_instance(self):
        r = StateResource(
            "aws_instance",
            "web",
            "provider",
            instances=[{"attributes": {"instance_type": "t3.micro"}}],
        )
        assert r.get_attribute("instance_type") == "t3.micro"

    def test_get_attribute_default_when_missing(self):
        r = StateResource("aws_instance", "web", "provider", instances=[])
        assert r.get_attribute("instance_type", "unknown") == "unknown"

    def test_get_attribute_no_instances_returns_default(self):
        r = StateResource("aws_instance", "web", "provider")
        assert r.get_attribute("anything") is None


# ──────────────────────────────────────────────────────────────────────────── #
# TerraformState                                                                #
# ──────────────────────────────────────────────────────────────────────────── #


class TestTerraformState:
    def test_resource_count(self):
        r1 = StateResource("aws_instance", "web", "p")
        r2 = StateResource("aws_db_instance", "db", "p")
        state = TerraformState(version=4, resources=[r1, r2])
        assert state.resource_count == 2

    def test_get_by_type_filters_correctly(self):
        r1 = StateResource("aws_instance", "web", "p")
        r2 = StateResource("aws_db_instance", "db", "p")
        state = TerraformState(version=4, resources=[r1, r2])
        ec2s = state.get_by_type("aws_instance")
        assert len(ec2s) == 1
        assert ec2s[0].resource_name == "web"

    def test_get_by_type_empty_result(self):
        state = TerraformState(version=4, resources=[])
        assert state.get_by_type("aws_lambda_function") == []

    def test_get_by_id_found(self):
        r = StateResource("aws_instance", "web", "p")
        state = TerraformState(version=4, resources=[r])
        found = state.get_by_id("aws_instance.web")
        assert found is r

    def test_get_by_id_not_found(self):
        state = TerraformState(version=4, resources=[])
        assert state.get_by_id("aws_instance.web") is None

    def test_resource_ids_returns_set(self):
        r1 = StateResource("aws_instance", "web", "p")
        r2 = StateResource("aws_db_instance", "db", "p")
        state = TerraformState(version=4, resources=[r1, r2])
        ids = state.resource_ids()
        assert ids == {"aws_instance.web", "aws_db_instance.db"}


# ──────────────────────────────────────────────────────────────────────────── #
# StateParser.parse_json                                                        #
# ──────────────────────────────────────────────────────────────────────────── #


class TestStateParserParseJson:
    def test_parses_empty_resources(self):
        state = StateParser().parse_json(_state_json([]))
        assert state.resource_count == 0
        assert state.version == 4

    def test_parses_single_resource(self):
        data = _state_json([_resource_entry("aws_instance", "web")])
        state = StateParser().parse_json(data)
        assert state.resource_count == 1
        assert state.resources[0].resource_type == "aws_instance"
        assert state.resources[0].resource_name == "web"

    def test_parses_multiple_resources(self):
        data = _state_json(
            [
                _resource_entry("aws_instance", "web"),
                _resource_entry("aws_db_instance", "db"),
                _resource_entry("aws_s3_bucket", "assets"),
            ]
        )
        state = StateParser().parse_json(data)
        assert state.resource_count == 3

    def test_skips_data_sources(self):
        data = _state_json(
            [
                _resource_entry("aws_instance", "web"),
                _resource_entry("aws_ami", "latest", mode="data"),
            ]
        )
        state = StateParser().parse_json(data)
        assert state.resource_count == 1  # only managed resource

    def test_parses_instance_attributes(self):
        data = _state_json(
            [
                _resource_entry(
                    "aws_instance", "web", attributes={"instance_type": "m5.large"}
                )
            ]
        )
        state = StateParser().parse_json(data)
        assert state.resources[0].get_attribute("instance_type") == "m5.large"

    def test_stores_provider(self):
        data = _state_json(
            [
                _resource_entry(
                    "aws_instance", "web", provider='provider["hashicorp/aws"]'
                )
            ]
        )
        state = StateParser().parse_json(data)
        assert "aws" in state.resources[0].provider.lower()

    def test_skips_entries_without_type(self):
        data = _state_json(
            [
                {"mode": "managed", "name": "web", "provider": "p", "instances": []},
            ]
        )
        state = StateParser().parse_json(data)
        assert state.resource_count == 0


# ──────────────────────────────────────────────────────────────────────────── #
# StateParser.parse_file                                                        #
# ──────────────────────────────────────────────────────────────────────────── #


class TestStateParserParseFile:
    def test_parses_valid_state_file(self, tmp_path):
        state_file = tmp_path / "terraform.tfstate"
        data = _state_json([_resource_entry("aws_instance", "web")])
        state_file.write_text(json.dumps(data))

        state = StateParser().parse_file(state_file)
        assert state.resource_count == 1

    def test_raises_on_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            StateParser().parse_file(tmp_path / "nonexistent.tfstate")

    def test_raises_on_invalid_json(self, tmp_path):
        state_file = tmp_path / "bad.tfstate"
        state_file.write_text("INVALID JSON }")
        with pytest.raises(ValueError, match="Invalid JSON"):
            StateParser().parse_file(state_file)


# ──────────────────────────────────────────────────────────────────────────── #
# DriftReport                                                                   #
# ──────────────────────────────────────────────────────────────────────────── #


class TestDriftReport:
    def test_has_drift_when_plan_only(self):
        report = DriftReport(plan_only=["aws_instance.new"], state_only=[], common=[])
        assert report.has_drift is True

    def test_has_drift_when_state_only(self):
        report = DriftReport(
            plan_only=[], state_only=["aws_instance.orphan"], common=[]
        )
        assert report.has_drift is True

    def test_no_drift_when_identical(self):
        report = DriftReport(plan_only=[], state_only=[], common=["aws_instance.web"])
        assert report.has_drift is False

    def test_summary_keys(self):
        report = DriftReport(
            plan_only=["a"],
            state_only=["b"],
            common=["c"],
        )
        s = report.summary()
        assert "has_drift" in s
        assert "plan_only_count" in s
        assert "state_only_count" in s
        assert "common_count" in s


# ──────────────────────────────────────────────────────────────────────────── #
# StateAnalyzer                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #


class TestStateAnalyzer:
    def test_empty_plan_and_state_no_drift(self):
        analyzer = StateAnalyzer()
        plan = _make_plan()
        state = TerraformState(version=4, resources=[])
        report = analyzer.compare(plan, state)
        assert not report.has_drift

    def test_plan_only_resource_detected(self):
        analyzer = StateAnalyzer()
        plan = _make_plan(_plan_resource("aws_instance", "web"))
        state = TerraformState(version=4, resources=[])  # empty state
        report = analyzer.compare(plan, state)
        assert "aws_instance.web" in report.plan_only
        assert report.state_only == []

    def test_state_only_resource_detected(self):
        analyzer = StateAnalyzer()
        plan = _make_plan()  # empty plan
        state = TerraformState(
            version=4,
            resources=[StateResource("aws_instance", "orphan", "p")],
        )
        report = analyzer.compare(plan, state)
        assert "aws_instance.orphan" in report.state_only
        assert report.plan_only == []

    def test_common_resources_detected(self):
        analyzer = StateAnalyzer()
        plan = _make_plan(_plan_resource("aws_instance", "web"))
        state = TerraformState(
            version=4,
            resources=[StateResource("aws_instance", "web", "p")],
        )
        report = analyzer.compare(plan, state)
        assert "aws_instance.web" in report.common
        assert not report.has_drift

    def test_mixed_resources(self):
        analyzer = StateAnalyzer()
        plan = _make_plan(
            _plan_resource("aws_instance", "web"),  # in plan and state
            _plan_resource("aws_instance", "new"),  # plan only (new resource)
        )
        state = TerraformState(
            version=4,
            resources=[
                StateResource("aws_instance", "web", "p"),  # in both
                StateResource("aws_s3_bucket", "old", "p"),  # state only (orphan)
            ],
        )
        report = analyzer.compare(plan, state)
        assert "aws_instance.new" in report.plan_only
        assert "aws_s3_bucket.old" in report.state_only
        assert "aws_instance.web" in report.common
        assert report.has_drift
