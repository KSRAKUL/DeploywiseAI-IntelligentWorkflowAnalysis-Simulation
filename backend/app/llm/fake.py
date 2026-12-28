"""
FakeLLM — Controlled JSON responses for testing.
Returns deterministic, schema-valid agent responses for unit/integration tests.
"""
from __future__ import annotations

import json
import uuid

from app.llm.provider import LLMProvider

FAKE_RESPONSES: dict[str, list[dict]] = {
    "security": [
        {
            "finding_id": "fake-security-001",
            "source": "agent",
            "rule_id": "A-SEC-01",
            "rule_version": "1.0.0",
            "category": "security",
            "severity": "medium",
            "blocking": False,
            "stage_ids": [],
            "title": "Advisory: Consider secrets scanning",
            "evidence": "No secrets_scan stage detected. Recommend adding secrets scanning.",
            "why_it_matters": "Secrets accidentally committed can be exploited if deployed.",
            "recommended_fix": "Add a secrets_scan stage alongside or after security_scan.",
            "verification_criteria": "A secrets_scan stage runs before production.",
            "confidence": "medium",
            "advisory": True,
        }
    ],
    "qa": [
        {
            "finding_id": "fake-qa-001",
            "source": "agent",
            "rule_id": "A-QA-01",
            "rule_version": "1.0.0",
            "category": "testing",
            "severity": "low",
            "blocking": False,
            "stage_ids": [],
            "title": "Advisory: Consider adding integration tests",
            "evidence": "No integration_test stage detected in this workflow.",
            "why_it_matters": "Integration tests catch issues that unit tests miss.",
            "recommended_fix": "Add integration_test stage after unit_test.",
            "verification_criteria": "An integration_test stage exists in the workflow.",
            "confidence": "medium",
            "advisory": True,
        }
    ],
    "dependency": [],
    "operations": [],
    "recommendation": [],
}


# A canned observation only applies when the workflow lacks the stage it recommends
_SUPPRESSED_BY_STAGE = {"security": "secrets_scan", "qa": "integration_test"}

_ROLE_MARKERS = {
    "security": "Security Reviewer",
    "qa": "QA Assurance Reviewer",
    "dependency": "Dependency Reviewer",
    "operations": "Operations Resilience Reviewer",
    "recommendation": "Recommendation Summarizer",
}


class FakeLLM(LLMProvider):
    """
    Offline provider: canned, schema-valid advisory output with no network calls.

    The reviewer role is read from the system prompt unless one is given explicitly.
    """

    def __init__(self, role: str | None = None) -> None:
        self._role = role

    async def complete(
        self, system_prompt: str, user_prompt: str, *, json_output: bool = True
    ) -> str:
        """Return the canned response for the requested reviewer role."""
        if not json_output:
            return ""
        role = self._role or next(
            (name for name, marker in _ROLE_MARKERS.items() if marker in system_prompt), ""
        )
        stage_type = _SUPPRESSED_BY_STAGE.get(role)
        if stage_type and f'"type": "{stage_type}"' in user_prompt:
            return "[]"
        findings = [{**f, "finding_id": str(uuid.uuid4())} for f in FAKE_RESPONSES.get(role, [])]
        return json.dumps(findings)

    async def health_check(self) -> bool:
        """The offline provider is always available."""
        return True

    @property
    def provider_name(self) -> str:
        return "fake"
