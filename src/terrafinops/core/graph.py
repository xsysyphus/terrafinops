"""Dependency graph builder for Terraform resources.

Builds a directed graph of resource dependencies to:
- Identify critical paths
- Detect circular dependencies
- Assess blast radius of changes
- Support topological ordering for analysis
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import networkx as nx
import structlog

from terrafinops.core.parser import TerraformPlan, TerraformResource

logger = structlog.get_logger(__name__)

# Regex to detect references like aws_instance.web or module.vpc
_REF_PATTERN = re.compile(
    r"\b(aws_\w+|azurerm_\w+|google_\w+|module)\."  # provider prefix
    r"(\w+)"                                            # resource name
    r"(?:\.\w+)*"                                      # optional attribute path
)


@dataclass
class GraphNode:
    """Node in the dependency graph."""

    resource_id: str
    resource_type: str
    resource_name: str
    provider: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_resource(cls, resource: TerraformResource) -> "GraphNode":
        provider = resource.resource_type.split("_")[0] if "_" in resource.resource_type else "unknown"
        return cls(
            resource_id=resource.id,
            resource_type=resource.resource_type,
            resource_name=resource.resource_name,
            provider=provider,
        )


@dataclass
class GraphEdge:
    """Edge representing a dependency between resources."""

    source: str  # depends_on (the dependent resource)
    target: str  # depended_upon (the dependency)
    edge_type: str = "implicit"  # "explicit" (depends_on) or "implicit" (reference)


class DependencyGraph:
    """Directed graph of Terraform resource dependencies."""

    def __init__(self) -> None:
        self.graph: nx.DiGraph = nx.DiGraph()
        self.logger = structlog.get_logger(__name__)

    @classmethod
    def from_plan(cls, plan: TerraformPlan) -> "DependencyGraph":
        """Build dependency graph from a parsed Terraform plan."""
        dg = cls()

        # Add all resources as nodes
        for resource in plan.resources:
            dg.graph.add_node(
                resource.id,
                resource_type=resource.resource_type,
                resource_name=resource.resource_name,
                file_path=resource.file_path,
            )

        # Build edges from implicit references and explicit depends_on
        for resource in plan.resources:
            dg._extract_dependencies(resource, plan)

        dg.logger.info(
            "graph_built",
            nodes=dg.graph.number_of_nodes(),
            edges=dg.graph.number_of_edges(),
        )
        return dg

    def _extract_dependencies(
        self, resource: TerraformResource, plan: TerraformPlan
    ) -> None:
        """Extract dependencies from resource config references."""
        config_str = str(resource.config)
        known_ids = {r.id for r in plan.resources}

        # Find implicit references in config strings
        for match in _REF_PATTERN.finditer(config_str):
            ref_type = match.group(1)
            ref_name = match.group(2)
            ref_id = f"{ref_type}.{ref_name}"

            if ref_id in known_ids and ref_id != resource.id:
                self.graph.add_edge(resource.id, ref_id, edge_type="implicit")

        # Find explicit depends_on
        depends_on = resource.config.get("depends_on", [])
        if isinstance(depends_on, list):
            for dep in depends_on:
                dep_str = str(dep).strip()
                if dep_str in known_ids and dep_str != resource.id:
                    self.graph.add_edge(resource.id, dep_str, edge_type="explicit")

    def get_dependencies(self, resource_id: str) -> list[str]:
        """Resources that this resource depends on (successors in graph)."""
        if resource_id not in self.graph:
            return []
        return list(self.graph.successors(resource_id))

    def get_dependents(self, resource_id: str) -> list[str]:
        """Resources that depend on this resource (predecessors in graph)."""
        if resource_id not in self.graph:
            return []
        return list(self.graph.predecessors(resource_id))

    def get_blast_radius(self, resource_id: str) -> list[str]:
        """All resources that would be affected if this resource changes."""
        if resource_id not in self.graph:
            return []
        return list(nx.ancestors(self.graph, resource_id))

    def get_critical_path(self) -> list[str]:
        """Longest path in the dependency chain."""
        try:
            return nx.dag_longest_path(self.graph)
        except nx.NetworkXError:
            return []

    def has_cycles(self) -> bool:
        """Detect circular dependencies (invalid in Terraform)."""
        return not nx.is_directed_acyclic_graph(self.graph)

    def get_cycles(self) -> list[list[str]]:
        """Return all detected cycles."""
        return list(nx.simple_cycles(self.graph))

    def topological_order(self) -> list[str]:
        """Resources in dependency order (dependencies first)."""
        try:
            return list(reversed(list(nx.topological_sort(self.graph))))
        except nx.NetworkXUnfeasible:
            self.logger.warning("circular_dependency_detected")
            return list(self.graph.nodes())

    def get_isolated_resources(self) -> list[str]:
        """Resources with no dependencies and no dependents."""
        return [
            n
            for n in self.graph.nodes()
            if self.graph.in_degree(n) == 0 and self.graph.out_degree(n) == 0
        ]

    def get_hub_resources(self, min_connections: int = 3) -> list[str]:
        """Highly connected resources that many others depend on."""
        return [
            n
            for n in self.graph.nodes()
            if self.graph.in_degree(n) >= min_connections
        ]

    def summary(self) -> dict[str, Any]:
        return {
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
            "has_cycles": self.has_cycles(),
            "isolated_resources": len(self.get_isolated_resources()),
            "hub_resources": self.get_hub_resources(),
            "critical_path_length": len(self.get_critical_path()),
        }
