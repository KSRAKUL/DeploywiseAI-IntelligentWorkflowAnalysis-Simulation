"""
Deploywise AI — Corrected Workflow Diagram Generator.
Generates structured graph models and renderable Mermaid code for both
the Existing Reconstructed Workflow and the Recommended Improved Architecture.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.schemas import (
    DiagramDiffItem,
    DiagramEdge,
    DiagramNode,
    Finding,
    StageType,
    WorkflowDiagramModel,
    WorkflowInput,
)


@dataclass(frozen=True)
class _Gate:
    """A safety gate the target pipeline must contain."""

    rule_id: str
    stage_id: str
    stage_type: StageType
    satisfied_by: frozenset[StageType]
    title: str
    description: str
    rationale: str
    only_when_flagged: bool = False


# Delivery order of the target pipeline; stages in the same phase run in parallel
_PHASES: list[set[StageType]] = [
    {StageType.BUILD},
    {StageType.UNIT_TEST, StageType.INTEGRATION_TEST, StageType.CUSTOM},
    {StageType.DEPENDENCY_CHECK, StageType.SECRETS_SCAN, StageType.SECURITY_SCAN},
    {StageType.STAGING_DEPLOY},
    {StageType.STAGING_VALIDATION},
    {StageType.APPROVAL},
    {StageType.ROLLBACK_PLAN},
    {StageType.DEPLOY_PRODUCTION},
    {StageType.MONITORING_CHECK, StageType.NOTIFY},
]

_GATES: list[_Gate] = [
    _Gate(
        "R01", "rec-automated-tests", StageType.UNIT_TEST,
        frozenset({StageType.UNIT_TEST, StageType.INTEGRATION_TEST}),
        "Automated Test Suite",
        "Add a mandatory automated test gate that fails the pipeline.",
        "Prevents untested code from reaching production (R01).",
    ),
    _Gate(
        "R08", "rec-dependency-check", StageType.DEPENDENCY_CHECK,
        frozenset({StageType.DEPENDENCY_CHECK}),
        "Dependency Check",
        "Verify changed dependencies before release.",
        "Changed packages can introduce incompatible or vulnerable versions (R08).",
        only_when_flagged=True,
    ),
    _Gate(
        "R02", "rec-security-scan", StageType.SECURITY_SCAN,
        frozenset({StageType.SECURITY_SCAN}),
        "Security Scan",
        "Add a static analysis and vulnerability scan gate.",
        "Finds known vulnerabilities before artifacts are deployed (R02).",
    ),
    _Gate(
        "R10", "rec-staging-deploy", StageType.STAGING_DEPLOY,
        frozenset({StageType.STAGING_DEPLOY}),
        "Staging Deployment",
        "Deploy the artifact to a pre-production environment.",
        "Exposes configuration problems before customers see them (R10).",
    ),
    _Gate(
        "R10", "rec-staging-validation", StageType.STAGING_VALIDATION,
        frozenset({StageType.STAGING_VALIDATION}),
        "Staging Validation",
        "Run smoke tests against the staging deployment.",
        "A staging deployment only reduces risk when it is verified (R10).",
    ),
    _Gate(
        "R03", "rec-approval-gate", StageType.APPROVAL,
        frozenset({StageType.APPROVAL}),
        "Release Approval",
        "Require sign-off by a designated release owner.",
        "Ensures a person reviewed the change before production (R03).",
    ),
    _Gate(
        "R04", "rec-rollback-plan", StageType.ROLLBACK_PLAN,
        frozenset({StageType.ROLLBACK_PLAN}),
        "Rollback Plan",
        "Prepare and verify a rollback path before deploying.",
        "Shortens recovery when a deployment fails (R04).",
    ),
    _Gate(
        "R07", "rec-monitoring-probe", StageType.MONITORING_CHECK,
        frozenset({StageType.MONITORING_CHECK}),
        "Post-Deploy Health Check",
        "Check latency, error rate and availability after rollout.",
        "Detects failed deployments before users report them (R07).",
    ),
]


class WorkflowDiagramGenerator:
    """Generates visual and structured graphs for delivery workflows and architecture corrections."""

    @classmethod
    def generate_both(
        cls,
        workflow: WorkflowInput,
        findings: Sequence[Finding],
        is_diagram_inferred: bool = False,
    ) -> tuple[WorkflowDiagramModel, WorkflowDiagramModel, list[DiagramDiffItem]]:
        """
        Generate (existing_diagram, recommended_diagram, comparison_diff).
        """
        existing = cls.generate_existing_diagram(workflow, findings, is_diagram_inferred)
        recommended, diff = cls.generate_recommended_diagram(workflow, findings)
        return existing, recommended, diff

    @classmethod
    def generate_existing_diagram(
        cls,
        workflow: WorkflowInput,
        findings: Sequence[Finding],
        is_diagram_inferred: bool = False,
        title: str = "Existing Delivery Pipeline",
        highlight_new_nodes_from: set[str] | None = None,
    ) -> WorkflowDiagramModel:
        """Constructs the delivery pipeline diagram with custom title and node styling."""
        nodes: list[DiagramNode] = []
        edges: list[DiagramEdge] = []

        # Map stage IDs to findings affecting them
        stage_issues: dict[str, list[str]] = {}
        for f in findings:
            for sid in f.stage_ids:
                stage_issues.setdefault(sid, []).append(f"{f.rule_id}: {f.title}")

        for s in workflow.stages:
            issues = stage_issues.get(s.id, [])
            if highlight_new_nodes_from is not None and s.id not in highlight_new_nodes_from:
                status = "proposed_correction"
            elif issues:
                status = "issue_identified"
            elif is_diagram_inferred:
                status = "unverified"
            else:
                status = "confirmed"

            nodes.append(cls._node(s.id, s.name, s.type, status, s.owner, issues))

            for dep in s.depends_on:
                edges.append(
                    DiagramEdge(
                        source=dep,
                        target=s.id,
                        label=None,
                        is_inferred=is_diagram_inferred,
                    )
                )

        # Build Mermaid code
        mermaid_lines = [
            "graph LR",
            "  %% Styling Definitions",
            "  classDef confirmed fill:#F0FDF4,stroke:#16A34A,stroke-width:2px,color:#14532D;",
            "  classDef issue fill:#FFE4E6,stroke:#E11D48,stroke-width:2.5px,color:#881337;",
            "  classDef unverified fill:#F8FAFC,stroke:#94A3B8,stroke-width:1.5px,stroke-dasharray:4 4,color:#334155;",
            "  classDef proposed fill:#EFF6FF,stroke:#2563EB,stroke-width:2.5px,color:#1E3A8A;",
            "",
            f'  subgraph pipeline["{title}"]',
        ]

        for n in nodes:
            style = "proposed" if n.status == "proposed_correction" else ("issue" if n.status == "issue_identified" else ("unverified" if n.status == "unverified" else "confirmed"))
            mermaid_lines.append(cls._format_mermaid_node(n.id, n.label, n.stage_type, style))

        for e in edges:
            mermaid_lines.append(cls._format_mermaid_edge(e.source, e.target))

        mermaid_lines.append("  end")

        return WorkflowDiagramModel(
            mermaid_code="\n".join(mermaid_lines),
            nodes=nodes,
            edges=edges,
            total_stages=len(nodes),
        )

    @classmethod
    def generate_recommended_diagram(
        cls,
        workflow: WorkflowInput,
        findings: Sequence[Finding],
    ) -> tuple[WorkflowDiagramModel, list[DiagramDiffItem]]:
        """
        Build the target pipeline: every existing stage in delivery order plus missing gates.

        A gate whose stage exists but does not protect production (its rule still fires) is
        reported as reordered instead of being added twice.
        """
        rule_ids = {f.rule_id for f in findings}
        existing_types = {s.type for s in workflow.stages}
        phases: list[list[DiagramNode]] = [[] for _ in _PHASES]

        for stage in workflow.stages:
            phase = next((i for i, types in enumerate(_PHASES) if stage.type in types), 1)
            phases[phase].append(cls._node(stage.id, stage.name, stage.type, "confirmed", stage.owner))

        diff: list[DiagramDiffItem] = []
        for gate in _GATES:
            exists = bool(existing_types.intersection(gate.satisfied_by))
            flagged = gate.rule_id in rule_ids
            if exists and not flagged:
                continue
            if gate.only_when_flagged and not flagged:
                continue
            phase = next(i for i, types in enumerate(_PHASES) if gate.stage_type in types)
            if exists:
                moved = [s for s in workflow.stages if s.type in gate.satisfied_by]
                diff.append(
                    DiagramDiffItem(
                        action="reordered",
                        stage_id=moved[0].id,
                        title=gate.title,
                        description=f"Move '{moved[0].name}' so it guards every production deployment.",
                        rationale=gate.rationale,
                    )
                )
                for node in phases[phase]:
                    if node.id in {s.id for s in moved}:
                        node.status = "proposed_correction"
                continue
            phases[phase].append(
                cls._node(gate.stage_id, gate.title, gate.stage_type, "proposed_correction", None)
            )
            diff.append(
                DiagramDiffItem(
                    action="added",
                    stage_id=gate.stage_id,
                    title=gate.title,
                    description=gate.description,
                    rationale=gate.rationale,
                )
            )

        rec_nodes: list[DiagramNode] = []
        rec_edges: list[DiagramEdge] = []
        previous: list[DiagramNode] = []
        for nodes in phases:
            if not nodes:
                continue
            rec_edges.extend(DiagramEdge(source=p.id, target=n.id) for p in previous for n in nodes)
            rec_nodes.extend(nodes)
            previous = nodes

        # Generate Mermaid
        rec_mermaid = [
            "graph LR",
            "  %% Styling Definitions",
            "  classDef confirmed fill:#F0FDF4,stroke:#16A34A,stroke-width:2px,color:#14532D;",
            "  classDef proposed fill:#EFF6FF,stroke:#2563EB,stroke-width:2.5px,color:#1E3A8A;",
            "",
            '  subgraph pipeline["Future Delivery Pipeline"]',
        ]

        for n in rec_nodes:
            style = "proposed" if n.status == "proposed_correction" else "confirmed"
            rec_mermaid.append(cls._format_mermaid_node(n.id, n.label, n.stage_type, style))

        for e in rec_edges:
            rec_mermaid.append(cls._format_mermaid_edge(e.source, e.target))

        rec_mermaid.append("  end")

        diagram_model = WorkflowDiagramModel(
            mermaid_code="\n".join(rec_mermaid),
            nodes=rec_nodes,
            edges=rec_edges,
            total_stages=len(rec_nodes),
            missing_gates=[d.title for d in diff if d.action == "added"],
        )

        return diagram_model, diff

    @staticmethod
    def _node(
        node_id: str,
        label: str,
        stage_type: StageType,
        status: str,
        owner: str | None,
        issues: list[str] | None = None,
    ) -> DiagramNode:
        environment = {
            StageType.DEPLOY_PRODUCTION: "production",
            StageType.MONITORING_CHECK: "production",
            StageType.STAGING_DEPLOY: "staging",
            StageType.STAGING_VALIDATION: "staging",
        }.get(stage_type)
        return DiagramNode(
            id=node_id,
            label=label,
            stage_type=stage_type.value,
            status=status,
            environment=environment,
            owner=owner,
            issues=issues or [],
        )

    @staticmethod
    def _mermaid_id(stage_id: str) -> str:
        """Prefix IDs so a stage named after a Mermaid keyword such as "end" stays valid."""
        return "s_" + re.sub(r"[^a-zA-Z0-9_]", "_", stage_id)

    @staticmethod
    def _mermaid_text(text: str) -> str:
        """Make untrusted text safe inside a quoted Mermaid label."""
        cleaned = " ".join(text.replace("#", "").replace("`", "'").replace('"', "'").split())
        return cleaned.replace("<", "#lt;").replace(">", "#gt;")

    @classmethod
    def _format_mermaid_node(cls, node_id: str, label: str, stage_type: str, style: str) -> str:
        """Build a Mermaid node definition."""
        text = f"{cls._mermaid_text(label)}<br/>({stage_type})"
        return f'    {cls._mermaid_id(node_id)}["{text}"]:::{style}'

    @classmethod
    def _format_mermaid_edge(cls, source_id: str, target_id: str) -> str:
        """Build a Mermaid edge definition."""
        return f"    {cls._mermaid_id(source_id)} --> {cls._mermaid_id(target_id)}"
