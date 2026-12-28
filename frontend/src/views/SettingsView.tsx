import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { HealthStatus, PolicyConfig } from "../types";
import { AlertCircle, Cpu, ShieldCheck } from "lucide-react";

export const SettingsView: React.FC = () => {
  const [policy, setPolicy] = useState<PolicyConfig | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadSettings();
  }, []);

  const loadSettings = async () => {
    try {
      const [pol, hlt] = await Promise.all([api.getPolicy(), api.getHealth()]);
      setPolicy(pol);
      setHealth(hlt);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const llmAvailable = health?.llm.status === "available";
  const percent = (weight: number) => `${Math.round(weight * 100)}%`;
  const highRisk = policy?.verdict_thresholds.high_risk ?? 60;
  const review = policy?.verdict_thresholds.review ?? 30;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Policy & System Settings</h1>
          <p className="page-description">
            Scoring policy, verdict thresholds and system status. Values are read from the backend.
          </p>
        </div>
      </div>

      {error && (
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "12px 16px", marginBottom: 20, fontSize: 13, color: "var(--critical)", background: "var(--critical-bg)", border: "1px solid var(--critical-border)", borderRadius: "var(--radius-sm)" }}>
          <AlertCircle size={18} /> Could not load settings: {error}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20, alignItems: "start" }}>
        {/* System & LLM Status */}
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <Cpu size={18} color="var(--accent)" />
            <h2 style={{ fontSize: 16, fontWeight: 700 }}>System Status</h2>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13 }}>
            <div style={{ display: "flex", justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
              <span style={{ color: "var(--text-secondary)" }}>Active LLM Provider:</span>
              <span style={{ fontWeight: 600, fontFamily: "monospace" }}>{health?.llm.provider_name ?? "Unknown"}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
              <span style={{ color: "var(--text-secondary)" }}>Provider Availability:</span>
              <span className={`badge ${llmAvailable ? "badge-pass" : "badge-needs-review"}`}>{health?.llm.status ?? "unknown"}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
              <span style={{ color: "var(--text-secondary)" }}>Backend Version:</span>
              <span style={{ fontWeight: 600 }}>{health ? `v${health.version}` : "Unknown"}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", padding: "8px 0" }}>
              <span style={{ color: "var(--text-secondary)" }}>Database:</span>
              <span style={{ fontWeight: 600 }}>{health?.database ?? "Unknown"}</span>
            </div>
          </div>

          <p style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 14, lineHeight: 1.5 }}>
            The provider is configured on the server with <code>LLM_PROVIDER</code> in <code>.env</code>. Its
            output is advisory and never changes a score or verdict.
          </p>
        </div>

        {/* Frozen Policy Inspection */}
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldCheck size={18} color="var(--accent)" />
              <h2 style={{ fontSize: 16, fontWeight: 700 }}>Scoring Policy {policy ? `v${policy.policy_version}` : ""}</h2>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {/* Category Weights */}
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6 }}>
                CATEGORY WEIGHTS
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 8, fontSize: 12 }}>
                {Object.entries(policy?.category_weights ?? {}).map(([category, weight]) => (
                  <div key={category} style={{ background: "var(--bg-app)", padding: 8, borderRadius: 4 }}>
                    <div style={{ color: "var(--text-secondary)", textTransform: "capitalize" }}>{category}</div>
                    <div style={{ fontWeight: 700, fontSize: 14 }}>{percent(weight)}</div>
                  </div>
                ))}
                <div style={{ background: "var(--bg-app)", padding: 8, borderRadius: 4 }}>
                  <div style={{ color: "var(--text-secondary)" }}>Category cap</div>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{policy?.category_cap ?? "-"} pts</div>
                </div>
              </div>
            </div>

            {/* Severity Penalty Points */}
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6 }}>
                RISK POINTS PER FINDING (before category weighting)
              </div>
              <div style={{ display: "flex", gap: 10, fontSize: 12, flexWrap: "wrap" }}>
                <span className="badge badge-blocked">Critical: {policy?.severity_points.critical ?? "-"}</span>
                <span className="badge badge-high-risk">High: {policy?.severity_points.high ?? "-"}</span>
                <span className="badge badge-needs-review">Medium: {policy?.severity_points.medium ?? "-"}</span>
                <span className="badge badge-pass">Low: {policy?.severity_points.low ?? "-"}</span>
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 8 }}>
                VERDICT BY ASSURANCE SCORE (100 minus risk points)
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, fontSize: 12 }}>
                {[
                  { range: `Above ${100 - review}`, badge: "badge-pass", label: "Pass" },
                  { range: `Above ${100 - highRisk}, up to ${100 - review}`, badge: "badge-needs-review", label: "Needs review" },
                  { range: `${100 - highRisk} or lower`, badge: "badge-high-risk", label: "High risk" },
                  { range: "Any blocking finding, regardless of score", badge: "badge-blocked", label: "Blocked" },
                ].map((row) => (
                  <div key={row.label} style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 10px", background: "var(--bg-app)", borderRadius: 4 }}>
                    <span className={`badge ${row.badge}`} style={{ minWidth: 96, justifyContent: "center" }}>{row.label}</span>
                    <span>{row.range}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
