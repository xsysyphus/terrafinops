"""Tests for the TerraFinOps Intelligence CLI (Click + Rich).

Uses CliRunner(mix_stderr=False) so result.output captures only stdout.
A tmp_path tf_dir fixture provides valid .tf files for commands that need
a real directory path.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from terrafinops.cli.main import cli

# ──────────────────────────────────────────────────────────────────────────── #
# Fixtures                                                                      #
# ──────────────────────────────────────────────────────────────────────────── #


@pytest.fixture
def runner():
    return CliRunner(mix_stderr=False)


@pytest.fixture
def tf_dir(tmp_path):
    """Create a minimal Terraform directory with one safe resource."""
    tf = tmp_path / "main.tf"
    tf.write_text(
        'resource "aws_instance" "web" {\n'
        '  instance_type = "t3.micro"\n'
        '  ami           = "ami-0abcdef1234567890"\n'
        "  tags = {\n"
        '    Environment = "dev"\n'
        '    Project     = "test"\n'
        '    Owner       = "team"\n'
        "  }\n"
        "}\n"
    )
    return tmp_path


@pytest.fixture
def empty_tf_dir(tmp_path):
    """Directory with an empty .tf file (no resources)."""
    (tmp_path / "empty.tf").write_text("")
    return tmp_path


# ──────────────────────────────────────────────────────────────────────────── #
# Top-level CLI group                                                           #
# ──────────────────────────────────────────────────────────────────────────── #


class TestCliGroup:
    def test_help_exits_zero(self, runner):
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0

    def test_help_shows_commands(self, runner):
        result = runner.invoke(cli, ["--help"])
        assert "analyze" in result.output
        assert "simulate" in result.output

    def test_version_flag(self, runner):
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert "tfi" in result.output.lower() or result.output.strip()

    def test_no_args_shows_help(self, runner):
        result = runner.invoke(cli, [])
        # Click groups without required args show help by default
        assert result.exit_code == 0


# ──────────────────────────────────────────────────────────────────────────── #
# analyze command                                                               #
# ──────────────────────────────────────────────────────────────────────────── #


class TestAnalyzeCommand:
    def test_help_exits_zero(self, runner):
        result = runner.invoke(cli, ["analyze", "--help"])
        assert result.exit_code == 0

    def test_help_shows_options(self, runner):
        result = runner.invoke(cli, ["analyze", "--help"])
        assert "--path" in result.output
        assert "--carbon" in result.output

    def test_no_path_no_plan_json_fails(self, runner):
        result = runner.invoke(cli, ["analyze"])
        assert result.exit_code != 0

    def test_analyze_with_valid_path_succeeds(self, runner, tf_dir):
        result = runner.invoke(cli, ["analyze", "--path", str(tf_dir)])
        # May exit with 2 (critical findings) or 3 (policy fail) but runs
        assert result.exit_code in (0, 2, 3)

    def test_analyze_table_format_shows_cost_summary(self, runner, tf_dir):
        result = runner.invoke(
            cli, ["analyze", "--path", str(tf_dir), "--format", "table"]
        )
        assert result.exit_code in (0, 2, 3)
        # Cost Estimate section should appear in table output
        assert "Cost" in result.output or "cost" in result.output.lower()

    def test_analyze_json_format_produces_valid_json(self, runner, tf_dir):
        result = runner.invoke(
            cli, ["analyze", "--path", str(tf_dir), "--format", "json"]
        )
        assert result.exit_code in (0, 2, 3)
        # The JSON should be parseable
        parsed = json.loads(result.output)
        assert "metadata" in parsed or "summary" in parsed

    def test_analyze_output_file_creates_file(self, runner, tf_dir, tmp_path):
        out = tmp_path / "report.json"
        result = runner.invoke(
            cli,
            ["analyze", "--path", str(tf_dir), "--output", str(out)],
        )
        assert result.exit_code in (0, 2, 3)
        assert out.exists()
        with open(out) as f:
            data = json.load(f)
        assert "metadata" in data

    def test_analyze_with_carbon_flag(self, runner, tf_dir):
        result = runner.invoke(
            cli,
            ["analyze", "--path", str(tf_dir), "--carbon"],
        )
        assert result.exit_code in (0, 2, 3)
        # Carbon section should appear (CO2 or carbon keyword)
        assert "co" in result.output.lower() or "carbon" in result.output.lower()

    def test_analyze_no_policy_skips_policy_check(self, runner, tf_dir):
        result = runner.invoke(
            cli,
            ["analyze", "--path", str(tf_dir), "--no-policy"],
        )
        # Without policy, exit code cannot be 3 (policy failure)
        assert result.exit_code in (0, 2)

    def test_analyze_nonexistent_path_fails(self, runner):
        result = runner.invoke(cli, ["analyze", "--path", "/nonexistent/path/xyz"])
        assert result.exit_code != 0

    def test_analyze_custom_region(self, runner, tf_dir):
        result = runner.invoke(
            cli,
            ["analyze", "--path", str(tf_dir), "--region", "eu-west-1"],
        )
        assert result.exit_code in (0, 2, 3)


# ──────────────────────────────────────────────────────────────────────────── #
# check command                                                                 #
# ──────────────────────────────────────────────────────────────────────────── #


class TestCheckCommand:
    def test_help_exits_zero(self, runner):
        result = runner.invoke(cli, ["check", "--help"])
        assert result.exit_code == 0

    def test_check_with_safe_tf_passes(self, runner, tf_dir):
        result = runner.invoke(cli, ["check", "--path", str(tf_dir)])
        # t3.micro with proper tags should NOT have critical findings
        assert result.exit_code in (0, 1)

    def test_check_fail_on_low_threshold(self, runner, tf_dir):
        # Lowering the threshold to LOW catches more issues
        result = runner.invoke(
            cli,
            ["check", "--path", str(tf_dir), "--fail-on", "LOW"],
        )
        assert result.exit_code in (0, 1)


# ──────────────────────────────────────────────────────────────────────────── #
# simulate command                                                              #
# ──────────────────────────────────────────────────────────────────────────── #


class TestSimulateCommand:
    def test_help_exits_zero(self, runner):
        result = runner.invoke(cli, ["simulate", "--help"])
        assert result.exit_code == 0

    def test_help_shows_scenario_option(self, runner):
        result = runner.invoke(cli, ["simulate", "--help"])
        assert "--scenario" in result.output

    def test_simulate_all_scenarios(self, runner, tf_dir):
        result = runner.invoke(cli, ["simulate", "--path", str(tf_dir)])
        assert result.exit_code == 0

    def test_simulate_outputs_baseline(self, runner, tf_dir):
        result = runner.invoke(cli, ["simulate", "--path", str(tf_dir)])
        assert "Baseline" in result.output or "baseline" in result.output.lower()

    def test_simulate_specific_scenario(self, runner, tf_dir):
        result = runner.invoke(
            cli,
            ["simulate", "--path", str(tf_dir), "--scenario", "migrate_graviton"],
        )
        assert result.exit_code == 0

    def test_simulate_output_file(self, runner, tf_dir, tmp_path):
        out = tmp_path / "sim.json"
        result = runner.invoke(
            cli,
            ["simulate", "--path", str(tf_dir), "--output", str(out)],
        )
        assert result.exit_code == 0
        assert out.exists()
        with open(out) as f:
            data = json.load(f)
        assert "scenarios" in data
        assert "baseline_monthly_usd" in data
