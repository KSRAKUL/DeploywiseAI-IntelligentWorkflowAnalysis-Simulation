"""Workflow API Router — transport only, no business logic."""
from __future__ import annotations

import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.schemas import (
    AnalysisResult,
    AnalysisStatus,
    CategoryScore,
    Decision,
    ErrorResponse,
    FindingSource,
    Verdict,
    WhatIfRequest,
    WorkflowInput,
)
from app.core.scoring import InvalidWorkflowGraphError
from app.core.timeutils import iso_utc
from app.db.models import AnalysisModel, DecisionModel, WorkflowModel, WorkflowVersionModel
from app.db.repository import (
    finding_from_model,
    finding_to_dict,
    finding_to_model,
    get_findings,
    get_latest_analysis,
    get_latest_version,
    record_audit,
)
from app.db.session import get_session
from app.services.analysis import analyze_workflow, simulate_what_if

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    payload: WorkflowInput,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Create a new workflow from validated JSON."""

    wf_id = str(uuid.uuid4())
    wf = WorkflowModel(
        id=wf_id,
        name=payload.name,
        environment=payload.environment.value,
        change_type=payload.change_type.value,
    )
    db.add(wf)
    await db.flush()

    version = WorkflowVersionModel(
        workflow_id=wf_id,
        version_number=1,
        payload=payload.model_dump(mode="json"),
        schema_version=payload.schema_version,
        is_draft=False,
    )
    db.add(version)
    await db.flush()
    record_audit(
        db,
        actor="system",
        action="workflow_created",
        entity_type="workflow",
        entity_id=wf_id,
        details={"name": payload.name, "stage_count": len(payload.stages)},
    )

    return {
        "workflow_id": wf_id,
        "version_id": version.id,
        "version_number": 1,
        "name": payload.name,
        "environment": payload.environment.value,
    }


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_workflow(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_session, scope="function"),
) -> dict:
    """Import a workflow from a JSON file with size and schema validation."""
    # Enforce file size limit
    content = await file.read(settings.max_import_size_bytes + 1)
    if len(content) > settings.max_import_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=ErrorResponse.make(
                "FILE_TOO_LARGE",
                f"File exceeds maximum size of {settings.max_import_size_bytes} bytes",
            ).model_dump(),
        )

    try:
        raw = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=ErrorResponse.make("INVALID_JSON", f"Invalid JSON: {e}").model_dump(),
        ) from e

    try:
        payload = WorkflowInput.model_validate(raw)
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=ErrorResponse.make("VALIDATION_ERROR", str(e)).model_dump(),
        ) from e

    # Delegate to create
    return await create_workflow(payload, db)


@router.get("")
async def list_workflows(
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
    environment: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    """List workflows, newest first, with pagination and an environment filter."""

    stmt = select(WorkflowModel).order_by(WorkflowModel.created_at.desc())
    if environment:
        stmt = stmt.where(WorkflowModel.environment == environment)

    offset = (page - 1) * page_size
    stmt = stmt.offset(offset).limit(page_size)
    result = await db.execute(stmt)
    workflows = result.scalars().all()

    return {
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "workflow_id": wf.id,
                "name": wf.name,
                "environment": wf.environment,
                "change_type": wf.change_type,
                "created_at": iso_utc(wf.created_at),
            }
            for wf in workflows
        ],
    }


@router.get("/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Get a workflow by ID including version history."""

    wf = await db.get(WorkflowModel, workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail=ErrorResponse.make(
            "NOT_FOUND", f"Workflow '{workflow_id}' not found"
        ).model_dump())

    stmt = select(WorkflowVersionModel).where(
        WorkflowVersionModel.workflow_id == workflow_id
    ).order_by(WorkflowVersionModel.version_number)
    result = await db.execute(stmt)
    versions = result.scalars().all()

    return {
        "workflow_id": wf.id,
        "name": wf.name,
        "environment": wf.environment,
        "created_at": iso_utc(wf.created_at),
        "versions": [
            {
                "version_id": v.id,
                "version_number": v.version_number,
                "is_draft": v.is_draft,
                "payload": v.payload,
                "created_at": iso_utc(v.created_at),
            }
            for v in versions
        ],
    }


@router.post("/{workflow_id}/analyze")
async def trigger_analysis(
    workflow_id: str,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Run deterministic rules + agents; bind to exact workflow version."""

    # Get latest version
    version = await get_latest_version(db, workflow_id)

    if not version:
        raise HTTPException(status_code=404, detail=ErrorResponse.make(
            "NOT_FOUND", f"No versions found for workflow '{workflow_id}'"
        ).model_dump())

    try:
        workflow = WorkflowInput.model_validate(version.payload)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=ErrorResponse.make(
            "VALIDATION_ERROR", str(e)
        ).model_dump()) from e

    # Code-scan findings belong to the original assessment and must survive a rerun
    previous = await get_latest_analysis(db, workflow_id)
    scanner_findings = [
        finding_from_model(f)
        for f in (await get_findings(db, previous.id) if previous else [])
        if f.source == FindingSource.SCANNER.value
    ]

    # Run analysis
    try:
        analysis_result = await analyze_workflow(
            workflow=workflow,
            workflow_id=workflow_id,
            workflow_version_id=version.id,
            scanner_findings=scanner_findings,
        )
    except InvalidWorkflowGraphError as e:
        raise HTTPException(status_code=422, detail=ErrorResponse.make(
            "INVALID_GRAPH", str(e)
        ).model_dump()) from e
    except Exception:
        logger.exception("Analysis failed for workflow %s", workflow_id)
        raise HTTPException(status_code=500, detail=ErrorResponse.make(
            "ANALYSIS_FAILED", "Analysis failed — see logs"
        ).model_dump()) from None

    # Persist analysis
    analysis_model = AnalysisModel(
        id=analysis_result.analysis_id,
        workflow_id=workflow_id,
        workflow_version_id=version.id,
        policy_version=analysis_result.policy_version,
        rule_set_version=analysis_result.rule_set_version,
        status=analysis_result.status.value,
        score=analysis_result.score,
        verdict=analysis_result.verdict.value,
        is_blocked=analysis_result.is_blocked,
        category_scores=[cs.model_dump(mode="json") for cs in analysis_result.category_scores],
        completed_at=analysis_result.completed_at,
    )
    db.add(analysis_model)
    await db.flush()

    for finding in analysis_result.findings:
        db.add(finding_to_model(finding, analysis_result.analysis_id))

    record_audit(
        db,
        actor="system",
        action="workflow_analyzed",
        entity_type="workflow",
        entity_id=workflow_id,
        details={
            "analysis_id": analysis_result.analysis_id,
            "risk_score": analysis_result.score,
            "verdict": analysis_result.verdict.value,
            "findings_count": len(analysis_result.findings),
        },
    )

    return analysis_result.model_dump(mode="json")


@router.get("/{workflow_id}/analysis")
async def read_latest_analysis(
    workflow_id: str,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Fetch the latest analysis for a workflow."""

    analysis = await get_latest_analysis(db, workflow_id)

    if not analysis:
        raise HTTPException(status_code=404, detail=ErrorResponse.make(
            "NOT_FOUND", f"No analysis found for workflow '{workflow_id}'"
        ).model_dump())

    findings = await get_findings(db, analysis.id)

    return {
        "analysis_id": analysis.id,
        "workflow_id": analysis.workflow_id,
        "workflow_version_id": analysis.workflow_version_id,
        "score": analysis.score,
        "assurance_score": 100 - analysis.score,
        "verdict": analysis.verdict,
        "is_blocked": analysis.is_blocked,
        "policy_version": analysis.policy_version,
        "rule_set_version": analysis.rule_set_version,
        "status": analysis.status,
        "category_scores": analysis.category_scores,
        "findings": [finding_to_dict(f) for f in findings],
        "completed_at": iso_utc(analysis.completed_at),
    }


@router.post("/{workflow_id}/what-if")
async def what_if_simulation(
    workflow_id: str,
    request: WhatIfRequest,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Run a what-if simulation — NEVER mutates the saved workflow."""

    # Load latest version
    version = await get_latest_version(db, workflow_id)

    if not version:
        raise HTTPException(status_code=404, detail=ErrorResponse.make(
            "NOT_FOUND", f"Workflow '{workflow_id}' not found"
        ).model_dump())

    workflow = WorkflowInput.model_validate(version.payload)
    existing = await get_latest_analysis(db, workflow_id)

    if existing:
        baseline = AnalysisResult(
            analysis_id=existing.id,
            workflow_id=workflow_id,
            workflow_version_id=version.id,
            policy_version=existing.policy_version,
            rule_set_version=existing.rule_set_version,
            status=AnalysisStatus(existing.status),
            score=existing.score,
            verdict=Verdict(existing.verdict),
            is_blocked=existing.is_blocked,
            category_scores=[CategoryScore(**cs) for cs in existing.category_scores or []],
            findings=[finding_from_model(f) for f in await get_findings(db, existing.id)],
        )
    else:
        # Run analysis fresh as baseline
        try:
            baseline = await analyze_workflow(
                workflow=workflow,
                workflow_id=workflow_id,
                workflow_version_id=version.id,
                run_agents=False,
            )
        except InvalidWorkflowGraphError as e:
            raise HTTPException(status_code=422, detail=ErrorResponse.make(
                "INVALID_GRAPH", str(e)
            ).model_dump()) from e

    simulation = await simulate_what_if(
        original_workflow=workflow,
        operations=[op.model_dump(mode="json") for op in request.operations],
        original_analysis=baseline,
        workflow_id=workflow_id,
        workflow_version_id=version.id,
    )

    record_audit(
        db,
        actor="system",
        action="what_if_simulated",
        entity_type="workflow",
        entity_id=workflow_id,
        details={
            "operations": len(request.operations),
            "assurance_score_delta": simulation["assurance_score_delta"],
            "graph_valid": simulation["graph_valid"],
        },
    )
    return simulation


@router.post("/{workflow_id}/decision", status_code=status.HTTP_201_CREATED)
async def record_decision(
    workflow_id: str,
    decision: Decision,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Record a reviewer decision — does NOT deploy."""
    analysis = await db.get(AnalysisModel, decision.analysis_id)
    if analysis is None or analysis.workflow_id != workflow_id:
        raise HTTPException(status_code=404, detail=ErrorResponse.make(
            "NOT_FOUND",
            f"Analysis '{decision.analysis_id}' not found for workflow '{workflow_id}'",
        ).model_dump())

    model = DecisionModel(
        id=decision.decision_id,
        workflow_id=workflow_id,
        analysis_id=decision.analysis_id,
        choice=decision.choice.value,
        notes=decision.notes,
        actor=decision.actor,
    )
    db.add(model)
    record_audit(
        db,
        actor=decision.actor,
        action="reviewer_decision_recorded",
        entity_type="workflow",
        entity_id=workflow_id,
        details={
            "decision_id": decision.decision_id,
            "analysis_id": decision.analysis_id,
            "choice": decision.choice.value,
            "verdict_at_decision": analysis.verdict,
        },
    )

    return {"decision_id": decision.decision_id, "choice": decision.choice.value}
