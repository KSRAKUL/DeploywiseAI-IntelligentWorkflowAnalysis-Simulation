"""
Graph Engine — Deploywise AI Core
Parses a WorkflowInput into a directed graph and exposes safe graph queries.

SAFETY: Uses reachability analysis only.
        Never enumerate all paths (exponential blowup risk).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx

from app.core.schemas import Stage, StageType, WorkflowInput

# ---------------------------------------------------------------------------
# Graph Validation Error
# ---------------------------------------------------------------------------

@dataclass
class GraphError:
    """A structural problem detected in the workflow graph."""
    code: str
    message: str
    stage_ids: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# WorkflowGraph
# ---------------------------------------------------------------------------

class WorkflowGraph:
    """
    Directed graph representation of a validated WorkflowInput.

    Edge convention: A -> B means B depends on A (A must execute before B).
    """

    def __init__(self, workflow: WorkflowInput) -> None:
        """Build the graph from a validated workflow."""
        self.workflow = workflow
        self.graph: nx.DiGraph = nx.DiGraph()
        self.errors: list[GraphError] = []
        self._build()

    def _build(self) -> None:
        """Construct the NetworkX directed graph."""
        # Add all stage nodes
        for stage in self.workflow.stages:
            self.graph.add_node(
                stage.id,
                stage=stage,
                stage_type=stage.type.value,
                owner=stage.owner,
            )

        # Add dependency edges: A -> B (A precedes B)
        for stage in self.workflow.stages:
            for dep_id in stage.depends_on:
                self.graph.add_edge(dep_id, stage.id)

        # Validate graph structure
        self._validate()

    def _validate(self) -> None:
        """Run all structural graph validations."""
        self._check_cycles()
        self._check_disconnected()
        self._check_no_production_node()

    def _check_cycles(self) -> None:
        """Detect cyclic dependencies — reject with clear error."""
        try:
            cycle = nx.find_cycle(self.graph, orientation="original")
            involved = list({e[0] for e in cycle} | {e[1] for e in cycle})
            self.errors.append(GraphError(
                code="CYCLIC_DEPENDENCY",
                message=f"Cyclic dependency detected involving stages: {involved}",
                stage_ids=involved,
            ))
        except nx.NetworkXNoCycle:
            pass

    def _check_disconnected(self) -> None:
        """Warn about stages that neither lead to nor follow a production deployment."""
        production_nodes = self.get_production_nodes()
        if not production_nodes:
            return  # handled by _check_no_production_node
        reachable: set[str] = set()
        for prod in production_nodes:
            reachable.update(nx.ancestors(self.graph, prod))
            reachable.update(nx.descendants(self.graph, prod))
            reachable.add(prod)
        disconnected = [n for n in self.graph.nodes if n not in reachable]
        if disconnected:
            self.errors.append(GraphError(
                code="DISCONNECTED_STAGES",
                message=f"Stages not connected to any production path: {disconnected}",
                stage_ids=disconnected,
            ))

    def _check_no_production_node(self) -> None:
        """Warn if no production deployment stage exists."""
        if not self.get_production_nodes():
            self.errors.append(GraphError(
                code="NO_PRODUCTION_NODE",
                message="No deploy_production stage found in the workflow.",
            ))

    # -----------------------------------------------------------------------
    # Public helpers
    # -----------------------------------------------------------------------

    def get_production_nodes(self) -> list[str]:
        """Return IDs of all deploy_production stages."""
        return [
            n for n, d in self.graph.nodes(data=True)
            if d.get("stage_type") == StageType.DEPLOY_PRODUCTION.value
        ]

    def get_stages_of_type(self, stage_type: StageType) -> list[str]:
        """Return IDs of all stages matching the given type."""
        return [
            n for n, d in self.graph.nodes(data=True)
            if d.get("stage_type") == stage_type.value
        ]

    def get_stage(self, stage_id: str) -> Stage | None:
        """Return the Stage object for a given ID, or None."""
        node_data = self.graph.nodes.get(stage_id)
        if node_data:
            return node_data.get("stage")
        return None

    def ancestors(self, stage_id: str) -> set[str]:
        """
        Return all ancestors (predecessors transitively) of the given stage.
        Uses NetworkX ancestors — O(V+E), no path enumeration.
        """
        if stage_id not in self.graph:
            return set()
        return nx.ancestors(self.graph, stage_id)

    def reachable_from(self, node_id: str) -> set[str]:
        """Return all nodes reachable from node_id (descendants)."""
        if node_id not in self.graph:
            return set()
        return nx.descendants(self.graph, node_id)

    def has_cycles(self) -> bool:
        """Return True if the graph has cyclic dependencies."""
        return any(e.code == "CYCLIC_DEPENDENCY" for e in self.errors)

    def is_valid(self) -> bool:
        """True when the workflow can execute. The other structural notices are warnings."""
        return not self.has_cycles()

    def to_dict(self) -> dict:
        """Serialize graph to a JSON-serializable dict."""
        return {
            "nodes": [
                {
                    "id": n,
                    "stage_type": d.get("stage_type"),
                    "owner": d.get("owner"),
                }
                for n, d in self.graph.nodes(data=True)
            ],
            "edges": [
                {"from": u, "to": v}
                for u, v in self.graph.edges()
            ],
            "errors": [
                {"code": e.code, "message": e.message, "stage_ids": e.stage_ids}
                for e in self.errors
            ],
        }


def build_graph(workflow: WorkflowInput) -> WorkflowGraph:
    """Build and return a WorkflowGraph from a validated WorkflowInput."""
    return WorkflowGraph(workflow)
