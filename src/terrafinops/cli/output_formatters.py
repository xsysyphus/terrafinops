"""Rich output formatters for CLI display."""

from __future__ import annotations

from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from terrafinops.analysis.cost_calculator import CostEstimate
from terrafinops.analysis.risk_detector import RiskLevel, RiskReport
from terrafinops.optimization.architecture_alternatives import ArchitectureAlternative
from terrafinops.optimization.recommender import RecommendationReport
from terrafinops.policy.opa_integration import PolicyResult

console = Console()

LEVEL_COLORS = {
    RiskLevel.CRITICAL: "bold red",
    RiskLevel.HIGH: "red",
    RiskLevel.MEDIUM: "yellow",
    RiskLevel.LOW: "cyan",
    RiskLevel.INFO: "dim",
}

PRIORITY_COLORS = {
    "P0": "bold red",
    "P1": "red",
    "P2": "yellow",
    "P3": "cyan",
}


def print_banner() -> None:
    banner = Text()
    banner.append("TerraFinOps Intelligence", style="bold cyan")
    banner.append(" (TFI)", style="dim")
    banner.append("\n")
    banner.append(
        "From Infrastructure-as-Code to Cost-Intelligence-as-Code", style="italic dim"
    )
    console.print(Panel(banner, border_style="cyan", padding=(0, 2)))


def print_cost_summary(estimate: CostEstimate) -> None:
    console.print("\n[bold cyan]💰 Cost Estimate[/bold cyan]")

    # Summary panel
    summary_text = (
        f"[bold]Total Monthly:[/bold] [green]${estimate.total_monthly_usd:,.2f}[/green]\n"
        f"[bold]Total Annual:[/bold]  [green]${estimate.total_annual_usd:,.2f}[/green]\n"
        f"[bold]Region:[/bold]        {estimate.region}\n"
        f"[bold]Resources costed:[/bold] {len(estimate.resource_costs)} "
        f"([yellow]{len(estimate.uncosted_resources)} uncosted[/yellow])"
    )
    console.print(
        Panel(summary_text, title="Monthly Cost Summary", border_style="green")
    )

    # Resource breakdown table
    if estimate.resource_costs:
        table = Table(
            title="Top Cost Drivers",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Resource", style="cyan", no_wrap=True)
        table.add_column("Type", style="dim")
        table.add_column("Monthly (USD)", justify="right", style="green")
        table.add_column("Annual (USD)", justify="right")
        table.add_column("Confidence", justify="center")

        for rc in estimate.top_cost_drivers:
            confidence_style = {"high": "green", "medium": "yellow", "low": "red"}.get(
                rc.confidence, "dim"
            )

            table.add_row(
                rc.resource_name[:40],
                rc.resource_type.replace("aws_", "").replace("_", " ").title()[:25],
                f"${rc.monthly_cost_usd:,.2f}",
                f"${rc.annual_cost_usd:,.2f}",
                f"[{confidence_style}]{rc.confidence}[/{confidence_style}]",
            )

        console.print(table)

    # By category breakdown
    if estimate.by_category:
        cat_table = Table(title="Cost by Category", box=box.SIMPLE, show_header=True)
        cat_table.add_column("Category", style="cyan")
        cat_table.add_column("Monthly (USD)", justify="right", style="green")
        cat_table.add_column("% of Total", justify="right")

        total = estimate.total_monthly_usd or 1
        for cat, cost in sorted(estimate.by_category.items(), key=lambda x: -x[1]):
            pct = (cost / total) * 100
            cat_table.add_row(
                cat.replace("_", " ").title(),
                f"${cost:,.2f}",
                f"{pct:.1f}%",
            )
        console.print(cat_table)


def print_risk_summary(report: RiskReport) -> None:
    console.print("\n[bold red]⚠️  Risk Analysis[/bold red]")

    # Risk score panel
    score = report.total_score
    score_color = "green" if score < 30 else "yellow" if score < 60 else "red"
    score_bar = "█" * (score // 10) + "░" * (10 - score // 10)

    summary_text = (
        f"[bold]Risk Score:[/bold] [{score_color}]{score}/100[/{score_color}] {score_bar}\n"
        f"[bold]Total Findings:[/bold] {len(report.findings)}\n"
        f"[bold red]Critical:[/bold red] {report.critical_count}  "
        f"[red]High:[/red] {report.high_count}  "
        f"[yellow]Medium:[/yellow] {sum(1 for f in report.findings if f.level == RiskLevel.MEDIUM)}  "
        f"[cyan]Low:[/cyan] {sum(1 for f in report.findings if f.level == RiskLevel.LOW)}\n"
        f"[bold]Estimated Monthly Waste:[/bold] "
        f"[red]${report.estimated_monthly_waste_usd:,.2f}[/red]"
    )
    console.print(Panel(summary_text, title="Risk Overview", border_style="red"))

    # Findings table
    if report.findings:
        table = Table(
            title="Risk Findings",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold",
        )
        table.add_column("Level", width=10)
        table.add_column("Rule", width=12, style="dim")
        table.add_column("Resource", style="cyan")
        table.add_column("Issue", no_wrap=False)
        table.add_column("Waste/mo", justify="right")

        for finding in sorted(
            report.findings, key=lambda f: f.risk_score, reverse=True
        ):
            level_str = f"[{LEVEL_COLORS[finding.level]}]{finding.level.value}[/{LEVEL_COLORS[finding.level]}]"
            waste = (
                f"[red]${finding.estimated_monthly_waste_usd:.0f}[/red]"
                if finding.estimated_monthly_waste_usd > 0
                else "-"
            )
            table.add_row(
                level_str,
                finding.rule_id,
                finding.resource_id[:35],
                finding.title[:70],
                waste,
            )

        console.print(table)


def print_recommendations(report: RecommendationReport) -> None:
    console.print("\n[bold green]💡 Recommendations[/bold green]")

    savings_text = (
        f"[bold]Total Recommendations:[/bold] {len(report.recommendations)}\n"
        f"[bold]Estimated Monthly Savings:[/bold] "
        f"[green]${report.total_estimated_monthly_savings_usd:,.2f}[/green]\n"
        f"[bold]Estimated Annual Savings:[/bold] "
        f"[green]${report.total_estimated_monthly_savings_usd * 12:,.2f}[/green]"
    )
    console.print(
        Panel(savings_text, title="Savings Opportunity", border_style="green")
    )

    # Top recommendations
    for i, rec in enumerate(report.sorted_by_roi()[:10], 1):
        priority_style = PRIORITY_COLORS.get(rec.priority.value, "dim")
        console.print(
            f"\n[{priority_style}][{rec.priority.value}][/{priority_style}] "
            f"[bold]{i}. {rec.title}[/bold]"
        )
        console.print(f"   [dim]{rec.description[:150]}[/dim]")
        console.print(f"   [bold]Action:[/bold] {rec.action}")
        if rec.estimated_monthly_savings_usd > 0:
            console.print(
                f"   [bold green]Savings:[/bold green] ${rec.estimated_monthly_savings_usd:.2f}/month "
                f"(${rec.annual_savings_usd:.2f}/year) | Effort: {rec.effort}"
            )

        if rec.terraform_snippet:
            console.print(
                Panel(
                    rec.terraform_snippet,
                    title="Terraform Fix",
                    border_style="dim",
                    padding=(0, 1),
                )
            )


def print_architecture_alternatives(
    alternatives: list[ArchitectureAlternative],
) -> None:
    if not alternatives:
        return

    console.print("\n[bold magenta]🏗️  Architecture Alternatives[/bold magenta]")

    for alt in alternatives:
        complexity_style = {"low": "green", "medium": "yellow", "high": "red"}.get(
            alt.complexity, "dim"
        )
        alt_text = (
            f"[bold]Current:[/bold] {alt.current_pattern}\n"
            f"[bold]Proposed:[/bold] [cyan]{alt.proposed_pattern}[/cyan]\n"
            f"[dim]{alt.rationale}[/dim]\n\n"
            f"[bold]Estimated savings:[/bold] [green]${alt.estimated_monthly_savings_usd:,.0f}/month[/green]  "
            f"[bold]Complexity:[/bold] [{complexity_style}]{alt.complexity}[/{complexity_style}]\n\n"
            f"[bold]✅ When to use:[/bold]\n"
            + "\n".join(f"  • {w}" for w in alt.when_to_use[:3])
            + "\n\n[bold]❌ When NOT to use:[/bold]\n"
            + "\n".join(f"  • {w}" for w in alt.when_not_to_use[:2])
        )
        console.print(
            Panel(
                alt_text,
                title=f"[magenta]{alt.id}[/magenta] {alt.title}",
                border_style="magenta",
            )
        )


def print_policy_results(result: PolicyResult) -> None:
    console.print("\n[bold blue]🛡️  Policy Enforcement[/bold blue]")

    status = "[green]✅ PASSED[/green]" if result.passed else "[red]❌ FAILED[/red]"
    console.print(
        Panel(
            f"[bold]Status:[/bold] {status}\n"
            f"[bold]Policies Evaluated:[/bold] {result.policies_evaluated}\n"
            f"[red]Deny violations:[/red] {result.deny_count}  "
            f"[yellow]Warnings:[/yellow] {result.warn_count}",
            title="Policy Results",
            border_style="blue",
        )
    )

    if result.violations:
        table = Table(box=box.SIMPLE, show_header=True)
        table.add_column("Severity", width=8)
        table.add_column("Resource", style="cyan")
        table.add_column("Rule")
        table.add_column("Message")

        for v in result.violations:
            sev_style = "red" if v.severity == "deny" else "yellow"
            table.add_row(
                f"[{sev_style}]{v.severity.upper()}[/{sev_style}]",
                v.resource_id[:35],
                v.rule_name,
                v.message[:80],
            )
        console.print(table)


def print_carbon_report(report: Any) -> None:
    """Print carbon footprint report."""
    console.print("\n[bold green]🌱 Carbon Footprint[/bold green]")

    equivalent_flights = report.equivalent_flights_nyc_la

    summary_text = (
        f"[bold]Monthly CO₂:[/bold] [green]{report.total_kg_co2_per_month:.2f} kg[/green]\n"
        f"[bold]Annual CO₂:[/bold]  [green]{report.total_kg_co2_per_year:.2f} kg[/green]\n"
        f"[bold]Region:[/bold]      {report.region} "
        f"({report.carbon_intensity_g_kwh:.0f} gCO₂/kWh)\n"
        f"[bold]Equivalent:[/bold]  "
        f"[dim]{report.equivalent_car_km_per_year:,.0f} km by car | "
        f"{equivalent_flights:.1f} transatlantic flights/year[/dim]"
    )
    console.print(
        Panel(summary_text, title="Carbon Footprint Estimate", border_style="green")
    )

    if report.top_emitters:
        table = Table(title="Top Emitting Resources", box=box.ROUNDED, show_header=True)
        table.add_column("Resource", style="cyan")
        table.add_column("Type", style="dim")
        table.add_column("kg CO₂/month", justify="right", style="green")
        table.add_column("Est. Watts", justify="right")

        for est in report.top_emitters:
            table.add_row(
                est.resource_id[:40],
                est.resource_type.replace("aws_", "").replace("_", " ").title()[:25],
                f"{est.kg_co2_per_month:.4f}",
                f"{est.estimated_watts:.1f}W",
            )
        console.print(table)

    # Region comparison tip
    if report.region not in ("eu-north-1", "us-west-2", "ca-central-1"):
        console.print(
            "[dim]💡 Tip: eu-north-1 (Stockholm, 8 gCO₂/kWh) or us-west-2 (Oregon, 136 gCO₂/kWh) "
            "are among the cleanest AWS regions.[/dim]"
        )


def print_simulation_report(report: Any) -> None:
    """Print what-if simulation results."""
    console.print("\n[bold cyan]🔮 What-If Simulation Results[/bold cyan]")

    savings_results = [r for r in report.results if r.is_saving]
    total_potential = sum(abs(r.delta_usd) for r in savings_results)

    summary_text = (
        f"[bold]Baseline Monthly Cost:[/bold] [cyan]${report.baseline_monthly_usd:,.2f}[/cyan]\n"
        f"[bold]Scenarios Analyzed:[/bold]    {len(report.results)}\n"
        f"[bold]Total Potential Savings:[/bold] [green]${total_potential:,.2f}/month "
        f"(${total_potential * 12:,.2f}/year)[/green]\n"
        f"[dim]Note: Savings are not additive — scenarios may overlap[/dim]"
    )
    console.print(Panel(summary_text, title="Simulation Overview", border_style="cyan"))

    table = Table(
        title="Scenario Results",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold",
    )
    table.add_column("Scenario", style="cyan")
    table.add_column("Projected", justify="right")
    table.add_column("Delta", justify="right")
    table.add_column("Annual Impact", justify="right")
    table.add_column("Effort")

    for r in sorted(report.results, key=lambda x: x.delta_usd):
        delta_color = "green" if r.is_saving else "red"
        impact = (
            f"[green]-${r.annual_savings_usd:,.0f}[/green]"
            if r.is_saving
            else f"[red]+${abs(r.delta_usd) * 12:,.0f}[/red]"
        )
        effort_style = {"low": "green", "medium": "yellow", "high": "red"}.get(
            r.implementation_effort, "dim"
        )

        table.add_row(
            r.scenario_name[:45],
            f"${r.projected_monthly_usd:,.2f}",
            f"[{delta_color}]{r.delta_usd:+,.2f} ({r.delta_pct:+.1f}%)[/{delta_color}]",
            impact,
            f"[{effort_style}]{r.implementation_effort}[/{effort_style}]",
        )

    console.print(table)

    # Best saving
    if report.best_saving:
        best = report.best_saving
        console.print(
            f"\n[bold]💡 Best opportunity:[/bold] [cyan]{best.scenario_name}[/cyan] "
            f"— saves [green]${abs(best.delta_usd):,.2f}/month[/green] "
            f"(${best.annual_savings_usd:,.2f}/year) | Effort: {best.implementation_effort}"
        )


def print_json_output(data: dict[str, Any]) -> None:
    """Output complete analysis as JSON."""
    import json

    print(json.dumps(data, indent=2, default=str))
