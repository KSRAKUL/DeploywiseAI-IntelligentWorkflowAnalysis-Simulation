"""Reports & Policy API Routers — Deploywise AI."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.policy import get_default_policy
from app.core.timeutils import iso_utc
from app.db.models import AnalysisModel, WorkflowModel
from app.db.repository import finding_to_dict, get_findings
from app.db.session import get_session
from app.reporting.pdf_generator import generate_assessment_pdf
from app.services.assessment_reader import load_assessment

reports_router = APIRouter(prefix="/reports", tags=["reports"])
policy_router = APIRouter(prefix="/policy", tags=["policy"])


def _not_found(analysis_id: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"error": {"code": "NOT_FOUND", "message": f"Analysis '{analysis_id}' not found"}},
    )


@reports_router.get("/{analysis_id}", response_model=None)
async def get_report(
    analysis_id: str,
    format: str = Query(default="json", pattern="^(json|md)$"),
    db: AsyncSession = Depends(get_session, scope="function"),
) -> dict[str, Any] | PlainTextResponse:
    """Export analysis report in JSON or Markdown format."""
    analysis = await db.get(AnalysisModel, analysis_id)
    if not analysis:
        raise _not_found(analysis_id)

    findings = [finding_to_dict(f) for f in await get_findings(db, analysis_id)]
    workflow = await db.get(WorkflowModel, analysis.workflow_id)
    report = {
        "report_version": "2.0",
        "analysis_id": analysis.id,
        "project_name": workflow.name if workflow else "Software Delivery Workflow",
        "workflow_id": analysis.workflow_id,
        "policy_version": analysis.policy_version,
        "rule_set_version": analysis.rule_set_version,
        "risk_score": analysis.score,
        "assurance_score": 100 - analysis.score,
        "verdict": analysis.verdict,
        "is_blocked": analysis.is_blocked,
        "status": analysis.status,
        "category_scores": analysis.category_scores or [],
        "findings_summary": {
            "total": len(findings),
            "rule_based": sum(1 for f in findings if f["source"] == "rule"),
            "scanner_based": sum(1 for f in findings if f["source"] == "scanner"),
            "advisory": sum(1 for f in findings if f["source"] == "agent"),
            "blocking": sum(1 for f in findings if f["blocking"]),
        },
        "findings": findings,
        "completed_at": iso_utc(analysis.completed_at),
        "created_at": iso_utc(analysis.created_at),
    }
    if format == "json":
        return report
    return PlainTextResponse(_render_markdown(report), media_type="text/markdown")


def _render_markdown(report: dict[str, Any]) -> str:
    """Render the JSON report as Markdown."""
    summary = report["findings_summary"]
    lines = [
        "# Deploywise AI — Project Assessment Report",
        "",
        f"> **Assessment ID:** `{report['analysis_id']}`",
        ">",
        f"> **Project:** {report['project_name']}",
        ">",
        f"> **Completed:** {report['completed_at'] or 'N/A'}",
        "",
        "## Executive Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| **Verdict** | {report['verdict'].replace('_', ' ')} |",
        f"| **Release Blocked** | {'Yes' if report['is_blocked'] else 'No'} |",
        f"| **Assurance Score** | {report['assurance_score']:g} / 100 |",
        f"| **Risk Score** | {report['risk_score']:g} / 100 |",
        f"| **Total Findings** | {summary['total']} ({summary['rule_based']} rule, "
        f"{summary['scanner_based']} scanner, {summary['advisory']} advisory) |",
        f"| **Blocking Findings** | {summary['blocking']} |",
        "",
        "## Risk Category Breakdown",
        "",
        "| Category | Raw Score | Weight | Weighted Score | Violations |",
        "|----------|-----------|--------|----------------|------------|",
    ]
    for cs in report["category_scores"]:
        lines.append(
            f"| {cs.get('category', '').title()} | {cs.get('raw_score', 0):.1f} | "
            f"{cs.get('weight', 0) * 100:.0f}% | {cs.get('weighted_score', 0):.2f} pts | "
            f"{cs.get('finding_count', 0)} |"
        )

    sections = [
        ("rule", "Deterministic Rule Findings", "No deterministic rule violations identified."),
        ("scanner", "Scanner Findings", None),
        ("agent", "Advisory Observations", None),
    ]
    for source, heading, empty_text in sections:
        items = [f for f in report["findings"] if f["source"] == source]
        if not items and empty_text is None:
            continue
        lines += ["", f"## {heading} ({len(items)})", ""]
        if source == "agent":
            lines += ["> Advisory only. These never affect the risk score or verdict.", ""]
        if not items:
            lines.append(f"*{empty_text}*")
        for f in items:
            blocking = " (blocking)" if f["blocking"] else ""
            lines += [
                f"### [{f['rule_id']}] {f['title']}",
                "",
                f"- **Severity:** {f['severity'].title()}{blocking}",
                f"- **Category:** {f['category'].title()}",
            ]
            if f["stage_ids"]:
                lines.append(f"- **Affected stages:** `{', '.join(f['stage_ids'])}`")
            lines += [
                f"- **Evidence:** {f['evidence']}",
                f"- **Why it matters:** {f['why_it_matters']}",
                f"- **Recommended fix:** {f['recommended_fix']}",
                f"- **Verification:** {f['verification_criteria']}",
                "",
            ]

    lines += [
        "",
        "## Reproducibility",
        "",
        f"- **Policy version:** `{report['policy_version']}`",
        f"- **Rule set version:** `{report['rule_set_version']}`",
        f"- **Workflow ID:** `{report['workflow_id']}`",
        "",
    ]
    return "\n".join(lines)


@reports_router.get("/{analysis_id}/pdf")
async def download_pdf_report(
    analysis_id: str,
    db: AsyncSession = Depends(get_session, scope="function"),
) -> Response:
    """Generate and download the PDF assessment report."""
    payload = await load_assessment(db, analysis_id)
    if payload is None:
        raise _not_found(analysis_id)

    pdf_bytes = await asyncio.to_thread(generate_assessment_pdf, payload)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="Deploywise_Assessment_{analysis_id[:8]}.pdf"',
        },
    )


@policy_router.get("")
async def get_policy() -> dict:
    """Return current policy weights, thresholds, and rule versions."""
    policy = get_default_policy()
    return {
        "policy_version": policy.policy_version,
        "rule_set_version": policy.rule_set_version,
        "category_weights": policy.category_weights,
        "severity_points": policy.severity_points,
        "category_cap": policy.category_cap,
        "verdict_thresholds": policy.verdict_thresholds,
    }
