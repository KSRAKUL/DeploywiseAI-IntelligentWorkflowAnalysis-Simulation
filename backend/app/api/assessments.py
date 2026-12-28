"""
Deploywise AI — Project Ingestion & Assessment API Endpoints.
Supports GitHub repository URL, ZIP archive upload, CI/CD YAML, and diagram inputs.
"""
from __future__ import annotations

import zipfile
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ProjectAssessmentResponse
from app.core.timeutils import iso_utc
from app.db.models import AnalysisModel, AssessmentSnapshotModel, WorkflowModel
from app.db.repository import get_findings, get_latest_analysis
from app.db.session import get_session
from app.services.assessment_reader import load_assessment
from app.services.project_assessment import ProjectAssessmentService

router = APIRouter(prefix="/assessments", tags=["assessments"])


# Problems caused by the submitted input. Anything else is a server fault and returns 500.
INGESTION_ERRORS = (ValueError, RuntimeError, TimeoutError, zipfile.BadZipFile)


def _ingestion_error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=400, detail={"error": {"code": "INGESTION_ERROR", "message": str(exc)}}
    )


class GitHubAssessmentRequest(BaseModel):
    repo_url: str
    branch: str | None = None


class CICDAssessmentRequest(BaseModel):
    content: str
    filename_hint: str = "workflow.yml"


@router.post("/github", response_model=ProjectAssessmentResponse)
async def assess_github(
    payload: GitHubAssessmentRequest,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> ProjectAssessmentResponse:
    """Assess a GitHub repository by URL."""
    service = ProjectAssessmentService(db)
    try:
        return await service.assess_github_repo(payload.repo_url, branch=payload.branch)
    except INGESTION_ERRORS as exc:
        raise _ingestion_error(exc) from exc


@router.post("/zip", response_model=ProjectAssessmentResponse)
async def assess_zip(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_session, scope="function"),
) -> ProjectAssessmentResponse:
    """Assess an uploaded ZIP archive containing project source code."""
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail={"error": {"code": "INVALID_FILE_TYPE", "message": "Only .zip files are supported."}})

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"error": {"code": "PAYLOAD_TOO_LARGE", "message": "ZIP archive exceeds 50 MB limit."}})

    service = ProjectAssessmentService(db)
    try:
        return await service.assess_zip_archive(content, filename=file.filename)
    except INGESTION_ERRORS as exc:
        raise _ingestion_error(exc) from exc


@router.post("/cicd", response_model=ProjectAssessmentResponse)
async def assess_cicd(
    payload: CICDAssessmentRequest,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> ProjectAssessmentResponse:
    """Assess raw CI/CD workflow YAML or JSON content."""
    service = ProjectAssessmentService(db)
    try:
        return await service.assess_cicd_content(payload.content, filename_hint=payload.filename_hint)
    except INGESTION_ERRORS as exc:
        raise _ingestion_error(exc) from exc


@router.post("/diagram", response_model=ProjectAssessmentResponse)
async def assess_diagram(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_session, scope="function"),
) -> ProjectAssessmentResponse:
    """Assess a workflow diagram or architecture document image."""
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"error": {"code": "PAYLOAD_TOO_LARGE", "message": "Diagram image exceeds 10 MB limit."}})

    service = ProjectAssessmentService(db)
    try:
        return await service.assess_diagram(content, filename=file.filename or "diagram.png")
    except INGESTION_ERRORS as exc:
        raise _ingestion_error(exc) from exc


@router.get("", response_model=list[dict])
async def list_assessments(
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
    limit: int = Query(default=20, ge=1, le=200),
) -> list[dict]:
    """List recent completed project assessments with finding counts."""
    stmt = select(AnalysisModel).order_by(AnalysisModel.created_at.desc()).limit(limit)
    res = await db.execute(stmt)
    records = res.scalars().all()

    items = []
    for r in records:
        wf = await db.get(WorkflowModel, r.workflow_id)
        snapshot = await db.get(AssessmentSnapshotModel, r.id)
        project_name = snapshot.payload.get("project_name") if snapshot else None
        findings = await get_findings(db, r.id)
        blocking_count = sum(1 for f in findings if f.blocking)
        items.append({
            "assessment_id": r.id,
            "project_name": project_name or (wf.name if wf else "Workflow"),
            "workflow_id": r.workflow_id,
            "score": r.score,
            "verdict": r.verdict,
            "is_blocked": r.is_blocked,
            "findings_count": len(findings),
            "blocking_count": blocking_count,
            "created_at": iso_utc(r.created_at),
        })
    return items


def _not_found(message: str) -> HTTPException:
    return HTTPException(
        status_code=404, detail={"error": {"code": "NOT_FOUND", "message": message}}
    )


@router.get("/by-workflow/{workflow_id}", response_model=dict)
async def get_latest_assessment_for_workflow(
    workflow_id: str,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Get the most recent assessment for a workflow."""
    analysis = await get_latest_analysis(db, workflow_id)
    assessment = await load_assessment(db, analysis.id) if analysis else None
    if assessment is None:
        raise _not_found(f"No assessment found for workflow '{workflow_id}'.")
    return assessment


@router.get("/{assessment_id}", response_model=dict)
async def get_assessment(
    assessment_id: str,
    db: Annotated[AsyncSession, Depends(get_session, scope="function")],
) -> dict:
    """Retrieve a complete assessment: findings, scanners, diagrams and roadmap."""
    assessment = await load_assessment(db, assessment_id)
    if assessment is None:
        raise _not_found(f"Assessment '{assessment_id}' not found.")
    return assessment
