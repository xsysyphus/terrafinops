"""FastAPI server for TerraFinOps Intelligence REST API."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from terrafinops import __version__
from terrafinops.analysis.carbon import CarbonFootprintEstimator
from terrafinops.analysis.cost_calculator import CostCalculator
from terrafinops.analysis.pattern_matcher import PatternMatcher
from terrafinops.analysis.risk_detector import RiskDetector
from terrafinops.analysis.simulation import CostSimulator, SimulationScenario
from terrafinops.core.parser import TerraformParser
from terrafinops.optimization.budget_guardrails import BudgetGuardrailGenerator
from terrafinops.optimization.recommender import Recommender
from terrafinops.policy.opa_integration import PolicyEngine
from terrafinops.utils.metrics import get_metrics_output, record_analysis

app = FastAPI(
    title="TerraFinOps Intelligence API",
    description="AI-Powered Terraform Cost Governance Engine",
    version=__version__,
    docs_url="/docs",
    redoc_url="/redoc",
)

_CORS_ORIGINS = os.environ.get("TFI_CORS_ORIGINS", "*").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,  # nosemgrep: python.fastapi.security.wildcard-cors
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


# ──────────────────────────────────────────────────────────────────────────── #
# Pydantic models                                                              #
# ──────────────────────────────────────────────────────────────────────────── #


class AnalysisRequest(BaseModel):
    terraform_hcl: str
    region: str = "us-east-1"
    required_tags: list[str] = ["Environment", "Project", "Owner"]
    include_carbon: bool = False
    compare_actuals: bool = False
    aws_credentials: dict[str, str] | None = (
        None  # {aws_access_key_id, aws_secret_access_key, region?, aws_session_token?}
    )


class FilesAnalysisRequest(BaseModel):
    """Accepts multiple .tf file contents parsed individually then merged."""

    files: list[str]  # each item is the raw HCL content of one .tf file
    filenames: list[str] = []  # optional: original filenames for logging
    region: str = "us-east-1"
    required_tags: list[str] = ["Environment", "Project", "Owner"]
    include_carbon: bool = False
    compare_actuals: bool = False
    aws_credentials: dict[str, str] | None = None


class AnalysisResponse(BaseModel):
    resource_count: int
    total_monthly_cost_usd: float
    total_annual_cost_usd: float
    risk_score: int
    risk_findings_count: int
    critical_findings: int
    recommendations_count: int
    estimated_monthly_savings_usd: float
    architecture_score: dict[str, Any]
    policy_passed: bool
    findings: list[dict[str, Any]] = []
    recommendations: list[dict[str, Any]] = []
    carbon_kg_co2_per_month: float | None = None
    actual_spend_usd: float | None = None
    spend_accuracy_rating: str | None = None
    spend_by_account: list[
        dict[str, Any]
    ] = []  # [{id, name, cost}] from management account
    cost_by_category: dict[str, float] = {}


class SimulationRequest(BaseModel):
    terraform_hcl: str
    region: str = "us-east-1"
    scenario: str | None = None  # None = run all scenarios


class BudgetGuardrailRequest(BaseModel):
    terraform_hcl: str
    monthly_budget_usd: float
    alert_threshold_pct: float = 0.80
    email: str = "alerts@company.com"
    project_name: str = "terraform-project"
    region: str = "us-east-1"


# ──────────────────────────────────────────────────────────────────────────── #
# Utility                                                                       #
# ──────────────────────────────────────────────────────────────────────────── #


def _parse_hcl_to_plan(hcl_content: str) -> Any:
    """Write HCL to temp file and parse it."""
    parser = TerraformParser()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".tf", delete=False) as f:
        f.write(hcl_content)
        tmp_path = f.name
    try:
        return parser.parse_file(tmp_path)
    except Exception as e:
        raise HTTPException(
            status_code=400, detail=f"Failed to parse Terraform: {e}"
        ) from e


def _serialize_findings(risk_report: Any) -> list[dict[str, Any]]:
    return [
        {
            "level": f.level.value,
            "rule_id": f.rule_id,
            "resource_id": f.resource_id,
            "description": f.description,
            "recommendation": f.recommendation,
            "estimated_monthly_waste_usd": round(f.estimated_monthly_waste_usd, 2),
            "category": f.category.value
            if hasattr(f.category, "value")
            else str(f.category),
        }
        for f in risk_report.findings
    ]


def _serialize_recommendations(recs: Any) -> list[dict[str, Any]]:
    return [
        {
            "priority": r.priority.value,
            "title": r.title,
            "description": r.description,
            "estimated_monthly_savings_usd": round(r.estimated_monthly_savings_usd, 2),
            "category": r.category if isinstance(r.category, str) else str(r.category),
        }
        for r in recs.recommendations
    ]


def _parse_files_to_plan(files: list[str], filenames: list[str]) -> Any:
    """Parse each .tf file individually and merge into a single TerraformPlan.

    Parsing separately avoids conflicts from duplicate variable/resource names
    across different Terraform modules when files are uploaded together.
    """
    from terrafinops.core.parser import TerraformPlan

    parser = TerraformParser()
    merged = TerraformPlan()
    seen_resource_ids: set[str] = set()
    parsed_ok = 0

    for i, content in enumerate(files):
        filename = filenames[i] if i < len(filenames) else f"file_{i}.tf"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tf", delete=False) as f:
            f.write(content)
            tmp_path = f.name
        try:
            plan = parser.parse_file(tmp_path)
            for resource in plan.resources:
                # Deduplicate: same resource_type + resource_name across module copies
                rid = resource.id
                if rid not in seen_resource_ids:
                    seen_resource_ids.add(rid)
                    merged.resources.append(resource)
            merged.source_files.append(filename)
            parsed_ok += 1
        except Exception:
            # Skip files that fail to parse (provider-only, syntax errors, etc.)
            pass
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    return merged


# ──────────────────────────────────────────────────────────────────────────── #
# Endpoints                                                                     #
# ──────────────────────────────────────────────────────────────────────────── #


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy", "version": __version__}


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus-compatible metrics endpoint."""
    content, content_type = get_metrics_output()
    return Response(content=content, media_type=content_type)


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_terraform(request: AnalysisRequest) -> AnalysisResponse:
    """Analyze Terraform HCL content and return cost/risk summary."""
    plan = _parse_hcl_to_plan(request.terraform_hcl)

    calc = CostCalculator(region=request.region)
    cost_estimate = calc.calculate(plan)

    detector = RiskDetector(required_tags=set(request.required_tags))
    risk_report = detector.analyze(plan)

    matcher = PatternMatcher()
    patterns = matcher.analyze(plan)
    arch_score = matcher.score_architecture(plan)

    recommender = Recommender()
    recs = recommender.generate(plan, risk_report, cost_estimate, patterns)

    policy_engine = PolicyEngine()
    policy_result = policy_engine.evaluate(plan)

    # Record prometheus metrics
    record_analysis(cost_estimate, risk_report, recs, region=request.region)

    carbon_kg: float | None = None
    if request.include_carbon:
        estimator = CarbonFootprintEstimator()
        carbon_report = estimator.estimate(plan, region=request.region)
        carbon_kg = carbon_report.total_kg_co2_per_month

    actual_spend_usd: float | None = None
    spend_accuracy_rating: str | None = None
    spend_by_account: list[dict] = []
    if request.compare_actuals:
        from terrafinops.integrations.cost_explorer import CostExplorerClient

        creds = request.aws_credentials or {}
        ce_client = CostExplorerClient(
            region=creds.get("region", request.region),
            aws_access_key_id=creds.get("aws_access_key_id"),
            aws_secret_access_key=creds.get("aws_secret_access_key"),
            aws_session_token=creds.get("aws_session_token"),
        )
        account_spend = ce_client.get_spend_by_account_and_service()
        if account_spend.by_account:
            actual_spend_usd = round(account_spend.total_cost_usd, 2)
            spend_by_account = sorted(
                [
                    {
                        "id": aid,
                        "name": account_spend.account_names.get(aid, aid),
                        "cost": cost,
                        "services": sorted(
                            [
                                {"name": svc, "cost": svc_cost}
                                for svc, svc_cost in account_spend.by_account_service.get(
                                    aid, {}
                                ).items()
                            ],
                            key=lambda s: s["cost"],
                            reverse=True,
                        ),
                    }
                    for aid, cost in account_spend.by_account.items()
                ],
                key=lambda x: x["cost"],
                reverse=True,
            )
            comparison = ce_client.compare_with_estimate(
                cost_estimate, actual=account_spend
            )
        else:
            comparison = ce_client.compare_with_estimate(cost_estimate)
            actual_spend_usd = round(comparison.actual_monthly_usd, 2)
        spend_accuracy_rating = comparison.accuracy_rating

    return AnalysisResponse(
        resource_count=plan.resource_count,
        total_monthly_cost_usd=round(cost_estimate.total_monthly_usd, 2),
        total_annual_cost_usd=round(cost_estimate.total_annual_usd, 2),
        risk_score=risk_report.total_score,
        risk_findings_count=len(risk_report.findings),
        critical_findings=risk_report.critical_count,
        recommendations_count=len(recs.recommendations),
        estimated_monthly_savings_usd=round(
            recs.total_estimated_monthly_savings_usd, 2
        ),
        architecture_score=arch_score,
        policy_passed=policy_result.passed,
        findings=_serialize_findings(risk_report),
        recommendations=_serialize_recommendations(recs),
        carbon_kg_co2_per_month=carbon_kg,
        actual_spend_usd=actual_spend_usd,
        spend_accuracy_rating=spend_accuracy_rating,
        spend_by_account=spend_by_account,
        cost_by_category={k: round(v, 2) for k, v in cost_estimate.by_category.items()},
    )


@app.post("/analyze/files", response_model=AnalysisResponse)
async def analyze_files(request: FilesAnalysisRequest) -> AnalysisResponse:
    """Analyze multiple .tf files uploaded from the browser.

    Each file is parsed individually then merged, avoiding conflicts
    from duplicate variable/resource names across Terraform modules.
    """
    if not request.files:
        raise HTTPException(status_code=400, detail="No files provided.")

    plan = _parse_files_to_plan(request.files, request.filenames)

    calc = CostCalculator(region=request.region)
    cost_estimate = calc.calculate(plan)

    detector = RiskDetector(required_tags=set(request.required_tags))
    risk_report = detector.analyze(plan)

    matcher = PatternMatcher()
    patterns = matcher.analyze(plan)
    arch_score = matcher.score_architecture(plan)

    recommender = Recommender()
    recs = recommender.generate(plan, risk_report, cost_estimate, patterns)

    policy_engine = PolicyEngine()
    policy_result = policy_engine.evaluate(plan)

    record_analysis(cost_estimate, risk_report, recs, region=request.region)

    carbon_kg: float | None = None
    if request.include_carbon:
        estimator = CarbonFootprintEstimator()
        carbon_report = estimator.estimate(plan, region=request.region)
        carbon_kg = carbon_report.total_kg_co2_per_month

    actual_spend_usd: float | None = None
    spend_accuracy_rating: str | None = None
    spend_by_account: list[dict] = []
    if request.compare_actuals:
        from terrafinops.integrations.cost_explorer import CostExplorerClient

        creds = request.aws_credentials or {}
        ce_client = CostExplorerClient(
            region=creds.get("region", request.region),
            aws_access_key_id=creds.get("aws_access_key_id"),
            aws_secret_access_key=creds.get("aws_secret_access_key"),
            aws_session_token=creds.get("aws_session_token"),
        )
        account_spend = ce_client.get_spend_by_account_and_service()
        if account_spend.by_account:
            actual_spend_usd = round(account_spend.total_cost_usd, 2)
            spend_by_account = sorted(
                [
                    {
                        "id": aid,
                        "name": account_spend.account_names.get(aid, aid),
                        "cost": cost,
                        "services": sorted(
                            [
                                {"name": svc, "cost": svc_cost}
                                for svc, svc_cost in account_spend.by_account_service.get(
                                    aid, {}
                                ).items()
                            ],
                            key=lambda s: s["cost"],
                            reverse=True,
                        ),
                    }
                    for aid, cost in account_spend.by_account.items()
                ],
                key=lambda x: x["cost"],
                reverse=True,
            )
            comparison = ce_client.compare_with_estimate(
                cost_estimate, actual=account_spend
            )
        else:
            comparison = ce_client.compare_with_estimate(cost_estimate)
            actual_spend_usd = round(comparison.actual_monthly_usd, 2)
        spend_accuracy_rating = comparison.accuracy_rating

    return AnalysisResponse(
        resource_count=plan.resource_count,
        total_monthly_cost_usd=round(cost_estimate.total_monthly_usd, 2),
        total_annual_cost_usd=round(cost_estimate.total_annual_usd, 2),
        risk_score=risk_report.total_score,
        risk_findings_count=len(risk_report.findings),
        critical_findings=risk_report.critical_count,
        recommendations_count=len(recs.recommendations),
        estimated_monthly_savings_usd=round(
            recs.total_estimated_monthly_savings_usd, 2
        ),
        architecture_score=arch_score,
        policy_passed=policy_result.passed,
        findings=_serialize_findings(risk_report),
        recommendations=_serialize_recommendations(recs),
        carbon_kg_co2_per_month=carbon_kg,
        actual_spend_usd=actual_spend_usd,
        spend_accuracy_rating=spend_accuracy_rating,
        spend_by_account=spend_by_account,
        cost_by_category={k: round(v, 2) for k, v in cost_estimate.by_category.items()},
    )


@app.post("/analyze/plan-json")
async def analyze_plan_json(
    file: UploadFile = File(...), region: str = "us-east-1"
) -> dict[str, Any]:
    """Analyze a terraform plan JSON file (terraform show -json tfplan)."""
    content = await file.read()

    try:
        plan_data = json.loads(content)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}") from e

    parser = TerraformParser()
    plan = parser.parse_plan_json(plan_data)

    calc = CostCalculator(region=region)
    cost = calc.calculate(plan)

    detector = RiskDetector()
    risks = detector.analyze(plan)

    return {
        "resources": plan.resource_count,
        "monthly_cost_usd": round(cost.total_monthly_usd, 2),
        "risk_score": risks.total_score,
        "findings": risks.summary(),
    }


@app.post("/simulate")
async def simulate(request: SimulationRequest) -> dict[str, Any]:
    """Run what-if cost simulation scenarios."""
    plan = _parse_hcl_to_plan(request.terraform_hcl)

    calc = CostCalculator(region=request.region)
    simulator = CostSimulator(calculator=calc)

    if request.scenario:
        try:
            scenario_enum = SimulationScenario(request.scenario)
        except ValueError as e:
            valid = [s.value for s in SimulationScenario]
            raise HTTPException(
                status_code=400,
                detail=f"Invalid scenario '{request.scenario}'. Valid: {valid}",
            ) from e
        result = simulator.simulate(plan, scenario_enum)
        return {
            "baseline_monthly_usd": result.baseline_monthly_usd,
            "scenario": result.scenario.value,
            "scenario_name": result.scenario_name,
            "projected_monthly_usd": result.projected_monthly_usd,
            "delta_usd": result.delta_usd,
            "delta_pct": result.delta_pct,
            "annual_savings_usd": result.annual_savings_usd,
            "affected_resources": result.affected_resources,
            "assumptions": result.assumptions,
            "effort": result.implementation_effort,
        }
    else:
        report = simulator.simulate_all(plan)
        return {
            "baseline_monthly_usd": report.baseline_monthly_usd,
            "total_potential_savings_usd": report.total_potential_savings_usd,
            "scenarios": [
                {
                    "scenario": r.scenario.value,
                    "scenario_name": r.scenario_name,
                    "delta_usd": r.delta_usd,
                    "delta_pct": r.delta_pct,
                    "annual_savings_usd": r.annual_savings_usd,
                    "effort": r.implementation_effort,
                    "is_saving": r.is_saving,
                }
                for r in report.results
            ],
        }


@app.post("/guardrails")
async def generate_guardrails(request: BudgetGuardrailRequest) -> dict[str, Any]:
    """Generate Terraform budget guardrails + OPA policies."""
    plan = _parse_hcl_to_plan(request.terraform_hcl)

    calc = CostCalculator(region=request.region)
    estimate = calc.calculate(plan)

    generator = BudgetGuardrailGenerator()
    guardrail = generator.generate(
        estimate=estimate,
        monthly_budget_usd=request.monthly_budget_usd,
        alert_threshold_pct=request.alert_threshold_pct,
        email=request.email,
        project_name=request.project_name,
    )

    category_guardrails = generator.generate_by_category(estimate, email=request.email)

    return {
        "current_estimate_usd": round(estimate.total_monthly_usd, 2),
        "budget_usd": guardrail.monthly_limit_usd,
        "overall_guardrail": {
            "name": guardrail.name,
            "terraform_budget_hcl": guardrail.terraform_budget_hcl,
            "terraform_alarm_hcl": guardrail.terraform_alarm_hcl,
            "opa_policy": guardrail.opa_policy,
        },
        "category_guardrails": [
            {
                "name": g.name,
                "monthly_limit_usd": g.monthly_limit_usd,
                "terraform_hcl": g.terraform_budget_hcl,
            }
            for g in category_guardrails
        ],
    }


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    """Serve the web dashboard."""
    from terrafinops.api.routes.dashboard import render_dashboard

    return render_dashboard()


def start_server(host: str = "0.0.0.0", port: int = 8080) -> None:  # nosec B104
    """Start the API server."""
    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
