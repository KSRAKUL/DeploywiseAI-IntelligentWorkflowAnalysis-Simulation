"""Loads a stored assessment in one consistent shape for the API and the PDF report."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rules.registry import get_all_rules
from app.core.schemas import AssessmentCoverage, Verdict, WorkflowInput
from app.core.timeutils import iso_utc
from app.db.models import (
    AnalysisModel,
    AssessmentSnapshotModel,
    WorkflowModel,
    WorkflowVersionModel,
)
from app.db.repository import finding_from_model, finding_to_dict, get_findings
from app.services.diagram_generator import WorkflowDiagramGenerator
from app.services.encouragement import DeveloperEncouragementService

logger = logging.getLogger(__name__)


async def load_assessment(db: AsyncSession, analysis_id: str) -> dict[str, Any] | None:
    """
    Return the full assessment, or None when it does not exist.

    Project assessments (GitHub, ZIP, CI/CD, diagram) are returned from the snapshot taken
    when they ran. Workflow-only analyses are rebuilt from their rows; only the ten workflow
    rules ran for those, and the coverage block says so.
    """
    analysis = await db.get(AnalysisModel, analysis_id)
    if analysis is None:
        return None

    common = {
        "policy_version": analysis.policy_version,
        "rule_set_version": analysis.rule_set_version,
        "status": analysis.status,
        "completed_at": iso_utc(analysis.completed_at),
    }

    snapshot = await db.get(AssessmentSnapshotModel, analysis_id)
    if snapshot is not None:
        findings = snapshot.payload.get("findings", [])
        return {
            **snapshot.payload,
            **common,
            "findings_count": len(findings),
            "blocking_count": sum(1 for f in findings if f.get("blocking")),
        }

    workflow = await db.get(WorkflowModel, analysis.workflow_id)
    rows = await get_findings(db, analysis_id)
    blocking_count = sum(1 for f in rows if f.blocking)

    total_rules = len(get_all_rules())
    failed_rules = len({f.rule_id for f in rows if f.source == "rule"})
    coverage = AssessmentCoverage(
        total_checks=total_rules,
        executed_checks=total_rules,
        passed_checks=total_rules - failed_rules,
        failed_checks=failed_rules,
        skipped_checks=0,
        coverage_percentage=100.0,
    )

    existing = recommended = None
    comparison: list[dict[str, Any]] = []
    version = await db.get(WorkflowVersionModel, analysis.workflow_version_id)
    if version is not None:
        try:
            existing_model, recommended_model, diff = WorkflowDiagramGenerator.generate_both(
                WorkflowInput.model_validate(version.payload),
                [finding_from_model(f) for f in rows],
            )
            existing = existing_model.model_dump(mode="json")
            recommended = recommended_model.model_dump(mode="json")
            comparison = [d.model_dump(mode="json") for d in diff]
        except ValueError:
            logger.exception("Could not rebuild diagrams for analysis %s", analysis_id)

    encouragement = DeveloperEncouragementService.generate(
        verdict=Verdict(analysis.verdict),
        is_blocked=analysis.is_blocked,
        blocking_count=blocking_count,
        findings_count=len(rows),
        coverage_pct=coverage.coverage_percentage,
    )

    return {
        "assessment_id": analysis.id,
        "project_name": workflow.name if workflow else "Unknown Project",
        "workflow_id": analysis.workflow_id,
        "input_type": "json",
        "input_source": "Workflow definition",
        **common,
        "risk_score": analysis.score,
        "assurance_score": 100 - analysis.score,
        "verdict": analysis.verdict,
        "is_blocked": analysis.is_blocked,
        "coverage": coverage.model_dump(),
        "category_scores": analysis.category_scores or [],
        "findings": [finding_to_dict(f) for f in rows],
        "findings_count": len(rows),
        "blocking_count": blocking_count,
        "existing_workflow_diagram": existing,
        "recommended_workflow_diagram": recommended,
        "diagram_comparison": comparison,
        "developer_encouragement": encouragement.model_dump(),
        "evidence_boundaries": [
            "Inspection Scope: Only the submitted workflow definition was evaluated.",
            "Static Verification: Source code and dependency scanners do not run for workflow-only analyses.",
            "Runtime Verification: Environment secrets and live probe results require production telemetry.",
        ],
        "created_at": iso_utc(analysis.created_at),
    }
