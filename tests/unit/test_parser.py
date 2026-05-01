"""Unit tests for TerraformParser."""

from __future__ import annotations

from pathlib import Path

import pytest

from terrafinops.core.parser import TerraformParser, TerraformPlan, TerraformResource


class TestTerraformResource:
    def test_id_format(self) -> None:
        r = TerraformResource("aws_instance", "web", {})
        assert r.id == "aws_instance.web"

    def test_is_aws(self) -> None:
        assert TerraformResource("aws_instance", "web", {}).is_aws is True
        assert TerraformResource("azurerm_vm", "web", {}).is_aws is False

    def test_is_azure(self) -> None:
        assert TerraformResource("azurerm_virtual_machine", "vm", {}).is_azure is True

    def test_is_gcp(self) -> None:
        assert TerraformResource("google_compute_instance", "vm", {}).is_gcp is True

    def test_get(self) -> None:
        r = TerraformResource("aws_instance", "web", {"instance_type": "t3.micro"})
        assert r.get("instance_type") == "t3.micro"
        assert r.get("missing_key", "default") == "default"

    def test_repr(self) -> None:
        r = TerraformResource("aws_instance", "web", {})
        assert "aws_instance.web" in repr(r)


class TestTerraformPlan:
    def test_resource_count(self, simple_plan: TerraformPlan) -> None:
        assert simple_plan.resource_count == 1

    def test_get_resources_by_type(self, prod_plan: TerraformPlan) -> None:
        ec2s = prod_plan.get_resources_by_type("aws_instance")
        assert len(ec2s) == 1
        assert ec2s[0].resource_name == "app"

    def test_get_aws_resources(self, prod_plan: TerraformPlan) -> None:
        aws = prod_plan.get_aws_resources()
        assert len(aws) == prod_plan.resource_count

    def test_get_tags(self, simple_plan: TerraformPlan) -> None:
        resource = simple_plan.resources[0]
        tags = simple_plan.get_tags(resource)
        assert tags["Environment"] == "dev"

    def test_get_resource(self, simple_plan: TerraformPlan) -> None:
        r = simple_plan.get_resource("aws_instance.web")
        assert r is not None
        assert r.resource_name == "web"

    def test_get_resource_missing(self, simple_plan: TerraformPlan) -> None:
        assert simple_plan.get_resource("aws_instance.nonexistent") is None

    def test_summary(self, prod_plan: TerraformPlan) -> None:
        summary = prod_plan.summary()
        assert "total_resources" in summary
        assert summary["total_resources"] == prod_plan.resource_count


class TestTerraformParser:
    def test_parse_file(self, parser: TerraformParser, sample_tf_path: Path) -> None:
        if not sample_tf_path.exists():
            pytest.skip("Sample fixture not found")
        plan = parser.parse_file(sample_tf_path)
        assert plan.resource_count > 0

    def test_parse_directory_empty(
        self, parser: TerraformParser, tmp_path: Path
    ) -> None:
        plan = parser.parse_directory(tmp_path)
        assert plan.resource_count == 0

    def test_parse_directory_missing(self, parser: TerraformParser) -> None:
        with pytest.raises(FileNotFoundError):
            parser.parse_directory("/nonexistent/path/terraform")

    def test_parse_hcl_inline(self, parser: TerraformParser, tmp_path: Path) -> None:
        hcl = """
resource "aws_instance" "test" {
  ami           = "ami-12345678"
  instance_type = "t3.micro"

  tags = {
    Environment = "test"
    Project     = "unit-test"
  }
}

resource "aws_s3_bucket" "data" {
  bucket = "my-test-bucket"
}
"""
        tf_file = tmp_path / "main.tf"
        tf_file.write_text(hcl)

        plan = parser.parse_directory(tmp_path)
        assert plan.resource_count == 2

        ec2s = plan.get_resources_by_type("aws_instance")
        assert len(ec2s) == 1
        instance_type = ec2s[0].get("instance_type")
        # hcl2 parser wraps scalar values in lists
        if isinstance(instance_type, list):
            instance_type = instance_type[0]
        assert instance_type == "t3.micro"

        tags = plan.get_tags(ec2s[0])
        assert tags.get("Environment") == "test"

    def test_parse_multiple_files(
        self, parser: TerraformParser, tmp_path: Path
    ) -> None:
        (tmp_path / "ec2.tf").write_text("""
resource "aws_instance" "web" {
  ami           = "ami-12345678"
  instance_type = "t3.small"
}
""")
        (tmp_path / "rds.tf").write_text("""
resource "aws_db_instance" "primary" {
  instance_class    = "db.t3.micro"
  engine            = "postgres"
  allocated_storage = 20
}
""")
        plan = parser.parse_directory(tmp_path)
        assert plan.resource_count == 2
        assert len(plan.source_files) == 2

    def test_parse_variables(self, parser: TerraformParser, tmp_path: Path) -> None:
        hcl = """
variable "region" {
  default = "us-east-1"
}

variable "env" {
  description = "Environment name"
}
"""
        (tmp_path / "vars.tf").write_text(hcl)
        plan = parser.parse_directory(tmp_path)
        assert "region" in plan.variables
        assert "env" in plan.variables

    def test_parse_plan_json(self, parser: TerraformParser) -> None:
        plan_json = {
            "format_version": "1.0",
            "planned_values": {
                "root_module": {
                    "resources": [
                        {
                            "address": "aws_instance.web",
                            "type": "aws_instance",
                            "name": "web",
                            "values": {
                                "instance_type": "t3.medium",
                                "ami": "ami-12345678",
                            },
                        }
                    ]
                }
            },
        }
        plan = parser.parse_plan_json(plan_json)
        assert plan.resource_count == 1
        assert plan.resources[0].resource_type == "aws_instance"

    def test_skips_dot_terraform_directory(
        self, parser: TerraformParser, tmp_path: Path
    ) -> None:
        # Create .terraform dir with a tf file that should be ignored
        dot_tf = tmp_path / ".terraform" / "modules"
        dot_tf.mkdir(parents=True)
        (dot_tf / "provider.tf").write_text("""
resource "aws_instance" "should_be_ignored" {
  ami           = "ami-00000000"
  instance_type = "t3.nano"
}
""")
        # Real tf file
        (tmp_path / "main.tf").write_text("""
resource "aws_instance" "real" {
  ami           = "ami-12345678"
  instance_type = "t3.micro"
}
""")
        plan = parser.parse_directory(tmp_path)
        assert plan.resource_count == 1
        assert plan.resources[0].resource_name == "real"
