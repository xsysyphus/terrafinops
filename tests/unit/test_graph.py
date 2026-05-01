"""Unit tests for DependencyGraph."""

from __future__ import annotations

from terrafinops.core.graph import DependencyGraph
from terrafinops.core.parser import TerraformPlan, TerraformResource


class TestDependencyGraph:
    def test_empty_plan(self) -> None:
        plan = TerraformPlan()
        graph = DependencyGraph.from_plan(plan)
        assert graph.graph.number_of_nodes() == 0
        assert graph.graph.number_of_edges() == 0

    def test_nodes_added_for_all_resources(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        assert graph.graph.number_of_nodes() == prod_plan.resource_count

    def test_no_cycles_in_valid_plan(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        assert not graph.has_cycles()

    def test_topological_order(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        order = graph.topological_order()
        assert len(order) == prod_plan.resource_count

    def test_isolated_resources(self) -> None:
        plan = TerraformPlan()
        plan.resources.append(
            TerraformResource("aws_instance", "a", {"instance_type": "t3.micro"})
        )
        plan.resources.append(
            TerraformResource("aws_s3_bucket", "b", {"bucket": "my-bucket"})
        )

        graph = DependencyGraph.from_plan(plan)
        isolated = graph.get_isolated_resources()
        assert len(isolated) == 2  # No cross-references

    def test_summary(self, simple_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(simple_plan)
        summary = graph.summary()
        assert "nodes" in summary
        assert "edges" in summary
        assert "has_cycles" in summary
        assert summary["has_cycles"] is False

    def test_get_dependencies(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        # For a resource, get_dependencies should not crash
        resource_id = prod_plan.resources[0].id
        deps = graph.get_dependencies(resource_id)
        assert isinstance(deps, list)

    def test_get_dependencies_missing_node(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        deps = graph.get_dependencies("nonexistent.resource")
        assert deps == []

    def test_blast_radius_missing_node(self, prod_plan: TerraformPlan) -> None:
        graph = DependencyGraph.from_plan(prod_plan)
        blast = graph.get_blast_radius("nonexistent.resource")
        assert blast == []
