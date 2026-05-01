"""Unit tests for Recommender and ArchitectureAdvisor."""

from __future__ import annotations

import pytest

from terrafinops.analysis.cost_calculator import CostCalculator
from terrafinops.analysis.pattern_matcher import PatternMatcher
from terrafinops.analysis.risk_detector import RiskDetector
from terrafinops.core.parser import TerraformPlan, TerraformResource
from terrafinops.optimization.architecture_alternatives import ArchitectureAdvisor
from terrafinops.optimization.recommender import Recommender


@pytest.fixture
def recommender() -> Recommender:
    return Recommender()


@pytest.fixture
def advisor() -> ArchitectureAdvisor:
    return ArchitectureAdvisor()


class TestRecommender:
    def test_generates_recommendations_from_risk(
        self, recommender: Recommender, problematic_plan: TerraformPlan
    ) -> None:
        calc = CostCalculator()
        detector = RiskDetector()
        matcher = PatternMatcher()

        cost_estimate = calc.calculate(problematic_plan)
        risk_report = detector.analyze(problematic_plan)
        patterns = matcher.analyze(problematic_plan)

        recs = recommender.generate(
            problematic_plan, risk_report, cost_estimate, patterns
        )

        assert len(recs.recommendations) > 0

    def test_p0_recommendations_for_critical_findings(
        self, recommender: Recommender, problematic_plan: TerraformPlan
    ) -> None:
        calc = CostCalculator()
        detector = RiskDetector()

        cost_estimate = calc.calculate(problematic_plan)
        risk_report = detector.analyze(problematic_plan)

        recs = recommender.generate(problematic_plan, risk_report, cost_estimate)
        p0_recs = recs.by_priority.get("P0", [])
        # Problematic plan has critical findings (public RDS, no backup)
        assert len(p0_recs) > 0

    def test_recommendation_ids_are_unique(
        self, recommender: Recommender, prod_plan: TerraformPlan
    ) -> None:
        calc = CostCalculator()
        detector = RiskDetector()

        cost_estimate = calc.calculate(prod_plan)
        risk_report = detector.analyze(prod_plan)
        recs = recommender.generate(prod_plan, risk_report, cost_estimate)

        ids = [r.id for r in recs.recommendations]
        assert len(ids) == len(set(ids)), "Duplicate recommendation IDs found"

    def test_sorted_by_roi(
        self, recommender: Recommender, problematic_plan: TerraformPlan
    ) -> None:
        calc = CostCalculator()
        detector = RiskDetector()
        cost_estimate = calc.calculate(problematic_plan)
        risk_report = detector.analyze(problematic_plan)

        recs = recommender.generate(problematic_plan, risk_report, cost_estimate)
        sorted_recs = recs.sorted_by_roi()

        # ROI should be non-increasing (descending order)
        for i in range(len(sorted_recs) - 1):
            assert sorted_recs[i].roi_score >= sorted_recs[i + 1].roi_score

    def test_savings_plan_recommendation_for_high_compute(
        self, recommender: Recommender
    ) -> None:
        """Savings plan should be recommended when compute > $200/month."""
        plan = TerraformPlan()
        # Add enough EC2 to exceed $200/month compute
        for i in range(5):
            plan.resources.append(
                TerraformResource(
                    resource_type="aws_instance",
                    resource_name=f"worker_{i}",
                    config={
                        "instance_type": "m5.xlarge",
                        "ami": "ami-12345678",
                        "tags": {"Environment": "production"},
                    },
                )
            )

        calc = CostCalculator()
        detector = RiskDetector()
        cost_estimate = calc.calculate(plan)
        risk_report = detector.analyze(plan)

        recs = recommender.generate(plan, risk_report, cost_estimate)
        # Should include savings plan recommendation
        sp_recs = [r for r in recs.recommendations if "Savings Plan" in r.title]
        assert len(sp_recs) > 0

    def test_report_summary(
        self, recommender: Recommender, simple_plan: TerraformPlan
    ) -> None:
        calc = CostCalculator()
        detector = RiskDetector()
        cost_estimate = calc.calculate(simple_plan)
        risk_report = detector.analyze(simple_plan)

        recs = recommender.generate(simple_plan, risk_report, cost_estimate)
        summary = recs.summary()

        assert "total_recommendations" in summary
        assert "total_monthly_savings_usd" in summary
        assert "total_annual_savings_usd" in summary
        assert summary["total_annual_savings_usd"] == round(
            summary["total_monthly_savings_usd"] * 12, 2
        )


class TestArchitectureAdvisor:
    def test_no_alternatives_for_empty_plan(self, advisor: ArchitectureAdvisor) -> None:
        plan = TerraformPlan()
        alternatives = advisor.suggest_alternatives(plan)
        assert len(alternatives) == 0

    def test_ec2_alb_alternative_suggested(self, advisor: ArchitectureAdvisor) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                "aws_instance",
                "web",
                {"instance_type": "t3.small", "tags": {"Environment": "dev"}},
            )
        )
        plan.resources.append(
            TerraformResource(
                "aws_lb",
                "main",
                {"load_balancer_type": "application", "tags": {}},
            )
        )

        alternatives = advisor.suggest_alternatives(plan)
        ec2_alb_alts = [a for a in alternatives if a.id == "ALT-001"]
        assert len(ec2_alb_alts) == 1

    def test_multi_nat_gateway_alternative(self, advisor: ArchitectureAdvisor) -> None:
        plan = TerraformPlan()
        for i in range(3):
            plan.resources.append(
                TerraformResource(
                    "aws_nat_gateway",
                    f"nat_{i}",
                    {"connectivity_type": "public"},
                )
            )

        alternatives = advisor.suggest_alternatives(plan)
        nat_alts = [a for a in alternatives if a.id == "ALT-005"]
        assert len(nat_alts) == 1
        assert nat_alts[0].estimated_monthly_savings_usd > 0

    def test_rds_to_aurora_serverless(self, advisor: ArchitectureAdvisor) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                "aws_db_instance",
                "main_db",
                {
                    "instance_class": "db.m5.large",
                    "engine": "postgres",
                    "tags": {"Environment": "staging"},
                },
            )
        )

        alternatives = advisor.suggest_alternatives(plan)
        aurora_alts = [a for a in alternatives if a.id == "ALT-002"]
        assert len(aurora_alts) == 1

    def test_ecs_fargate_alternative(self, advisor: ArchitectureAdvisor) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource(
                "aws_ecs_service",
                "app",
                {"launch_type": "EC2", "desired_count": 3, "tags": {}},
            )
        )

        alternatives = advisor.suggest_alternatives(plan)
        fargate_alts = [a for a in alternatives if a.id == "ALT-004"]
        assert len(fargate_alts) == 1
        assert fargate_alts[0].terraform_example is not None


class TestPatternMatcher:
    def test_score_empty_plan(self) -> None:
        matcher = PatternMatcher()
        plan = TerraformPlan()
        score = matcher.score_architecture(plan)
        assert "overall_score" in score
        assert "grade" in score
        assert score["grade"] in ("A", "B", "C", "D", "F")

    def test_score_improves_with_asg(self) -> None:
        matcher = PatternMatcher()

        plan_no_asg = TerraformPlan()
        plan_no_asg.resources.append(
            TerraformResource("aws_instance", "web", {"instance_type": "t3.micro"})
        )

        plan_with_asg = TerraformPlan()
        plan_with_asg.resources.append(
            TerraformResource("aws_instance", "web", {"instance_type": "t3.micro"})
        )
        plan_with_asg.resources.append(
            TerraformResource(
                "aws_autoscaling_group", "asg", {"min_size": 1, "max_size": 4}
            )
        )

        score_no_asg = matcher.score_architecture(plan_no_asg)["scores"]["elasticity"]
        score_with_asg = matcher.score_architecture(plan_with_asg)["scores"][
            "elasticity"
        ]
        assert score_with_asg > score_no_asg
