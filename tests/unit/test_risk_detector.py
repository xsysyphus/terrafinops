"""Unit tests for RiskDetector."""

from __future__ import annotations

import pytest

from terrafinops.analysis.risk_detector import (
    RiskCategory,
    RiskDetector,
    RiskLevel,
    RiskReport,
)
from terrafinops.core.parser import TerraformPlan, TerraformResource


@pytest.fixture
def detector() -> RiskDetector:
    return RiskDetector()


class TestRiskDetectorTags:
    def test_missing_all_tags(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="web",
                config={"instance_type": "t3.micro"},  # No tags
            )
        )
        report = detector.analyze(plan)
        tag_findings = [f for f in report.findings if f.rule_id == "TAGS-001"]
        assert len(tag_findings) == 1
        assert tag_findings[0].level in (RiskLevel.HIGH, RiskLevel.MEDIUM)

    def test_missing_some_tags(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="web",
                config={
                    "instance_type": "t3.micro",
                    "tags": {
                        "Environment": "dev"
                    },  # Missing Project, Owner, CostCenter
                },
            )
        )
        report = detector.analyze(plan)
        tag_findings = [f for f in report.findings if f.rule_id == "TAGS-001"]
        assert len(tag_findings) == 1

    def test_complete_tags_no_finding(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="web",
                config={
                    "instance_type": "t3.micro",
                    "tags": {
                        "Environment": "prod",
                        "Project": "myapp",
                        "Owner": "team@example.com",
                        "CostCenter": "CC-001",
                    },
                },
            )
        )
        report = detector.analyze(plan)
        tag_findings = [f for f in report.findings if f.rule_id == "TAGS-001"]
        assert len(tag_findings) == 0


class TestRiskDetectorRDS:
    def test_rds_publicly_accessible(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.t3.micro",
                    "engine": "postgres",
                    "allocated_storage": 20,
                    "publicly_accessible": True,
                    "tags": {"Environment": "dev"},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "RDS-004"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.CRITICAL

    def test_rds_no_backup(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.t3.micro",
                    "engine": "mysql",
                    "allocated_storage": 20,
                    "backup_retention_period": 0,
                    "tags": {},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "RDS-002"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.CRITICAL

    def test_rds_not_encrypted(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.t3.micro",
                    "engine": "postgres",
                    "allocated_storage": 20,
                    "storage_encrypted": False,
                    "tags": {},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "RDS-003"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH

    def test_rds_prod_no_deletion_protection(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.m5.large",
                    "engine": "mysql",
                    "allocated_storage": 100,
                    "deletion_protection": False,
                    "tags": {"Environment": "production"},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "RDS-001"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH

    def test_rds_good_config_no_critical(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_db_instance",
                resource_name="db",
                config={
                    "instance_class": "db.t3.micro",
                    "engine": "postgres",
                    "allocated_storage": 20,
                    "storage_encrypted": True,
                    "deletion_protection": True,
                    "backup_retention_period": 7,
                    "publicly_accessible": False,
                    "tags": {
                        "Environment": "production",
                        "Project": "myapp",
                        "Owner": "dba@example.com",
                        "CostCenter": "CC-001",
                    },
                },
            )
        )
        report = detector.analyze(plan)
        critical_findings = [
            f for f in report.findings if f.level == RiskLevel.CRITICAL
        ]
        assert len(critical_findings) == 0


class TestRiskDetectorEC2:
    def test_large_instance_flagged(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="big",
                config={
                    "instance_type": "m5.8xlarge",
                    "ami": "ami-12345678",
                    "tags": {"Environment": "prod"},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "EC2-001"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH

    def test_monitoring_disabled_flagged(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="web",
                config={
                    "instance_type": "t3.micro",
                    "ami": "ami-12345678",
                    "monitoring": False,
                    "tags": {
                        "Environment": "dev",
                        "Project": "test",
                        "Owner": "me",
                        "CostCenter": "CC-1",
                    },
                },
            )
        )
        report = detector.analyze(plan)
        monitoring_findings = [f for f in report.findings if f.rule_id == "EC2-002"]
        assert len(monitoring_findings) == 1


class TestRiskDetectorASG:
    def test_dangerous_asg_max_size(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_autoscaling_group",
                resource_name="workers",
                config={
                    "min_size": 1,
                    "max_size": 100,
                    "desired_capacity": 2,
                    "tags": [],
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "ASG-001"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH

    def test_reasonable_asg_no_finding(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_autoscaling_group",
                resource_name="workers",
                config={
                    "min_size": 2,
                    "max_size": 6,
                    "desired_capacity": 3,
                    "tags": [],
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "ASG-001"]
        assert len(findings) == 0


class TestRiskDetectorLambda:
    def test_high_memory_long_timeout(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_lambda_function",
                resource_name="heavy",
                config={
                    "memory_size": 2048,
                    "timeout": 900,
                    "runtime": "python3.12",
                    "handler": "main.handler",
                    "filename": "func.zip",
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "LAMBDA-001"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH


class TestRiskDetectorPlanLevel:
    def test_multiple_environments_flagged(self, detector: RiskDetector) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="prod_web",
                config={
                    "instance_type": "t3.micro",
                    "tags": {"Environment": "production"},
                },
            )
        )
        plan.resources.append(
            TerraformResource(
                resource_type="aws_instance",
                resource_name="dev_web",
                config={
                    "instance_type": "t3.micro",
                    "tags": {"Environment": "development"},
                },
            )
        )
        report = detector.analyze(plan)
        findings = [f for f in report.findings if f.rule_id == "ENV-001"]
        assert len(findings) == 1
        assert findings[0].level == RiskLevel.HIGH

    def test_risk_score_accumulates(
        self, detector: RiskDetector, problematic_plan: TerraformPlan
    ) -> None:
        report = detector.analyze(problematic_plan)
        assert report.total_score > 0
        assert len(report.findings) > 0


class TestRiskReport:
    def test_by_level(self) -> None:
        report = RiskReport()
        from terrafinops.analysis.risk_detector import RiskFinding

        report.add(
            RiskFinding(
                resource_id="r1",
                resource_type="aws_instance",
                rule_id="TEST-001",
                level=RiskLevel.CRITICAL,
                category=RiskCategory.SECURITY,
                title="Critical finding",
                description="desc",
                recommendation="fix",
            )
        )
        report.add(
            RiskFinding(
                resource_id="r2",
                resource_type="aws_s3_bucket",
                rule_id="TEST-002",
                level=RiskLevel.HIGH,
                category=RiskCategory.MISSING_TAGS,
                title="High finding",
                description="desc",
                recommendation="fix",
            )
        )
        assert report.critical_count == 1
        assert report.high_count == 1
        assert len(report.by_level) == 2
