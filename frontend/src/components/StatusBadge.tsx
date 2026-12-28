import React from "react";
import { FindingSource, Severity, Verdict } from "../types";

interface StatusBadgeProps {
  type: "verdict" | "severity" | "source";
  value: Verdict | Severity | FindingSource;
}

const BADGES: Record<StatusBadgeProps["type"], Record<string, { className: string; label: string }>> = {
  verdict: {
    BLOCKED: { className: "badge-blocked", label: "Blocked" },
    HIGH_RISK: { className: "badge-high-risk", label: "High risk" },
    NEEDS_REVIEW: { className: "badge-needs-review", label: "Needs review" },
    PASS: { className: "badge-pass", label: "Pass" },
    INSUFFICIENT_EVIDENCE: { className: "badge-needs-review", label: "Insufficient evidence" },
  },
  severity: {
    critical: { className: "badge-blocked", label: "Critical" },
    high: { className: "badge-high-risk", label: "High" },
    medium: { className: "badge-needs-review", label: "Medium" },
    low: { className: "badge-pass", label: "Low" },
  },
  source: {
    agent: { className: "badge-advisory", label: "Advisory" },
    scanner: { className: "badge-high-risk", label: "Scanner" },
    rule: { className: "badge-rule", label: "Rule" },
  },
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ type, value }) => {
  const badge = BADGES[type][value];
  return <span className={`badge ${badge?.className ?? ""}`}>{badge?.label ?? value}</span>;
};
