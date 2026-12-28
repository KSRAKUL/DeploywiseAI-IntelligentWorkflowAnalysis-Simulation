import React, { useState } from "react";
import { AppShell } from "./components/AppShell";
import { OverviewView } from "./views/OverviewView";
import { WorkflowsView } from "./views/WorkflowsView";
import { WorkflowBuilderView } from "./views/WorkflowBuilderView";
import { AnalysisView } from "./views/AnalysisView";
import { ProjectAssessmentView } from "./views/ProjectAssessmentView";
import { WhatIfView } from "./views/WhatIfView";
import { ReportsView } from "./views/ReportsView";
import { AuditLogView } from "./views/AuditLogView";
import { SettingsView } from "./views/SettingsView";
import { api } from "./lib/api";
import { WorkflowInput } from "./types";
import badRelease from "../../data/sample_workflows/01_bad_release.json";
import improvedRelease from "../../data/sample_workflows/02_improved_release.json";
import missingOwner from "../../data/sample_workflows/03_missing_owner.json";
import skipTests from "../../data/sample_workflows/04_skip_tests_on_fail.json";
import dependencyChange from "../../data/sample_workflows/05_dependency_change.json";

const SAMPLE_WORKFLOWS: Record<string, unknown> = {
  "01_bad_release.json": badRelease,
  "02_improved_release.json": improvedRelease,
  "03_missing_owner.json": missingOwner,
  "04_skip_tests_on_fail.json": skipTests,
  "05_dependency_change.json": dependencyChange,
};

export const App: React.FC = () => {
  const [currentView, setCurrentView] = useState("overview");
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string | null>(null);
  // Stores the most recent full ProjectAssessmentResponse from GitHub/ZIP/CICD/Diagram ingestion
  const [lastAssessmentResult, setLastAssessmentResult] = useState<any>(null);

  const handleNavigate = (view: string, workflowId?: string) => {
    setCurrentView(view);
    if (workflowId) {
      setSelectedWorkflowId(workflowId);
    }
  };

  // Called by WorkflowsView after a successful project assessment
  const handleAssessmentComplete = (result: any) => {
    setLastAssessmentResult(result);
    setCurrentView("project-assessment");
    if (result?.workflow_id) {
      setSelectedWorkflowId(result.workflow_id);
    }
  };

  const handleLoadSample = async (sampleName: string) => {
    const sample = SAMPLE_WORKFLOWS[sampleName];
    if (!sample) return;

    try {
      const res = await api.createWorkflow(sample as WorkflowInput);
      await api.analyzeWorkflow(res.workflow_id);
      setSelectedWorkflowId(res.workflow_id);
      setCurrentView("analysis");
    } catch (err: any) {
      alert(`Could not load sample: ${err.message}`);
    }
  };

  return (
    <AppShell currentView={currentView} onNavigate={handleNavigate}>
      {currentView === "overview" && (
        <OverviewView onNavigate={handleNavigate} onLoadSample={handleLoadSample} />
      )}
      {currentView === "workflows" && (
        <WorkflowsView
          onNavigate={handleNavigate}
          onLoadSample={handleLoadSample}
          onAssessmentComplete={handleAssessmentComplete}
        />
      )}
      {currentView === "builder" && (
        <WorkflowBuilderView onNavigate={handleNavigate} />
      )}
      {currentView === "analysis" && (
        <AnalysisView workflowId={selectedWorkflowId} onNavigate={handleNavigate} />
      )}
      {currentView === "project-assessment" && (
        <ProjectAssessmentView
          assessmentResult={lastAssessmentResult}
          onNavigate={handleNavigate}
        />
      )}
      {currentView === "what-if" && (
        <WhatIfView workflowId={selectedWorkflowId} onNavigate={handleNavigate} />
      )}
      {currentView === "reports" && <ReportsView />}
      {currentView === "audit" && <AuditLogView />}
      {currentView === "settings" && <SettingsView />}
    </AppShell>
  );
};
