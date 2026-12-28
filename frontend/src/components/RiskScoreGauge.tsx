import React from "react";
import { Verdict } from "../types";
import { StatusBadge } from "./StatusBadge";

interface RiskScoreGaugeProps {
  score: number;
  verdict: Verdict;
  isBlocked: boolean;
  policyVersion?: string;
  ruleSetVersion?: string;
}

export const RiskScoreGauge: React.FC<RiskScoreGaugeProps> = ({
  score,
  verdict,
  isBlocked,
  policyVersion = "1.0.0",
  ruleSetVersion = "1.0.0",
}) => {
  const assuranceScore = Math.max(0, 100 - score);

  let color = "var(--low)";
  let bg = "var(--low-bg)";
  if (isBlocked || verdict === "BLOCKED") {
    color = "var(--critical)";
    bg = "var(--critical-bg)";
  } else if (verdict === "HIGH_RISK") {
    color = "var(--high)";
    bg = "var(--high-bg)";
  } else if (verdict !== "PASS") {
    color = "var(--medium)";
    bg = "var(--medium-bg)";
  }

  return (
    <div className="card" style={{ display: "flex", alignItems: "center", gap: 24, padding: "20px 24px" }}>
      <div
        className="score-circle"
        style={{
          borderColor: color,
          color: color,
          backgroundColor: bg,
        }}
      >
        <span>{assuranceScore}</span>
        <span style={{ fontSize: 10, fontWeight: 600, color: "var(--text-muted)", marginTop: -4 }}>/ 100</span>
      </div>

      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 6 }}>
          <span style={{ fontSize: 18, fontWeight: 700, color: "var(--text-primary)" }}>
            Assurance score
          </span>
          <StatusBadge type="verdict" value={verdict} />
        </div>
        <p style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.4 }}>
          {isBlocked ? (
            <span style={{ color: "var(--critical)", fontWeight: 600 }}>
              Release is blocked by at least one mandatory finding, regardless of score.
            </span>
          ) : assuranceScore === 100 ? (
            <span style={{ color: "var(--low)", fontWeight: 600 }}>Every workflow rule is satisfied.</span>
          ) : verdict === "PASS" ? (
            <span>The release meets policy. Review the remaining findings.</span>
          ) : verdict === "NEEDS_REVIEW" ? (
            <span>No blockers, but the open findings need a review before release.</span>
          ) : (
            <span>High delivery risk. Resolve the findings before release.</span>
          )}
        </p>
        <div style={{ display: "flex", gap: 16, marginTop: 8, fontSize: 11, color: "var(--text-muted)" }}>
          <span>Risk Deductions: {score} pts</span>
          <span>Policy: v{policyVersion}</span>
          <span>Ruleset: v{ruleSetVersion}</span>
        </div>
      </div>
    </div>
  );
};
