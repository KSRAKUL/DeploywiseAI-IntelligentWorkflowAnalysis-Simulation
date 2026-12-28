"""
Deploywise AI — Security & Quality Scanner Orchestrator.
Coordinates native analyzers and optional external tools (Semgrep, Bandit, Trivy, Gitleaks,
OSV-Scanner, Checkov) and records exactly which checks ran.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.schemas import (
    AssessmentCoverage,
    Category,
    Finding,
    FindingSource,
    ScannerResult,
    ScannerStatus,
    Severity,
)
from app.scanners.native_dependencies import scan_dependencies
from app.scanners.native_docker import scan_dockerfiles
from app.scanners.native_secrets import scan_for_secrets

logger = logging.getLogger(__name__)

EXTERNAL_TIMEOUT_SECONDS = 30

NATIVE_SCANNERS: list[tuple[str, Category, Callable[[Path], list[Finding]]]] = [
    ("NativeSecretScanner", Category.SECURITY, scan_for_secrets),
    ("NativeDependencyScanner", Category.DEPENDENCY, scan_dependencies),
    ("NativeDockerScanner", Category.SECURITY, scan_dockerfiles),
]

EXTERNAL_TOOLS: list[tuple[str, Category, list[str]]] = [
    ("gitleaks", Category.SECURITY, ["dir", ".", "--report-format", "json", "--report-path", "-"]),
    ("bandit", Category.SECURITY, ["-r", ".", "-f", "json"]),
    ("semgrep", Category.SECURITY, ["scan", "--config", "auto", "--json"]),
    ("trivy", Category.SECURITY, ["fs", "--format", "json", "."]),
    ("osv-scanner", Category.DEPENDENCY, ["--json", "-r", "."]),
    ("checkov", Category.SECURITY, ["-d", ".", "-o", "json"]),
]


def _count_issues(tool: str, report: Any) -> int:
    """Count the issues in a tool's JSON report."""
    if tool == "gitleaks":
        return len(report or [])
    if tool in ("bandit", "semgrep"):
        return len(report["results"])
    if tool == "trivy":
        return sum(
            len(entry.get(kind) or [])
            for entry in report.get("Results") or []
            for kind in ("Vulnerabilities", "Misconfigurations", "Secrets")
        )
    if tool == "osv-scanner":
        return sum(
            len(package.get("vulnerabilities") or [])
            for source in report.get("results") or []
            for package in source.get("packages") or []
        )
    reports = report if isinstance(report, list) else [report]
    return sum(r.get("summary", {}).get("failed", 0) for r in reports)


def _bandit_findings(report: dict[str, Any]) -> list[Finding]:
    """Convert Bandit results into findings."""
    return [
        Finding(
            finding_id=f"BANDIT-{item.get('test_id')}-{index}",
            source=FindingSource.SCANNER,
            rule_id=str(item.get("test_id", "BANDIT")),
            category=Category.SECURITY,
            severity=Severity.HIGH if item.get("issue_severity") == "HIGH" else Severity.MEDIUM,
            blocking=False,
            stage_ids=[],
            title=f"Bandit: {item.get('issue_text')}"[:300],
            evidence=f"{item.get('filename')}:{item.get('line_number')}",
            why_it_matters="Bandit identified a potential Python security weakness.",
            recommended_fix="Refactor the code according to the Bandit recommendation.",
            verification_criteria=f"Bandit check {item.get('test_id')} must pass.",
            file_path=item.get("filename"),
            line_number=item.get("line_number"),
            tool_name="Bandit",
        )
        for index, item in enumerate(report["results"], start=1)
    ]


class ScannerOrchestrator:
    """Runs static analysis tools and reports their outcomes and coverage."""

    def run_all_scans(
        self, workspace_path: Path | str
    ) -> tuple[list[Finding], list[ScannerResult], AssessmentCoverage]:
        """Run the native scanners and every external tool installed on this host."""
        root = Path(workspace_path)
        findings: list[Finding] = []
        results: list[ScannerResult] = []

        for name, category, scan in NATIVE_SCANNERS:
            started = time.monotonic()
            native_findings = scan(root)
            findings.extend(native_findings)
            results.append(
                ScannerResult(
                    scanner_name=name,
                    category=category,
                    target=root.name,
                    status=ScannerStatus.FAILED if native_findings else ScannerStatus.PASSED,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    finding_count=len(native_findings),
                )
            )

        for tool, category, args in EXTERNAL_TOOLS:
            result, tool_findings = self._run_external(tool, category, args, root)
            findings.extend(tool_findings)
            results.append(result)

        return findings, results, self._coverage(results)

    @staticmethod
    def _run_external(
        tool: str, category: Category, args: list[str], root: Path
    ) -> tuple[ScannerResult, list[Finding]]:
        """Run one external tool. A tool whose report cannot be read never counts as passed."""

        def result(status: ScannerStatus, count: int = 0, error: str | None = None) -> ScannerResult:
            return ScannerResult(
                scanner_name=tool,
                category=category,
                target=root.name,
                status=status,
                duration_ms=int((time.monotonic() - started) * 1000),
                finding_count=count,
                error_message=error,
            )

        started = time.monotonic()
        executable = shutil.which(tool)
        if executable is None:
            message = f"Executable '{tool}' not detected on PATH in current environment."
            return result(ScannerStatus.SKIPPED_NOT_INSTALLED, error=message), []

        try:
            proc = subprocess.run(
                [executable, *args],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=EXTERNAL_TIMEOUT_SECONDS,
                check=False,
            )
            report = json.loads(proc.stdout)
            count = _count_issues(tool, report)
            tool_findings = _bandit_findings(report) if tool == "bandit" else []
        except subprocess.TimeoutExpired:
            message = f"Scanner exceeded the {EXTERNAL_TIMEOUT_SECONDS}s timeout."
            return result(ScannerStatus.TIMED_OUT, error=message), []
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("%s did not produce a readable report: %s", tool, exc)
            return result(ScannerStatus.UNSUPPORTED, error="The tool returned no readable report."), []

        return result(ScannerStatus.FAILED if count else ScannerStatus.PASSED, count), tool_findings

    @staticmethod
    def _coverage(results: list[ScannerResult]) -> AssessmentCoverage:
        """Summarize how many of the known checks actually ran."""
        passed = sum(1 for r in results if r.status == ScannerStatus.PASSED)
        failed = sum(1 for r in results if r.status == ScannerStatus.FAILED)
        executed = passed + failed
        return AssessmentCoverage(
            total_checks=len(results),
            executed_checks=executed,
            passed_checks=passed,
            failed_checks=failed,
            skipped_checks=len(results) - executed,
            coverage_percentage=round(executed / len(results) * 100.0, 1),
        )
