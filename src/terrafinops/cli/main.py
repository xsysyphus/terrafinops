"""TerraFinOps Intelligence CLI.

Usage:
    tfi analyze --path ./terraform --provider aws
    tfi analyze --path ./terraform --carbon
    tfi simulate --path ./terraform
    tfi analyze --plan-json tfplan.json --output report.json
    tfi report --input report.json --format table
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from terrafinops import __version__
from terrafinops.analysis.cost_calculator import CostCalculator
from terrafinops.analysis.pattern_matcher import PatternMatcher
from terrafinops.analysis.risk_detector import RiskDetector
from terrafinops.cli.output_formatters import (
    LEVEL_COLORS,
    console,
    print_architecture_alternatives,
    print_banner,
    print_carbon_report,
    print_cost_summary,
    print_json_output,
    print_policy_results,
    print_recommendations,
    print_risk_summary,
    print_simulation_report,
)
from terrafinops.core.graph import DependencyGraph
from terrafinops.core.parser import TerraformParser
from terrafinops.optimization.architecture_alternatives import ArchitectureAdvisor
from terrafinops.optimization.recommender import Recommender
from terrafinops.policy.opa_integration import PolicyEngine
from terrafinops.utils.logging import configure_logging

err_console = Console(stderr=True)


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="tfi")
@click.option("--debug", is_flag=True, help="Enable debug logging")
@click.option("--json-logs", is_flag=True, help="Output logs as JSON")
@click.pass_context
def cli(ctx: click.Context, debug: bool, json_logs: bool) -> None:
    """TerraFinOps Intelligence — AI-Powered Terraform Cost Governance Engine.

    Analyze your Terraform infrastructure for costs, risks, and optimization
    opportunities before deploying to the cloud.

    \b
    Examples:
        tfi analyze --path ./terraform
        tfi analyze --path ./terraform --carbon
        tfi simulate --path ./terraform
        tfi analyze --plan-json tfplan.json --output report.json
        tfi check --path ./terraform --fail-on CRITICAL
    """
    ctx.ensure_object(dict)
    configure_logging(level="DEBUG" if debug else "INFO", json_output=json_logs)
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@cli.command()
@click.option(
    "--path",
    "-p",
    type=click.Path(exists=True, file_okay=False, dir_okay=True),
    help="Path to Terraform directory",
)
@click.option(
    "--plan-json",
    type=click.Path(exists=True, dir_okay=False),
    help="Path to terraform plan JSON (terraform show -json tfplan)",
)
@click.option(
    "--provider",
    default="aws",
    type=click.Choice(["aws", "azure", "gcp"]),
    show_default=True,
    help="Cloud provider",
)
@click.option(
    "--region",
    default="us-east-1",
    show_default=True,
    help="Cloud region for pricing lookup",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output file path (JSON format)",
)
@click.option(
    "--format",
    "-f",
    "output_format",
    default="table",
    type=click.Choice(["table", "json", "summary"]),
    show_default=True,
    help="Output format",
)
@click.option(
    "--required-tags",
    multiple=True,
    default=["Environment", "Project", "Owner"],
    show_default=True,
    help="Required tag keys for compliance",
)
@click.option(
    "--no-policy",
    is_flag=True,
    help="Skip policy enforcement checks",
)
@click.option(
    "--no-alternatives",
    is_flag=True,
    help="Skip architecture alternatives analysis",
)
@click.option(
    "--carbon",
    is_flag=True,
    help="Include carbon footprint estimation",
)
@click.option(
    "--compare-actuals",
    is_flag=True,
    default=False,
    help="Compare cost estimate with AWS Cost Explorer actuals (requires AWS credentials)",
)
@click.option(
    "--state",
    "state_file",
    default=None,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to terraform.tfstate for drift analysis",
)
@click.option(
    "--slack-webhook",
    default=None,
    envvar="TFI_SLACK_WEBHOOK",
    help="Slack webhook URL for analysis notifications",
)
@click.pass_context
def analyze(
    ctx: click.Context,
    path: str | None,
    plan_json: str | None,
    provider: str,
    region: str,
    output: str | None,
    output_format: str,
    required_tags: tuple[str, ...],
    no_policy: bool,
    no_alternatives: bool,
    carbon: bool,
    compare_actuals: bool,
    state_file: str | None,
    slack_webhook: str | None,
) -> None:
    """Analyze Terraform code for costs, risks, and optimization opportunities.

    \b
    Examples:
        tfi analyze --path ./terraform --region us-east-1
        tfi analyze --path ./terraform --carbon
        tfi analyze --plan-json tfplan.json --format json --output report.json
        tfi analyze --path ./terraform --required-tags Environment Project Team
    """
    if not path and not plan_json:
        err_console.print("[red]Error:[/red] Provide --path or --plan-json")
        sys.exit(1)

    if output_format == "table":
        print_banner()

    start_time = time.monotonic()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        # 1. Parse Terraform
        task = progress.add_task("Parsing Terraform files...", total=None)
        parser = TerraformParser()
        if plan_json:
            plan = parser.parse_plan_json(Path(plan_json))
        else:
            plan = parser.parse_directory(Path(path))  # type: ignore[arg-type]
        progress.update(task, description=f"✅ Parsed {plan.resource_count} resources")

        # 2. Build dependency graph
        task2 = progress.add_task("Building dependency graph...", total=None)
        graph = DependencyGraph.from_plan(plan)
        progress.update(task2, description="✅ Dependency graph built")

        # 3. Cost estimation
        task3 = progress.add_task("Calculating costs...", total=None)
        calc = CostCalculator(region=region)
        cost_estimate = calc.calculate(plan)
        progress.update(
            task3,
            description=f"✅ Cost estimated: ${cost_estimate.total_monthly_usd:,.2f}/month",
        )

        # 4. Risk detection
        task4 = progress.add_task("Detecting risks...", total=None)
        detector = RiskDetector(required_tags=set(required_tags))
        risk_report = detector.analyze(plan)
        progress.update(
            task4,
            description=f"✅ Risk analysis: {len(risk_report.findings)} findings",
        )

        # 5. Pattern matching (includes ML)
        task5 = progress.add_task("Analyzing patterns (ML)...", total=None)
        matcher = PatternMatcher()
        patterns = matcher.analyze(plan)
        arch_score = matcher.score_architecture(plan)
        progress.update(
            task5, description=f"✅ Pattern analysis: {len(patterns)} patterns"
        )

        # 6. Recommendations
        task6 = progress.add_task("Generating recommendations...", total=None)
        recommender = Recommender()
        recommendations = recommender.generate(
            plan, risk_report, cost_estimate, patterns
        )
        progress.update(
            task6,
            description=f"✅ {len(recommendations.recommendations)} recommendations generated",
        )

        # 7. Architecture alternatives
        alternatives = []
        if not no_alternatives:
            task7 = progress.add_task(
                "Evaluating architecture alternatives...", total=None
            )
            advisor = ArchitectureAdvisor()
            alternatives = advisor.suggest_alternatives(plan)
            progress.update(
                task7, description=f"✅ {len(alternatives)} alternatives found"
            )

        # 8. Policy enforcement
        policy_result = None
        if not no_policy:
            task8 = progress.add_task("Evaluating policies...", total=None)
            policy_engine = PolicyEngine()
            policy_result = policy_engine.evaluate(plan)
            progress.update(task8, description="✅ Policy evaluation complete")

        # 9. Carbon footprint (optional)
        carbon_report = None
        if carbon:
            task9 = progress.add_task("Estimating carbon footprint...", total=None)
            from terrafinops.analysis.carbon import CarbonFootprintEstimator

            estimator = CarbonFootprintEstimator()
            carbon_report = estimator.estimate(plan, region=region)
            progress.update(
                task9,
                description=f"✅ Carbon: {carbon_report.total_kg_co2_per_month:.2f} kg CO₂/month",
            )

        # 10. AWS Cost Explorer comparison (optional)
        spend_comparison = None
        if compare_actuals:
            task10 = progress.add_task(
                "Fetching AWS Cost Explorer actuals...", total=None
            )
            from terrafinops.integrations.cost_explorer import CostExplorerClient

            ce_client = CostExplorerClient(region=region)
            spend_comparison = ce_client.compare_with_estimate(cost_estimate)
            progress.update(task10, description="✅ AWS actuals fetched")

        # 11. Terraform state drift analysis (optional)
        drift_report = None
        if state_file:
            task11 = progress.add_task("Analyzing state drift...", total=None)
            from terrafinops.core.state_parser import StateAnalyzer, StateParser

            state = StateParser().parse_file(Path(state_file))
            drift_report = StateAnalyzer().compare(plan, state)
            drift_label = "drift detected" if drift_report.has_drift else "no drift"
            progress.update(task11, description=f"✅ State analysis: {drift_label}")

    elapsed = time.monotonic() - start_time

    # Build full report
    report_data = _build_report(
        plan=plan,
        graph=graph,
        cost_estimate=cost_estimate,
        risk_report=risk_report,
        recommendations=recommendations,
        alternatives=alternatives,
        policy_result=policy_result,
        arch_score=arch_score,
        elapsed=elapsed,
        region=region,
        carbon_report=carbon_report,
    )

    # Output
    if output_format == "json" or output:
        json_data = _serialize_report(report_data)
        if output_format == "json" and not output:
            print_json_output(json_data)
        if output:
            with open(output, "w") as f:
                json.dump(json_data, f, indent=2, default=str)
            console.print(f"\n[green]✅ Report saved to:[/green] {output}")

    if output_format in ("table", "summary"):
        print_cost_summary(cost_estimate)
        print_risk_summary(risk_report)
        print_recommendations(recommendations)
        if not no_alternatives:
            print_architecture_alternatives(alternatives)
        if policy_result and not no_policy:
            print_policy_results(policy_result)
        if carbon_report:
            print_carbon_report(carbon_report)

        if spend_comparison:
            console.print("\n[bold cyan]AWS Cost Explorer Comparison[/bold cyan]")
            color = "green" if spend_comparison.overestimated else "red"
            console.print(
                f"  Estimated: [cyan]${spend_comparison.estimated_monthly_usd:,.2f}[/cyan] | "
                f"Actual: [cyan]${spend_comparison.actual_monthly_usd:,.2f}[/cyan] | "
                f"Delta: [{color}]{spend_comparison.delta_usd:+,.2f} ({spend_comparison.delta_pct:+.1f}%)[/{color}] | "
                f"Accuracy: [bold]{spend_comparison.accuracy_rating}[/bold]"
            )

        if drift_report:
            console.print("\n[bold cyan]Terraform State Drift[/bold cyan]")
            if drift_report.has_drift:
                console.print(
                    f"  [yellow]⚠ Drift detected[/yellow] — "
                    f"{len(drift_report.plan_only)} to create, "
                    f"{len(drift_report.state_only)} orphaned, "
                    f"{len(drift_report.common)} in sync"
                )
                for r in drift_report.plan_only:
                    console.print(f"    [green]+[/green] {r}")
                for r in drift_report.state_only:
                    console.print(f"    [red]-[/red] {r} (orphaned)")
            else:
                console.print("  [green]✅ No drift — plan matches state[/green]")

        console.print(
            f"\n[dim]Analysis completed in {elapsed:.2f}s | "
            f"Architecture Score: {arch_score['overall_score']}/100 ({arch_score['grade']}) | "
            f"TerraFinOps Intelligence v{__version__}[/dim]"
        )

    # Slack notification (optional)
    if slack_webhook:
        from terrafinops.integrations.slack import SlackNotifier

        notifier = SlackNotifier(slack_webhook)
        notifier.send_analysis_summary(cost_estimate, risk_report, recommendations)

    # Exit with non-zero if critical issues found
    if risk_report.critical_count > 0:
        sys.exit(2)
    if policy_result and not policy_result.passed:
        sys.exit(3)


@cli.command()
@click.option("--path", "-p", required=True, type=click.Path(exists=True))
@click.option(
    "--fail-on",
    default="CRITICAL",
    type=click.Choice(["CRITICAL", "HIGH", "MEDIUM", "LOW"]),
    show_default=True,
    help="Exit with failure if findings >= this level",
)
@click.option(
    "--required-tags",
    multiple=True,
    default=["Environment", "Project", "Owner"],
)
def check(path: str, fail_on: str, required_tags: tuple[str, ...]) -> None:
    """Run CI/CD check — exits non-zero if issues found above threshold.

    Designed for GitHub Actions, GitLab CI integration:

    \b
        tfi check --path ./terraform --fail-on HIGH
    """
    from terrafinops.analysis.risk_detector import RiskLevel

    console.print(f"[cyan]TFI Check[/cyan] — analyzing {path}")

    parser = TerraformParser()
    plan = parser.parse_directory(Path(path))
    detector = RiskDetector(required_tags=set(required_tags))
    risk_report = detector.analyze(plan)

    level_order = [RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM, RiskLevel.LOW]
    threshold_idx = next(
        (i for i, lvl in enumerate(level_order) if lvl.value == fail_on), 0
    )
    threshold_levels = {lvl.value for lvl in level_order[: threshold_idx + 1]}

    blocking = [f for f in risk_report.findings if f.level.value in threshold_levels]

    if blocking:
        console.print(
            f"\n[red]❌ FAILED[/red] — {len(blocking)} finding(s) at {fail_on} or above:\n"
        )
        for f in blocking:
            console.print(
                f"  [{LEVEL_COLORS.get(f.level, 'red')}]{f.level.value}[/] {f.rule_id} | {f.resource_id} — {f.title}"
            )
        sys.exit(1)
    else:
        console.print(f"[green]✅ PASSED[/green] — No findings at {fail_on} or above")


@cli.command()
@click.option(
    "--path",
    "-p",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True),
    help="Path to Terraform directory",
)
@click.option(
    "--region",
    default="us-east-1",
    show_default=True,
    help="Cloud region for pricing",
)
@click.option(
    "--scenario",
    type=click.Choice(
        [
            "traffic_growth_2x",
            "traffic_growth_3x",
            "migrate_graviton",
            "rightsize_all",
            "enable_savings_plans",
            "migrate_gp2_to_gp3",
            "spot_non_prod",
        ]
    ),
    help="Run a specific scenario (default: all)",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Save simulation results to JSON file",
)
def simulate(path: str, region: str, scenario: str | None, output: str | None) -> None:
    """Run what-if cost simulation scenarios.

    Simulate the cost impact of optimization changes without modifying Terraform.

    \b
    Examples:
        tfi simulate --path ./terraform
        tfi simulate --path ./terraform --scenario migrate_graviton
        tfi simulate --path ./terraform --output simulations.json
    """
    from terrafinops.analysis.simulation import CostSimulator, SimulationScenario

    print_banner()
    console.print("[cyan]What-If Cost Simulator[/cyan]\n")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        t = progress.add_task("Parsing Terraform...", total=None)
        parser = TerraformParser()
        plan = parser.parse_directory(Path(path))
        progress.update(t, description=f"✅ Parsed {plan.resource_count} resources")

        t2 = progress.add_task("Running simulations...", total=None)
        calc = CostCalculator(region=region)
        simulator = CostSimulator(calculator=calc)

        if scenario:
            result = simulator.simulate(plan, SimulationScenario(scenario))
            report = None
        else:
            report = simulator.simulate_all(plan)
            result = None
        progress.update(t2, description="✅ Simulations complete")

    if report:
        print_simulation_report(report)
        if output:
            data = {
                "baseline_monthly_usd": report.baseline_monthly_usd,
                "scenarios": [
                    {
                        "scenario": r.scenario.value,
                        "scenario_name": r.scenario_name,
                        "baseline_monthly_usd": r.baseline_monthly_usd,
                        "projected_monthly_usd": r.projected_monthly_usd,
                        "delta_usd": r.delta_usd,
                        "delta_pct": r.delta_pct,
                        "annual_savings_usd": r.annual_savings_usd,
                        "affected_resources": r.affected_resources,
                        "assumptions": r.assumptions,
                        "effort": r.implementation_effort,
                    }
                    for r in report.results
                ],
            }
            with open(output, "w") as f:
                json.dump(data, f, indent=2)
            console.print(f"\n[green]✅ Saved to:[/green] {output}")
    elif result:
        from rich.table import Table

        t = Table(show_header=True, header_style="bold cyan")
        t.add_column("Field")
        t.add_column("Value")
        t.add_row("Scenario", result.scenario_name)
        t.add_row("Baseline", f"${result.baseline_monthly_usd:,.2f}/month")
        t.add_row("Projected", f"${result.projected_monthly_usd:,.2f}/month")
        delta_color = "green" if result.is_saving else "red"
        t.add_row(
            "Delta",
            f"[{delta_color}]{result.delta_usd:+,.2f} ({result.delta_pct:+.1f}%)[/{delta_color}]",
        )
        if result.is_saving:
            t.add_row(
                "Annual Savings", f"[green]${result.annual_savings_usd:,.2f}[/green]"
            )
        t.add_row("Effort", result.implementation_effort)
        console.print(t)
        console.print("\n[bold]Assumptions:[/bold]")
        for a in result.assumptions:
            console.print(f"  • {a}")


@cli.command()
@click.option("--input", "-i", required=True, type=click.Path(exists=True))
@click.option(
    "--format",
    "output_format",
    default="table",
    type=click.Choice(["table", "json", "markdown"]),
)
def report(input: str, output_format: str) -> None:
    """Display a previously generated analysis report."""
    with open(input) as f:
        data = json.load(f)
    console.print(
        f"[dim]Report generated: {data.get('metadata', {}).get('generated_at', 'unknown')}[/dim]"
    )
    console.print_json(json.dumps(data, indent=2))


def _build_report(
    plan: Any,
    graph: Any,
    cost_estimate: Any,
    risk_report: Any,
    recommendations: Any,
    alternatives: list[Any],
    policy_result: Any,
    arch_score: dict[str, Any],
    elapsed: float,
    region: str,
    carbon_report: Any = None,
) -> dict[str, Any]:
    """Build complete analysis report data structure."""
    import datetime

    report: dict[str, Any] = {
        "metadata": {
            "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
            "analysis_duration_seconds": round(elapsed, 3),
            "region": region,
            "tfi_version": __version__,
            "data_source": "static_analysis",
        },
        "summary": {
            "resources": plan.summary(),
            "cost": {
                "monthly_usd": cost_estimate.total_monthly_usd,
                "annual_usd": cost_estimate.total_annual_usd,
            },
            "risk": risk_report.summary(),
            "recommendations": recommendations.summary(),
            "architecture_score": arch_score,
            "policy_passed": policy_result.passed if policy_result else None,
        },
        "graph": graph.summary(),
    }

    if carbon_report is not None:
        report["carbon"] = {
            "total_kg_co2_per_month": carbon_report.total_kg_co2_per_month,
            "total_kg_co2_per_year": carbon_report.total_kg_co2_per_year,
            "equivalent_car_km_per_year": carbon_report.equivalent_car_km_per_year,
            "equivalent_flights_nyc_la": carbon_report.equivalent_flights_nyc_la,
            "region": carbon_report.region,
            "carbon_intensity_g_kwh": carbon_report.carbon_intensity_g_kwh,
        }

    return report


def _serialize_report(report: dict[str, Any]) -> dict[str, Any]:
    """Ensure report is JSON-serializable."""
    return json.loads(json.dumps(report, default=str))


if __name__ == "__main__":
    cli()
