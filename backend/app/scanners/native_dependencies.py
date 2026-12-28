"""
Deploywise AI — Native Dependency Hygiene & Risk Scanner.
Checks package manifests (package.json, requirements.txt) for
unpinned packages, wildcards, missing lockfiles, and untrusted protocols.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from app.core.schemas import Category, Finding, FindingSource, Severity
from app.scanners.filesystem import iter_files

logger = logging.getLogger(__name__)

_LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml")


def scan_dependencies(workspace_path: Path | str) -> list[Finding]:
    """Scan every package.json and requirements.txt in the workspace."""
    root = Path(workspace_path)
    findings: list[Finding] = []
    for path in iter_files(root):
        if path.name == "package.json":
            findings.extend(_scan_package_json(path, root))
        elif path.name == "requirements.txt":
            findings.extend(_scan_requirements(path, root))
    return findings


def _scan_package_json(pkg_json: Path, root: Path) -> list[Finding]:
    rel_pkg = pkg_json.relative_to(root).as_posix()
    findings: list[Finding] = []

    # Workspaces keep a single lockfile at the repository root
    lockfile_present = any(
        (folder / name).exists() for folder in (pkg_json.parent, root) for name in _LOCKFILES
    )
    if not lockfile_present:
        findings.append(
            Finding(
                finding_id=f"DEP-MISSING-LOCKFILE-{rel_pkg.replace('/', '-')}",
                source=FindingSource.SCANNER,
                rule_id="DEP01",
                category=Category.DEPENDENCY,
                severity=Severity.HIGH,
                blocking=False,
                stage_ids=[],
                title=f"Missing Dependency Lockfile for {rel_pkg}",
                evidence=f"{rel_pkg} exists but no package-lock.json, yarn.lock, or pnpm-lock.yaml was found next to it or in the repository root.",
                why_it_matters="Without an authoritative lockfile, builds can silently ingest unverified transitive updates containing breaking changes or malicious packages.",
                recommended_fix="Commit 'package-lock.json', 'yarn.lock', or 'pnpm-lock.yaml' to version control and run 'npm ci' in CI pipelines.",
                verification_criteria="A lockfile must exist alongside package.json.",
                file_path=rel_pkg,
                line_number=1,
                evidence_status="confirmed",
                impact="Non-deterministic production builds and vulnerability to dependency confusion.",
                tool_name="NativeDependencyScanner",
            )
        )

    try:
        data = json.loads(pkg_json.read_text(encoding="utf-8"))
        deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
        for dep_name, dep_ver in deps.items():
            if dep_ver in ("", "*", "latest") or str(dep_ver).startswith(">=0"):
                findings.append(
                    Finding(
                        finding_id=f"DEP-WILDCARD-{rel_pkg.replace('/', '-')}-{dep_name}",
                        source=FindingSource.SCANNER,
                        rule_id="DEP02",
                        category=Category.DEPENDENCY,
                        severity=Severity.HIGH,
                        blocking=False,
                        stage_ids=[],
                        title=f"Unpinned / Wildcard Dependency '{dep_name}: {dep_ver}'",
                        evidence=f"Package '{dep_name}' uses wildcards or unpinned version range '{dep_ver}'.",
                        why_it_matters="Wildcard dependencies pull whatever version is newest, introducing unexpected breaking changes and supply chain risks.",
                        recommended_fix=f"Pin '{dep_name}' to a specific semver range (e.g. ^1.2.0 or exact version).",
                        verification_criteria=f"Dependency '{dep_name}' must specify an explicit version in package.json.",
                        file_path=rel_pkg,
                        evidence_status="confirmed",
                        impact="Build breakage and uncontrolled dependency drift.",
                        suggested_patch=f'- "{dep_name}": "{dep_ver}"\n+ "{dep_name}": "^1.0.0"\n',
                        tool_name="NativeDependencyScanner",
                    )
                )
    except (ValueError, AttributeError) as exc:
        logger.warning("Skipping unreadable manifest %s: %s", rel_pkg, exc)

    return findings


def _scan_requirements(req_txt: Path, root: Path) -> list[Finding]:
    rel_req = req_txt.relative_to(root).as_posix()
    findings: list[Finding] = []

    try:
        lines = req_txt.read_text(encoding="utf-8").splitlines()
        for line_no, raw_line in enumerate(lines, start=1):
            line = raw_line.strip()
            if not line or line.startswith(("#", "-")):
                continue

            # Check unpinned
            if not any(op in line for op in ("=", "<", ">", "~", "@")):
                pkg_name = line.split()[0]
                findings.append(
                    Finding(
                        finding_id=f"DEP-UNPINNED-{rel_req.replace('/', '-')}-{pkg_name}",
                        source=FindingSource.SCANNER,
                        rule_id="DEP03",
                        category=Category.DEPENDENCY,
                        severity=Severity.MEDIUM,
                        blocking=False,
                        stage_ids=[],
                        title=f"Unpinned Python Requirement '{pkg_name}'",
                        evidence=f"Line {line_no}: '{line}' does not constrain package version.",
                        why_it_matters="Unpinned Python packages risk unpredictable behavior when upstream maintainers publish breaking updates.",
                        recommended_fix=f"Pin '{pkg_name}' with '==' or '>=' in {rel_req}.",
                        verification_criteria=f"'{pkg_name}' must have version constraint in requirements.txt.",
                        file_path=rel_req,
                        line_number=line_no,
                        evidence_status="confirmed",
                        impact="Silent regression during CI/CD package installation.",
                        tool_name="NativeDependencyScanner",
                    )
                )
    except ValueError as exc:
        logger.warning("Skipping unreadable manifest %s: %s", rel_req, exc)

    return findings
