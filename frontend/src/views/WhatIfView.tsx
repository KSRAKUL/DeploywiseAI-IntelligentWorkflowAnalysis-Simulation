import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { applyOperations, diffStages, remediateStages } from "../lib/remediation";
import { AnalysisResult, Finding, Stage, StageType, WhatIfOperation, WhatIfResult, WorkflowDetail } from "../types";
import { StatusBadge } from "../components/StatusBadge";
import { MermaidViewer } from "../components/MermaidViewer";
import {
  Sparkles,
  TrendingUp,
  ShieldCheck,
  Plus,
  Trash2,
  CheckCircle,
  AlertCircle,
  RotateCcw,
  Save,
  CheckCircle2,
  Wand2,
  Layers,
  ArrowLeft,
  Columns,
} from "lucide-react";

interface WhatIfViewProps {
  workflowId: string | null;
  onNavigate: (view: string, workflowId?: string) => void;
}

export const WhatIfView: React.FC<WhatIfViewProps> = ({ workflowId, onNavigate }) => {
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [latestAnalysis, setLatestAnalysis] = useState<AnalysisResult | null>(null);
  const [operations, setOperations] = useState<WhatIfOperation[]>([]);
  const [simResult, setSimResult] = useState<WhatIfResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [autoRemediating, setAutoRemediating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [diagramMode, setDiagramMode] = useState<"future" | "existing" | "side_by_side">("future");
  const [savingAsNew, setSavingAsNew] = useState(false);

  // Manual operation form state (secondary)
  const [newOpType, setNewOpType] = useState<WhatIfOperation["operation"]>("add_stage");
  const [newStageId, setNewStageId] = useState("");
  const [newStageName, setNewStageName] = useState("");
  const [newStageType, setNewStageType] = useState<StageType>("security_scan");
  const [newStageDependsOn, setNewStageDependsOn] = useState("");

  useEffect(() => {
    if (workflowId) {
      loadWorkflowAndAnalysis(workflowId);
    }
  }, [workflowId]);

  const loadWorkflowAndAnalysis = async (id: string) => {
    try {
      setLoading(true);
      setError(null);
      const wf = await api.getWorkflow(id);
      setWorkflow(wf);

      try {
        const an = await api.getLatestAnalysis(id);
        setLatestAnalysis(an);
      } catch {
        const fresh = await api.analyzeWorkflow(id);
        setLatestAnalysis(fresh);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const latestPayload = workflow?.versions?.[workflow.versions.length - 1]?.payload;
  const activeStages: Stage[] = latestPayload?.stages ?? [];

  // Plan every missing gate, then simulate the result
  const handleAutoRemediateAndSimulate = async () => {
    if (!workflowId) return;
    if (activeStages.length === 0) {
      setError("Workflow has no stages to simulate.");
      return;
    }
    setError(null);
    setSuccessMessage(null);

    const planned = diffStages(
      activeStages,
      remediateStages(activeStages, {
        dependenciesChanged: latestPayload?.metadata?.dependencies_changed,
      })
    );
    if (planned.length === 0) {
      setOperations([]);
      setSimResult(null);
      setSuccessMessage("This workflow already satisfies every workflow rule. No changes are needed.");
      return;
    }

    try {
      setAutoRemediating(true);
      setOperations(planned);
      const res = await api.simulateWhatIf(workflowId, planned);
      setSimResult(res);
      if (res.graph_valid) {
        const from = 100 - res.original_analysis.score;
        const to = 100 - res.proposed_analysis.score;
        setSuccessMessage(
          `Simulated ${planned.length} changes. Assurance score: ${from} to ${to} out of 100. Suggested owners are placeholders; confirm them before saving.`
        );
      } else {
        setError(`The proposed graph is not valid: ${res.graph_errors?.join(", ")}`);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setAutoRemediating(false);
    }
  };

  const handleRunSimulation = async () => {
    if (!workflowId) return;
    if (operations.length === 0) {
      setError("Add at least one operation, or use Auto-Remediate.");
      return;
    }

    try {
      setLoading(true);
      setError(null);
      setSuccessMessage(null);
      const res = await api.simulateWhatIf(workflowId, operations);
      setSimResult(res);
      if (!res.graph_valid) {
        setError(`The proposed graph is not valid: ${res.graph_errors?.join(", ")}`);
      } else if (res.graph_errors?.length) {
        setSuccessMessage(`Simulation finished. Note: ${res.graph_errors.join(", ")}`);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  // Queue one gate, wired in front of production together with anything already queued
  const handleAddPreset = (gate: "security_scan" | "approval" | "rollback_plan" | "monitoring_check") => {
    const current = applyOperations(activeStages, operations);
    const planned = remediateStages(current, { only: [gate] });
    if (diffStages(current, planned).length === 0) {
      setError("That gate already protects production, or this workflow has no production stage.");
      return;
    }
    setError(null);
    setSimResult(null);
    setOperations(diffStages(activeStages, planned));
  };

  const handleAddCustomOperation = () => {
    if (newOpType === "add_stage") {
      if (!newStageId.trim() || !newStageName.trim()) {
        setError("Stage ID and Name are required.");
        return;
      }
      const cleanId = newStageId.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_");
      const op: WhatIfOperation = {
        operation: "add_stage",
        stage: {
          id: cleanId,
          name: newStageName.trim(),
          type: newStageType,
          owner: "platform-team",
          depends_on: newStageDependsOn ? newStageDependsOn.split(",").map((s) => s.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_")) : [],
        },
      };
      setOperations([...operations, op]);
      setNewStageId("");
      setNewStageName("");
      setError(null);
    } else if (newOpType === "remove_stage") {
      if (!newStageId.trim()) {
        setError("Stage ID to remove is required.");
        return;
      }
      setOperations([
        ...operations,
        {
          operation: "remove_stage",
          stage_id: newStageId.trim().toLowerCase(),
        },
      ]);
      setNewStageId("");
      setError(null);
    }
  };

  const handleRemoveOperation = (index: number) => {
    setOperations(operations.filter((_, i) => i !== index));
    setSimResult(null);
  };

  const handleClearAll = () => {
    setOperations([]);
    setSimResult(null);
    setError(null);
    setSuccessMessage(null);
  };

  // Save the simulated pipeline as a new workflow; the original stays unchanged
  const handleSaveProposed = async () => {
    if (!workflow || !simResult?.proposed_workflow) return;
    try {
      setSavingAsNew(true);
      setError(null);
      const created = await api.createWorkflow({
        ...simResult.proposed_workflow,
        name: `${workflow.name.slice(0, 180)} (Remediated)`,
      });
      await api.analyzeWorkflow(created.workflow_id);
      onNavigate("analysis", created.workflow_id);
    } catch (err: any) {
      setError(`Failed to save the workflow: ${err.message}`);
    } finally {
      setSavingAsNew(false);
    }
  };

  if (!workflowId) {
    return (
      <div className="card" style={{ padding: 48, textAlign: "center" }}>
        <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>No Workflow Selected for What-If</h2>
        <p style={{ color: "var(--text-secondary)", marginBottom: 16 }}>
          Select a workflow first to simulate graph changes and auto-remediate delivery architectures.
        </p>
        <button className="btn btn-primary" onClick={() => onNavigate("workflows")}>
          Browse Workflows
        </button>
      </div>
    );
  }

  const baselineAssurance = 100 - (simResult?.original_analysis.score ?? latestAnalysis?.score ?? 0);
  const futureAssurance = simResult ? 100 - simResult.proposed_analysis.score : 0;
  const assuranceGain = futureAssurance - baselineAssurance;
  const futurePasses = simResult?.proposed_analysis.verdict === "PASS";
  const gainColor = assuranceGain >= 0 ? "var(--low)" : "var(--critical)";

  const openFindings = [...(simResult?.still_present_findings ?? []), ...(simResult?.new_findings ?? [])];

  const findingById = new Map<string, Finding>(
    [...(simResult?.original_analysis.findings ?? []), ...(simResult?.proposed_analysis.findings ?? [])].map(
      (f) => [f.finding_id, f]
    )
  );
  const renderFindings = (ids: string[]) => (
    <ul style={{ fontSize: 12, paddingLeft: 18, color: "var(--text-primary)", margin: 0 }}>
      {ids.map((id) => {
        const finding = findingById.get(id);
        return (
          <li key={id} style={{ marginBottom: 4 }}>
            <span style={{ fontFamily: "monospace", fontWeight: 600 }}>{finding?.rule_id}</span>{" "}
            {finding?.title ?? id}
          </li>
        );
      })}
    </ul>
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {/* Header */}
      <div className="page-header">
        <div>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => onNavigate("analysis", workflowId)}
            style={{ marginBottom: 8 }}
          >
            <ArrowLeft size={13} /> Back to Analysis
          </button>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <h1 className="page-title">What-If Simulation</h1>
            {workflow && <span className="badge">{workflow.name}</span>}
          </div>
          <p className="page-description">
            Test pipeline changes in memory and compare the result with the current workflow before saving anything.
          </p>
        </div>

        <div style={{ display: "flex", gap: 10 }}>
          <button
            className="btn btn-secondary"
            onClick={handleClearAll}
            disabled={operations.length === 0 && !simResult}
          >
            <RotateCcw size={15} /> Reset
          </button>
          <button
            className="btn btn-primary"
            onClick={handleAutoRemediateAndSimulate}
            disabled={autoRemediating || loading}
            style={{ background: "linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%)", boxShadow: "0 2px 8px rgba(37,99,235,0.3)" }}
          >
            <Sparkles size={16} /> {autoRemediating ? "Simulating..." : "Auto-Remediate and Simulate"}
          </button>
        </div>
      </div>

      {/* Notifications */}
      {error && (
        <div
          style={{
            backgroundColor: "var(--critical-bg)",
            border: "1px solid var(--critical-border)",
            color: "var(--critical)",
            padding: "12px 16px",
            borderRadius: "var(--radius-sm)",
            display: "flex",
            alignItems: "center",
            gap: 10,
            fontSize: 13,
          }}
        >
          <AlertCircle size={18} />
          <span>{error}</span>
        </div>
      )}

      {successMessage && (
        <div
          style={{
            backgroundColor: "#F0FDF4",
            border: "1px solid #BBF7D0",
            color: "#16A34A",
            padding: "12px 16px",
            borderRadius: "var(--radius-sm)",
            display: "flex",
            alignItems: "center",
            gap: 10,
            fontSize: 13,
            fontWeight: 600,
          }}
        >
          <CheckCircle2 size={18} />
          <span>{successMessage}</span>
        </div>
      )}

      {/* Auto-Remediation Banner */}
      <div
        className="card"
        style={{
          borderLeft: "4px solid var(--accent)",
          background: "linear-gradient(135deg, rgba(240, 249, 255, 0.5) 0%, rgba(255, 255, 255, 1) 100%)",
          padding: 18,
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
              <Wand2 size={17} color="var(--accent)" />
              <span style={{ fontWeight: 700, fontSize: 14 }}>
                Automatic Remediation
              </span>
            </div>
            <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
              Adds the missing gates in front of production, assigns placeholder owners and makes tests mandatory, then scores the result. Scanner findings in source code still have to be fixed in the code.
            </div>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => handleAddPreset("security_scan")}
              title="Adds security vulnerability scanning stage"
            >
              + Security Scan
            </button>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => handleAddPreset("approval")}
              title="Adds governance approval gate"
            >
              + Approval Gate
            </button>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => handleAddPreset("rollback_plan")}
              title="Adds automated canary rollback guard"
            >
              + Rollback Plan
            </button>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => handleAddPreset("monitoring_check")}
              title="Adds post-deploy health check probe"
            >
              + Health Probe
            </button>
          </div>
        </div>
      </div>

      {/* SIMULATION RESULTS (If executed) */}
      {simResult && simResult.original_analysis && (
        <div className="card" style={{ borderLeft: "5px solid var(--accent)", padding: 24 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20, flexWrap: "wrap", gap: 10 }}>
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
                <CheckCircle size={20} color="var(--low)" />
                <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>
                  Existing and Proposed Pipeline
                </h2>
              </div>
              <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
                Assurance score out of 100. Higher is better.
              </p>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <button
                className="btn btn-primary"
                onClick={handleSaveProposed}
                disabled={savingAsNew || !simResult.graph_valid}
                style={{ background: "var(--low)", borderColor: "var(--low)" }}
              >
                <Save size={15} /> {savingAsNew ? "Saving..." : "Save as New Workflow"}
              </button>
            </div>
          </div>

          {/* Metric comparison */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 16, marginBottom: 24 }}>
            {/* Existing Baseline */}
            <div style={{ padding: 16, background: "var(--bg-app)", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)" }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-secondary)", marginBottom: 6 }}>
                EXISTING PIPELINE
              </div>
              <div style={{ fontSize: 28, fontWeight: 800, color: "var(--text-primary)" }}>
                {baselineAssurance} / 100
              </div>
              <div style={{ marginTop: 6, display: "flex", alignItems: "center", gap: 8 }}>
                <StatusBadge type="verdict" value={simResult.original_analysis.verdict} />
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  ({simResult.original_analysis.score} risk deductions)
                </span>
              </div>
            </div>

            {/* Proposed */}
            <div style={{ padding: 16, background: futurePasses ? "var(--low-bg)" : "var(--bg-app)", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)" }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-secondary)", marginBottom: 6 }}>
                PROPOSED PIPELINE
              </div>
              <div style={{ fontSize: 28, fontWeight: 800, color: futurePasses ? "var(--low)" : "var(--text-primary)" }}>
                {futureAssurance} / 100
              </div>
              <div style={{ marginTop: 6, display: "flex", alignItems: "center", gap: 8 }}>
                <StatusBadge type="verdict" value={simResult.proposed_analysis.verdict} />
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  ({simResult.proposed_analysis.score} risk deductions)
                </span>
              </div>
            </div>

            {/* Quality Gain */}
            <div style={{ padding: 16, background: "var(--bg-app)", borderRadius: "var(--radius-sm)" }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-secondary)", marginBottom: 6 }}>
                CHANGE
              </div>
              <div
                style={{
                  fontSize: 28,
                  fontWeight: 800,
                  color: gainColor,
                }}
              >
                {assuranceGain >= 0 ? "+" : ""}{assuranceGain} pts
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 6, display: "flex", alignItems: "center", gap: 4 }}>
                <TrendingUp size={14} color={gainColor} />
                <span>
                  {simResult.verdict_change
                    ? `Verdict changes to ${simResult.proposed_analysis.verdict.replace("_", " ").toLowerCase()}`
                    : "Verdict unchanged"}
                </span>
              </div>
            </div>
          </div>

          {/* Visual Architecture Comparison: Existing vs Future Delivery Pipeline */}
          {(simResult.proposed_diagram || simResult.original_diagram) && (
            <div style={{ marginBottom: 24 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    type="button"
                    className={`btn ${diagramMode === "future" ? "btn-primary" : "btn-secondary"} btn-sm`}
                    onClick={() => setDiagramMode("future")}
                  >
                    <ShieldCheck size={14} /> Proposed
                  </button>
                  <button
                    type="button"
                    className={`btn ${diagramMode === "existing" ? "btn-primary" : "btn-secondary"} btn-sm`}
                    onClick={() => setDiagramMode("existing")}
                  >
                    <Layers size={14} /> Existing
                  </button>
                  <button
                    type="button"
                    className={`btn ${diagramMode === "side_by_side" ? "btn-primary" : "btn-secondary"} btn-sm`}
                    onClick={() => setDiagramMode("side_by_side")}
                  >
                    <Columns size={14} /> Side by Side
                  </button>
                </div>
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  Simulated in memory. The saved workflow is unchanged.
                </span>
              </div>

              {/* View 1: Future Delivery Pipeline */}
              {diagramMode === "future" && simResult.proposed_diagram && (
                <div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8 }}>
                    <strong>Proposed pipeline.</strong> New stages are shown in blue.
                  </div>
                  <MermaidViewer
                    id="whatif-future-delivery"
                    chart={simResult.proposed_diagram.mermaid_code}
                  />
                </div>
              )}

              {/* View 2: Existing Delivery Pipeline */}
              {diagramMode === "existing" && simResult.original_diagram && (
                <div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8 }}>
                    <strong>Existing pipeline.</strong> Stages with findings are shown in red.
                  </div>
                  <MermaidViewer
                    id="whatif-existing-delivery"
                    chart={simResult.original_diagram.mermaid_code}
                  />
                </div>
              )}

              {/* View 3: Side by Side */}
              {diagramMode === "side_by_side" && (
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
                  <div>
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--critical)", marginBottom: 6 }}>
                      Existing pipeline
                    </div>
                    {simResult.original_diagram ? (
                      <MermaidViewer
                        id="whatif-split-existing"
                        chart={simResult.original_diagram.mermaid_code}
                      />
                    ) : (
                      <div style={{ padding: 20, textAlign: "center", color: "var(--text-muted)" }}>No existing diagram</div>
                    )}
                  </div>

                  <div>
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--low)", marginBottom: 6 }}>
                      Proposed pipeline
                    </div>
                    {simResult.proposed_diagram ? (
                      <MermaidViewer
                        id="whatif-split-future"
                        chart={simResult.proposed_diagram.mermaid_code}
                      />
                    ) : (
                      <div style={{ padding: 20, textAlign: "center", color: "var(--text-muted)" }}>No future diagram</div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Resolved Violations Grid */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            <div style={{ padding: 14, background: "#F0FDF4", borderRadius: "var(--radius-sm)", border: "1px solid #BBF7D0" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13, color: "var(--low)", marginBottom: 8 }}>
                <CheckCircle size={16} /> Resolved Findings ({simResult.resolved_findings.length})
              </div>
              {simResult.resolved_findings.length === 0 ? (
                <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>None resolved</div>
              ) : (
                renderFindings(simResult.resolved_findings)
              )}
            </div>

            <div style={{ padding: 14, background: "#FEFCE8", borderRadius: "var(--radius-sm)", border: "1px solid #FEF08A" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13, color: "var(--medium)", marginBottom: 8 }}>
                <AlertCircle size={16} /> Open Findings ({openFindings.length})
              </div>
              {openFindings.length === 0 ? (
                <div style={{ fontSize: 12, color: "var(--low)", fontWeight: 600 }}>
                  No findings remain in the proposed pipeline.
                </div>
              ) : (
                renderFindings(openFindings)
              )}
            </div>
          </div>
        </div>
      )}

      {/* OPERATIONS QUEUE & CUSTOM OP BUILDER */}
      <div style={{ display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: 20 }}>
        {/* Queued Operations */}
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <h3 style={{ fontSize: 14, fontWeight: 700, margin: 0 }}>
              Queued Operations ({operations.length})
            </h3>
            <button
              className="btn btn-primary btn-sm"
              onClick={handleRunSimulation}
              disabled={loading || operations.length === 0}
            >
              <Sparkles size={14} /> {loading ? "Simulating..." : "Run Simulation"}
            </button>
          </div>

          {operations.length === 0 ? (
            <div style={{ padding: 36, textAlign: "center", color: "var(--text-muted)" }}>
              No operations queued. Use Auto-Remediate, a gate button, or the form.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10, maxHeight: 360, overflowY: "auto" }}>
              {operations.map((op, idx) => (
                <div
                  key={idx}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    padding: "10px 14px",
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-sm)",
                    background: "var(--surface)",
                  }}
                >
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <span className="badge" style={{ textTransform: "uppercase", fontSize: 10 }}>
                        {op.operation}
                      </span>
                      <span style={{ fontWeight: 600, fontSize: 13, color: "var(--text-primary)" }}>
                        {op.stage ? op.stage.name : op.stage_id}
                      </span>
                    </div>
                    {op.stage && (
                      <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 3 }}>
                        id: <span style={{ fontFamily: "monospace" }}>{op.stage.id}</span> • Type: {op.stage.type}
                        {op.stage.depends_on.length > 0 && (
                          <span style={{ marginLeft: 6, color: "var(--accent)" }}>
                            Depends on: [{op.stage.depends_on.join(", ")}]
                          </span>
                        )}
                      </div>
                    )}
                    {op.updates && (
                      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                        Updates: {JSON.stringify(op.updates)}
                      </div>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => handleRemoveOperation(idx)}
                    style={{ background: "transparent", border: "none", cursor: "pointer", color: "var(--critical)", padding: 6 }}
                    title="Remove operation"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Custom Operation Creator (Secondary) */}
        <div className="card">
          <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 12 }}>
            Add or Remove a Stage
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div>
              <label style={{ fontSize: 11, fontWeight: 600, color: "var(--text-secondary)", display: "block", marginBottom: 3 }}>
                Operation Action
              </label>
              <select
                value={newOpType}
                onChange={(e) => setNewOpType(e.target.value as any)}
                style={{ width: "100%", padding: "6px 8px", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)", fontSize: 12 }}
              >
                <option value="add_stage">Add stage</option>
                <option value="remove_stage">Remove stage</option>
              </select>
            </div>

            <div>
              <label style={{ fontSize: 11, fontWeight: 600, color: "var(--text-secondary)", display: "block", marginBottom: 3 }}>
                Stage ID
              </label>
              <input
                type="text"
                placeholder="e.g. static_code_scan"
                value={newStageId}
                onChange={(e) => setNewStageId(e.target.value)}
                style={{ width: "100%", padding: "6px 8px", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)", fontSize: 12 }}
              />
            </div>

            {newOpType === "add_stage" && (
              <>
                <div>
                  <label style={{ fontSize: 11, fontWeight: 600, color: "var(--text-secondary)", display: "block", marginBottom: 3 }}>
                    Display Name
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Static Code Analysis"
                    value={newStageName}
                    onChange={(e) => setNewStageName(e.target.value)}
                    style={{ width: "100%", padding: "6px 8px", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)", fontSize: 12 }}
                  />
                </div>

                <div>
                  <label style={{ fontSize: 11, fontWeight: 600, color: "var(--text-secondary)", display: "block", marginBottom: 3 }}>
                    Stage Control Type
                  </label>
                  <select
                    value={newStageType}
                    onChange={(e) => setNewStageType(e.target.value as any)}
                    style={{ width: "100%", padding: "6px 8px", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)", fontSize: 12 }}
                  >
                    <option value="security_scan">Security Scan</option>
                    <option value="unit_test">Unit Test</option>
                    <option value="approval">Approval Gate</option>
                    <option value="rollback_plan">Rollback Plan</option>
                    <option value="monitoring_check">Monitoring Check</option>
                    <option value="dependency_check">Dependency Check</option>
                  </select>
                </div>

                <div>
                  <label style={{ fontSize: 11, fontWeight: 600, color: "var(--text-secondary)", display: "block", marginBottom: 3 }}>
                    Depends On (Comma-separated stage IDs)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. build, unit_test"
                    value={newStageDependsOn}
                    onChange={(e) => setNewStageDependsOn(e.target.value)}
                    style={{ width: "100%", padding: "6px 8px", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)", fontSize: 12 }}
                  />
                </div>
              </>
            )}

            <button
              className="btn btn-secondary btn-sm"
              onClick={handleAddCustomOperation}
              style={{ marginTop: 6 }}
            >
              <Plus size={13} /> Add to Simulation Queue
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
