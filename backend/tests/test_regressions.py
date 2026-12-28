"""Regression tests: each one covers a defect that shipped in an earlier version."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from httpx import AsyncClient

import app.api
from app.core.graph import build_graph
from app.core.schemas import Category, Finding, FindingSource, Severity, StageType, WorkflowInput
from app.core.scoring import InvalidWorkflowGraphError, run_all_rules
from app.ingestion.cicd_parser import parse_cicd_content
from app.ingestion.diagram_parser import DiagramWorkflowParser
from app.ingestion.project_discovery import ProjectDiscoveryEngine
from app.llm.factory import get_llm_provider
from app.reporting.pdf_generator import generate_assessment_pdf
from app.scanners.native_dependencies import scan_dependencies
from app.scanners.native_docker import scan_dockerfiles
from app.scanners.native_secrets import scan_for_secrets
from app.scanners.orchestrator import ScannerOrchestrator
from app.services.diagram_generator import WorkflowDiagramGenerator

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample_workflows"

# Assembled at runtime so secret scanners do not flag this file
FAKE_AWS_KEY = "AKIA" + "QWERTYUIOPASDFGH"


def _workflow(*stages: dict) -> WorkflowInput:
    return WorkflowInput.model_validate(
        {
            "name": "Test",
            "schema_version": "1.0",
            "environment": "production",
            "change_type": "standard",
            "metadata": {"blast_radius": "low", "dependencies_changed": False},
            "stages": [{"depends_on": [], "owner": "team", **s} for s in stages],
        }
    )


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


# --- Configuration -----------------------------------------------------------------------


def test_suite_never_uses_a_real_llm():
    assert get_llm_provider().provider_name == "fake"


def test_changes_are_committed_before_the_response_is_sent():
    """Creating and immediately analyzing a workflow used to return 404 intermittently."""
    unsafe = [
        str(path)
        for path in Path(app.api.__path__[0]).glob("*.py")
        if "Depends(get_session)" in path.read_text(encoding="utf-8")
    ]
    assert unsafe == []


# --- Samples and scoring -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("sample", "verdict", "blocked"),
    [
        ("01_bad_release.json", "BLOCKED", True),
        ("02_improved_release.json", "PASS", False),
    ],
)
async def test_sample_verdicts(client: AsyncClient, sample: str, verdict: str, blocked: bool):
    payload = json.loads((SAMPLES / sample).read_text(encoding="utf-8"))
    workflow_id = (await client.post("/workflows", json=payload)).json()["workflow_id"]
    result = (await client.post(f"/workflows/{workflow_id}/analyze")).json()
    assert (result["verdict"], result["is_blocked"]) == (verdict, blocked)
    assert result["assurance_score"] == 100 - result["score"]


def test_cyclic_workflow_is_rejected_instead_of_passing():
    workflow = _workflow(
        {"id": "a", "name": "A", "type": "build", "depends_on": ["b"]},
        {"id": "b", "name": "B", "type": "deploy_production", "depends_on": ["a"]},
    )
    with pytest.raises(InvalidWorkflowGraphError):
        run_all_rules(build_graph(workflow))


async def test_scanner_blocker_blocks_release_and_survives_rerun(client: AsyncClient):
    archive = _zip({"settings.py": f'AWS_KEY = "{FAKE_AWS_KEY}"\n'})
    response = await client.post(
        "/assessments/zip", files={"file": ("demo.zip", archive, "application/zip")}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_blocked"] and body["verdict"] == "BLOCKED"
    assert FAKE_AWS_KEY not in response.text

    rerun = (await client.post(f"/workflows/{body['workflow_id']}/analyze")).json()
    assert any(f["source"] == "scanner" and f["blocking"] for f in rerun["findings"])

    stored = (await client.get(f"/assessments/{body['assessment_id']}")).json()
    assert stored["scanner_results"]


def test_a_parallel_job_does_not_invalidate_the_graph():
    graph = build_graph(
        _workflow(
            {"id": "lint", "name": "Lint", "type": "custom"},
            {"id": "prod", "name": "Prod", "type": "deploy_production"},
        )
    )
    assert graph.is_valid()
    assert [e.code for e in graph.errors] == ["DISCONNECTED_STAGES"]


# --- CI/CD parsing -----------------------------------------------------------------------


def test_job_name_outranks_step_commands():
    workflow = parse_cicd_content(
        """
name: Release
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps: [{run: npm run build}]
  deploy:
    needs: build
    runs-on: ubuntu-latest
    steps: [{run: ./deploy.sh}, {run: ./health-check.sh}]
""",
        filename_hint="release.yml",
    )
    assert [s.type for s in workflow.stages] == [StageType.BUILD, StageType.DEPLOY_PRODUCTION]


def test_gitlab_is_detected_and_stage_order_becomes_dependencies():
    workflow = parse_cicd_content(
        """
stages: [build, test, deploy]
compile: {stage: build, script: [make]}
unit: {stage: test, script: [make test]}
ship: {stage: deploy, script: [make ship], environment: production}
""",
        filename_hint="pipeline.yml",
    )
    stages = {s.name: s for s in workflow.stages}
    assert stages["ship"].type == StageType.DEPLOY_PRODUCTION
    assert stages["ship"].depends_on == [stages["unit"].id]
    assert stages["unit"].depends_on == [stages["compile"].id]


def test_discovery_prefers_the_workflow_that_reaches_production(tmp_path: Path):
    folder = tmp_path / ".github" / "workflows"
    folder.mkdir(parents=True)
    (folder / "a_lint.yml").write_text(
        "name: Lint\non: push\njobs: {lint: {steps: [{run: ruff}]}}", encoding="utf-8"
    )
    (folder / "z_release.yml").write_text(
        "name: Release\non: push\njobs: {deploy: {steps: [{run: ship}]}}", encoding="utf-8"
    )
    _, workflow, inferred = ProjectDiscoveryEngine().inspect_workspace(tmp_path, project_name="demo")
    assert workflow.name == "Release"
    assert inferred is False


def test_discovery_marks_a_missing_pipeline_as_inferred(tmp_path: Path):
    (tmp_path / "main.py").write_text("print()", encoding="utf-8")
    _, _, inferred = ProjectDiscoveryEngine().inspect_workspace(tmp_path, project_name="demo")
    assert inferred is True


# --- Scanners ----------------------------------------------------------------------------


def test_secret_never_appears_in_a_finding(tmp_path: Path):
    (tmp_path / "config.py").write_text(f'KEY = "{FAKE_AWS_KEY}"\n', encoding="utf-8")
    findings = scan_for_secrets(tmp_path)
    assert findings
    assert all(FAKE_AWS_KEY not in f.model_dump_json() for f in findings)


def test_docker_scanner_understands_multistage_builds(tmp_path: Path):
    (tmp_path / "Dockerfile").write_text(
        "FROM --platform=linux/amd64 node:22-alpine AS build\n"
        "RUN npm ci\n"
        "FROM build AS final\n"
        "USER node\n"
        "HEALTHCHECK CMD true\n",
        encoding="utf-8",
    )
    assert scan_dockerfiles(tmp_path) == []


def test_generated_directories_are_skipped(tmp_path: Path):
    folder = tmp_path / "node_modules" / "pkg"
    folder.mkdir(parents=True)
    (folder / "Dockerfile").write_text("FROM node\n", encoding="utf-8")
    (folder / "package.json").write_text('{"dependencies": {"x": "*"}}', encoding="utf-8")
    assert scan_dockerfiles(tmp_path) == []
    assert scan_dependencies(tmp_path) == []


def test_nested_manifests_are_scanned(tmp_path: Path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    findings = scan_dependencies(tmp_path)
    assert [f.file_path for f in findings] == ["backend/requirements.txt"]


def test_unreadable_external_report_never_counts_as_passed(tmp_path: Path, monkeypatch):
    class Broken:
        stdout = "usage: tool [options]"
        returncode = 2

    monkeypatch.setattr("app.scanners.orchestrator.shutil.which", lambda tool: tool)
    monkeypatch.setattr("app.scanners.orchestrator.subprocess.run", lambda *a, **k: Broken())
    _, results, coverage = ScannerOrchestrator().run_all_scans(tmp_path)
    assert all(r.status.value == "unsupported" for r in results if not r.scanner_name.startswith("Native"))
    assert coverage.executed_checks == 3


# --- Diagrams ----------------------------------------------------------------------------


def test_unreadable_diagram_is_reported_as_assumed_not_observed():
    _, observed, inferred, _, _ = DiagramWorkflowParser().parse_image_or_document(
        b"<svg><text>hello</text></svg>", filename="empty.svg"
    )
    assert not any("Observed Stage" in fact for fact in observed)
    assert any("Assumed stage" in item for item in inferred)


def test_mermaid_output_escapes_names_and_reserved_words():
    workflow = _workflow(
        {"id": "end", "name": 'Build <img src=x> "q"', "type": "build"},
        {"id": "prod", "name": "Prod", "type": "deploy_production", "depends_on": ["end"]},
    )
    existing, recommended, _ = WorkflowDiagramGenerator.generate_both(workflow, [])
    for diagram in (existing, recommended):
        assert "<img" not in diagram.mermaid_code
        assert "s_end" in diagram.mermaid_code


def test_recommended_diagram_keeps_every_existing_stage():
    payload = json.loads((SAMPLES / "02_improved_release.json").read_text(encoding="utf-8"))
    workflow = WorkflowInput.model_validate(payload)
    _, recommended, diff = WorkflowDiagramGenerator.generate_both(
        workflow, run_all_rules(build_graph(workflow))
    )
    assert {s.id for s in workflow.stages} <= {n.id for n in recommended.nodes}
    assert diff == []


# --- Reports -----------------------------------------------------------------------------


def test_pdf_handles_markup_characters_and_many_long_findings():
    finding = Finding(
        finding_id="f",
        source=FindingSource.SCANNER,
        rule_id="X",
        category=Category.SECURITY,
        severity=Severity.HIGH,
        blocking=False,
        stage_ids=[],
        title="a < b & c > d",
        evidence="<unclosed " + "x " * 3000,
        why_it_matters="w",
        recommended_fix="f",
        verification_criteria="v",
    ).model_dump(mode="json")
    pdf = generate_assessment_pdf(
        {
            "assessment_id": "1",
            "project_name": "Build & <Deploy>",
            "risk_score": 0,
            "verdict": "HIGH_RISK",
            "findings": [finding] * 30,
        }
    )
    assert pdf.startswith(b"%PDF")


async def test_markdown_report_is_plain_text(client: AsyncClient, valid_workflow_dict: dict):
    workflow_id = (await client.post("/workflows", json=valid_workflow_dict)).json()["workflow_id"]
    analysis = (await client.post(f"/workflows/{workflow_id}/analyze")).json()
    report = await client.get(f"/reports/{analysis['analysis_id']}?format=md")
    assert report.status_code == 200
    assert not any(ord(char) > 0x2190 for char in report.text)
