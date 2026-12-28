"""
Deploywise AI — Contextual Developer Encouragement Engine.
Provides engineering-honest, professional motivational guidance for developers
without obscuring risks or altering readiness verdicts.
"""
from __future__ import annotations

from app.core.schemas import DeveloperEncouragement, Verdict


class DeveloperEncouragementService:
    """Generates outcome-aligned developer motivation and actionable guidance."""

    @staticmethod
    def generate(
        verdict: Verdict,
        is_blocked: bool,
        blocking_count: int,
        findings_count: int,
        coverage_pct: float,
        is_diagram_only: bool = False,
        is_verified_rerun: bool = False,
    ) -> DeveloperEncouragement:
        """
        Produce a motivational message that directly reflects the assessment state.
        
        Rules:
        - Never show an "all clear" message when blockers exist.
        - Encourage progress without minimizing risks.
        - Clearly signal unverified or partial evidence.
        """
        # Scenario 1: Post-remediation rerun where checks passed
        if is_verified_rerun and not is_blocked and blocking_count == 0:
            return DeveloperEncouragement(
                headline="Verification Confirmed",
                message="The selected fixes passed every safety gate in the rerun.",
                status_level="verified",
                call_to_action="Proceed to staging deployment validation or final release review.",
                action_items_count=findings_count,
            )

        # Scenario 2: Active blockers detected (Critical risk)
        if is_blocked or blocking_count > 0:
            plural = "blocker" if blocking_count == 1 else "blockers"
            return DeveloperEncouragement(
                headline="Clear Path to Production Readiness",
                message=(
                    f"{blocking_count} mandatory release {plural} must be resolved before production. "
                    "Follow the prioritized remediation plan, starting with the first item."
                ),
                status_level="blocked",
                call_to_action=f"Resolve the {blocking_count} {plural}, then run the assessment again.",
                action_items_count=blocking_count,
            )

        # Scenario 3: Needs Review / Non-blocking warnings
        if verdict in (Verdict.NEEDS_REVIEW, Verdict.HIGH_RISK) or findings_count > 0:
            return DeveloperEncouragement(
                headline="Opportunity to Strengthen Your Delivery Pipeline",
                message=(
                    f"No mandatory blockers remain. {findings_count} open {'finding' if findings_count == 1 else 'findings'} "
                    "should be reviewed before release."
                ),
                status_level="needs_attention",
                call_to_action="Review the open findings and schedule the improvements that apply.",
                action_items_count=findings_count,
            )

        # Scenario 4: Partial evidence / Diagram or document only
        if is_diagram_only or coverage_pct < 50.0:
            return DeveloperEncouragement(
                headline="Promising Baseline — Complete Evidence Needed",
                message=(
                    "You have established a valuable architectural baseline from your uploaded design. "
                    "Because static diagrams cannot execute code or verify runtime secrets, connect your repository or CI/CD pipeline to complete full assurance."
                ),
                status_level="partial_evidence",
                call_to_action="Run automated scanners against source code and CI/CD YAML to confirm production readiness.",
                action_items_count=0,
            )

        # Scenario 5: Healthy / Pass with high coverage
        return DeveloperEncouragement(
            headline="Strong Delivery Foundation",
            message=(
                "The completed checks found no open issues in this delivery workflow. "
                "Keep the quality gates, security scans and post-deployment monitoring in place as the code evolves."
            ),
            status_level="healthy",
            call_to_action="Maintain automated compliance checks on every pull request.",
            action_items_count=0,
        )
