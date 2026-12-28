"""
Deploywise AI — CI/CD Workflow & Manifest Ingestion Parser.
Converts GitHub Actions YAML, GitLab CI, and deployment manifests into normalized WorkflowGraph models.
"""
from __future__ import annotations

import json
import re

import yaml

from app.core.schemas import (
    BlastRadius,
    ChangeType,
    Environment,
    Stage,
    StageType,
    WorkflowInput,
    WorkflowMetadata,
)

_SANITIZE_RE = re.compile(r"[^a-z0-9_-]")


def _sanitize_stage_id(raw_id: str) -> str:
    """Sanitize any arbitrary string into a valid stage ID (lowercase, alphanumeric, dash/underscore, <=40 chars)."""
    cleaned = _SANITIZE_RE.sub("-", raw_id.lower().strip())
    cleaned = re.sub(r"-+", "-", cleaned).strip("-")
    if not cleaned:
        cleaned = "stage"
    return cleaned[:40]


# Checked in order: the first matching group wins, so specific controls precede generic verbs.
_STAGE_KEYWORDS: list[tuple[StageType, str]] = [
    (StageType.DEPENDENCY_CHECK, r"dependency|dependencies|dependabot|osv|(npm|pip|yarn|pnpm)[ -]audit"),
    (StageType.SECRETS_SCAN, r"secrets?[ _-]?scan|gitleaks|trufflehog|gitguardian"),
    (StageType.SECURITY_SCAN, r"security|semgrep|trivy|snyk|bandit|codeql|sast|audit"),
    (StageType.APPROVAL, r"approvals?|approve|gate|promote|manual|sign-?off"),
    (StageType.ROLLBACK_PLAN, r"rollback|revert"),
    (StageType.STAGING_VALIDATION, r"(staging|pre-?prod)\W+(\w+\W+)?(validat\w*|verif\w*|smoke|tests?|e2e)"),
    (StageType.STAGING_VALIDATION, r"(validat\w*|verif\w*|smoke|tests?|e2e)\W+(\w+\W+)?(staging|pre-?prod)"),
    (StageType.STAGING_DEPLOY, r"staging|pre-?prod"),
    (StageType.MONITORING_CHECK, r"monitor(ing)?|health([ _-]?check)?|probe|smoke"),
    (StageType.INTEGRATION_TEST, r"integration|e2e|cypress|playwright"),
    (StageType.UNIT_TEST, r"tests?|unit|pytest|jest|vitest|junit"),
    (StageType.DEPLOY_PRODUCTION, r"deploy(ment)?|release|prod(uction)?|publish|rollout"),
    (StageType.BUILD, r"build|compile|package|docker|bundle"),
]
_STAGE_PATTERNS = [
    (stage_type, re.compile(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])"))
    for stage_type, pattern in _STAGE_KEYWORDS
]


def _match_stage_type(text: str) -> StageType | None:
    normalized = text.lower().replace("_", " ")
    for stage_type, pattern in _STAGE_PATTERNS:
        if pattern.search(normalized):
            return stage_type
    return None


def _classify_stage(identity: str, commands: str, environment: str = "") -> StageType:
    """
    Classify a job from its name first and its commands only as a fallback.

    A job called "deploy" that also runs a health check is still a deployment; matching
    all text at once would hide it from the production rules.
    """
    by_name = _match_stage_type(identity)
    if by_name is not None:
        return by_name
    if re.search(r"\bprod(uction)?\b", environment.lower()):
        return StageType.DEPLOY_PRODUCTION
    return _match_stage_type(f"{environment} {commands}") or StageType.CUSTOM


def parse_github_actions_yaml(content: str, workflow_name: str | None = None) -> WorkflowInput:
    """Parse a GitHub Actions workflow YAML file into a Deploywise WorkflowInput."""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML format in GitHub Actions workflow: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("GitHub Actions workflow YAML must define a root object.")

    jobs = data.get("jobs")
    if not jobs or not isinstance(jobs, dict):
        raise ValueError("GitHub Actions workflow does not contain any valid 'jobs' definitions.")

    wf_name = workflow_name or data.get("name") or "GitHub Actions Workflow"

    # Map raw job keys to sanitized unique IDs
    id_map: dict[str, str] = {}
    used_ids: set[str] = set()

    for raw_id in jobs:
        cand = _sanitize_stage_id(str(raw_id))
        suffix = 1
        final_id = cand
        while final_id in used_ids:
            final_id = f"{cand[:35]}-{suffix}"
            suffix += 1
        id_map[raw_id] = final_id
        used_ids.add(final_id)

    stages: list[Stage] = []
    has_prod = False

    for raw_job_id, job_data in jobs.items():
        if not isinstance(job_data, dict):
            continue

        stage_id = id_map[raw_job_id]
        job_name = str(job_data.get("name") or raw_job_id)

        # Resolve dependencies
        raw_needs = job_data.get("needs", [])
        if isinstance(raw_needs, str):
            raw_needs = [raw_needs]
        elif not isinstance(raw_needs, list):
            raw_needs = []

        depends_on = [id_map[n] for n in raw_needs if n in id_map]

        # Inspect steps and environment to classify StageType
        env_value = job_data.get("environment") or ""
        env_field = str(env_value.get("name", "") if isinstance(env_value, dict) else env_value)
        steps = job_data.get("steps") or []
        step_text = ""
        has_continue_on_error = bool(job_data.get("continue-on-error", False))

        if isinstance(steps, list):
            for step in steps:
                if isinstance(step, dict):
                    if step.get("continue-on-error"):
                        has_continue_on_error = True
                    step_text += f" {step.get('name', '')} {step.get('uses', '')} {step.get('run', '')}".lower()

        stage_type = _classify_stage(f"{job_name} {raw_job_id}", step_text, env_field)
        has_prod = has_prod or stage_type == StageType.DEPLOY_PRODUCTION

        stages.append(
            Stage(
                id=stage_id,
                name=job_name[:200],
                type=stage_type,
                owner="devops" if stage_type in (StageType.DEPLOY_PRODUCTION, StageType.APPROVAL) else None,
                depends_on=depends_on,
                continue_on_failure=has_continue_on_error,
                skippable=has_continue_on_error,
            )
        )

    if not stages:
        raise ValueError("Could not extract any stages from GitHub Actions workflow.")

    return WorkflowInput(
        name=wf_name[:200],
        schema_version="1.0",
        environment=Environment.PRODUCTION if has_prod else Environment.DEVELOPMENT,
        change_type=ChangeType.STANDARD,
        stages=stages,
        metadata=WorkflowMetadata(
            blast_radius=BlastRadius.HIGH if has_prod else BlastRadius.MEDIUM,
            dependencies_changed=False,
        ),
    )


_GITLAB_RESERVED_KEYS = {
    "default", "image", "services", "variables", "cache", "include", "workflow", "spec", "stages",
}


def parse_gitlab_ci_yaml(content: str, workflow_name: str | None = None) -> WorkflowInput:
    """Parse a GitLab CI YAML file into a Deploywise WorkflowInput."""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid GitLab CI YAML format: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("GitLab CI YAML must define a root dictionary.")

    wf_name = workflow_name or "GitLab CI Workflow"
    job_entries = {
        str(k): v
        for k, v in data.items()
        if isinstance(v, dict) and not str(k).startswith(".") and k not in _GITLAB_RESERVED_KEYS
    }

    if not job_entries:
        raise ValueError("No jobs found in GitLab CI configuration.")

    id_map: dict[str, str] = {}
    used_ids: set[str] = set()
    for raw_id in job_entries:
        cand = _sanitize_stage_id(str(raw_id))
        suffix = 1
        final_id = cand
        while final_id in used_ids:
            final_id = f"{cand[:35]}-{suffix}"
            suffix += 1
        id_map[raw_id] = final_id
        used_ids.add(final_id)

    stages: list[Stage] = []
    has_prod = False

    # Without "needs", a GitLab job waits for every job of the nearest earlier stage
    declared = data.get("stages")
    stage_order = (
        [str(x) for x in declared]
        if isinstance(declared, list)
        else [".pre", "build", "test", "deploy", ".post"]
    )
    jobs_by_stage: dict[str, list[str]] = {}
    for raw_id, job_data in job_entries.items():
        jobs_by_stage.setdefault(str(job_data.get("stage", "test")), []).append(raw_id)

    def previous_stage_jobs(stage_name: str) -> list[str]:
        if stage_name not in stage_order:
            return []
        for earlier in reversed(stage_order[: stage_order.index(stage_name)]):
            if jobs_by_stage.get(earlier):
                return jobs_by_stage[earlier]
        return []

    for raw_id, job_data in job_entries.items():
        stage_id = id_map[raw_id]
        stage_name = str(job_data.get("stage", "test"))
        raw_script = job_data.get("script", "")
        script = " ".join(map(str, raw_script)) if isinstance(raw_script, list) else str(raw_script)
        env_value = job_data.get("environment") or ""
        env_field = str(env_value.get("name", "") if isinstance(env_value, dict) else env_value)

        stage_type = _match_stage_type(raw_id) or _classify_stage(stage_name, script, env_field)
        has_prod = has_prod or stage_type == StageType.DEPLOY_PRODUCTION

        needs = job_data.get("needs")
        if isinstance(needs, list):
            targets = [str(n.get("job") if isinstance(n, dict) else n) for n in needs]
        else:
            targets = previous_stage_jobs(stage_name)
        dep_ids = [id_map[t] for t in targets if t in id_map]

        stages.append(
            Stage(
                id=stage_id,
                name=raw_id[:200],
                type=stage_type,
                depends_on=dep_ids,
                continue_on_failure=bool(job_data.get("allow_failure", False)),
                skippable=bool(job_data.get("allow_failure", False)),
            )
        )

    return WorkflowInput(
        name=wf_name[:200],
        schema_version="1.0",
        environment=Environment.PRODUCTION if has_prod else Environment.DEVELOPMENT,
        change_type=ChangeType.STANDARD,
        stages=stages,
        metadata=WorkflowMetadata(
            blast_radius=BlastRadius.HIGH if has_prod else BlastRadius.MEDIUM,
            dependencies_changed=False,
        ),
    )


def _looks_like_gitlab(content: str) -> bool:
    """GitLab jobs sit at the top level with a script; GitHub Actions nests them under "jobs"."""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError:
        return False
    return (
        isinstance(data, dict)
        and "jobs" not in data
        and any(isinstance(v, dict) and "script" in v for v in data.values())
    )


def parse_cicd_content(content: str, filename_hint: str = "workflow.yml") -> WorkflowInput:
    """Auto-detect format and parse into Deploywise WorkflowInput."""
    lower_hint = filename_hint.lower()
    if lower_hint.endswith(".json"):
        data = json.loads(content)
        return WorkflowInput.model_validate(data)

    if ".gitlab-ci" in lower_hint or _looks_like_gitlab(content):
        return parse_gitlab_ci_yaml(content)

    return parse_github_actions_yaml(content)
