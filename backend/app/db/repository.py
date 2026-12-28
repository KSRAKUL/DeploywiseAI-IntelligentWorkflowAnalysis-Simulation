"""Shared persistence helpers: finding conversion, latest-record lookups and audit events."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import Category, Finding, FindingSource, Severity
from app.db.models import AnalysisModel, AuditEventModel, FindingModel, WorkflowVersionModel

_FINDING_FIELDS = (
    "finding_id",
    "source",
    "rule_id",
    "rule_version",
    "category",
    "severity",
    "blocking",
    "advisory",
    "stage_ids",
    "title",
    "evidence",
    "why_it_matters",
    "recommended_fix",
    "verification_criteria",
    "confidence",
)


def finding_to_model(finding: Finding, analysis_id: str) -> FindingModel:
    """Convert a domain finding into a database row."""
    data = finding.model_dump(mode="json", include=set(_FINDING_FIELDS))
    return FindingModel(analysis_id=analysis_id, **data)


def finding_to_dict(row: FindingModel) -> dict[str, Any]:
    """Serialize a stored finding for API responses."""
    return {name: getattr(row, name) for name in _FINDING_FIELDS}


def finding_from_model(row: FindingModel) -> Finding:
    """Rebuild a domain finding from a database row."""
    data = finding_to_dict(row)
    data["source"] = FindingSource(row.source)
    data["category"] = Category(row.category)
    data["severity"] = Severity(row.severity)
    return Finding(**data)


async def get_findings(db: AsyncSession, analysis_id: str) -> list[FindingModel]:
    """Return all findings stored for an analysis."""
    result = await db.execute(select(FindingModel).where(FindingModel.analysis_id == analysis_id))
    return list(result.scalars().all())


async def get_latest_version(db: AsyncSession, workflow_id: str) -> WorkflowVersionModel | None:
    """Return the newest version of a workflow."""
    result = await db.execute(
        select(WorkflowVersionModel)
        .where(WorkflowVersionModel.workflow_id == workflow_id)
        .order_by(WorkflowVersionModel.version_number.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_latest_analysis(db: AsyncSession, workflow_id: str) -> AnalysisModel | None:
    """Return the newest analysis of a workflow."""
    result = await db.execute(
        select(AnalysisModel)
        .where(AnalysisModel.workflow_id == workflow_id)
        .order_by(AnalysisModel.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def record_audit(
    db: AsyncSession,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any],
) -> None:
    """Append an audit event. Never pass secrets or full workflow payloads in details."""
    db.add(
        AuditEventModel(
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )
    )
