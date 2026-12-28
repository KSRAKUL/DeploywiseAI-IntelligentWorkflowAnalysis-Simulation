import {
  AnalysisResult,
  AuditEvent,
  HealthStatus,
  PolicyConfig,
  WhatIfOperation,
  WhatIfResult,
  WorkflowDetail,
  WorkflowInput,
  WorkflowSummary,
} from "../types";

const BASE_URL = "";

async function request<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${endpoint}`, {
    ...options,
    headers:
      options?.body instanceof FormData
        ? { ...(options?.headers || {}) }
        : {
            "Content-Type": "application/json",
            ...(options?.headers || {}),
          },
  });

  if (!res.ok) {
    let errorDetail = "An unexpected error occurred.";
    try {
      const data = await res.json();
      if (data.detail) {
        if (typeof data.detail === "object" && data.detail.error?.message) {
          errorDetail = data.detail.error.message;
        } else if (typeof data.detail === "string") {
          errorDetail = data.detail;
        } else {
          errorDetail = JSON.stringify(data.detail);
        }
      }
    } catch {
      errorDetail = `HTTP ${res.status}: ${res.statusText}`;
    }
    throw new Error(errorDetail);
  }

  return res.json();
}

export const api = {
  // Health
  getHealth: () => request<HealthStatus>("/health"),

  // Workflows
  listWorkflows: (page = 1, pageSize = 20) =>
    request<{ items: WorkflowSummary[]; page: number; page_size: number }>(
      `/workflows?page=${page}&page_size=${pageSize}`
    ),

  getWorkflow: (id: string) => request<WorkflowDetail>(`/workflows/${id}`),

  createWorkflow: (workflow: WorkflowInput) =>
    request<{
      workflow_id: string;
      version_id: string;
      version_number: number;
      name: string;
      environment: string;
    }>("/workflows", {
      method: "POST",
      body: JSON.stringify(workflow),
    }),

  importWorkflow: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${BASE_URL}/workflows/import`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail?.error?.message || `Import failed (${res.status})`);
    }
    return res.json();
  },

  // Analysis
  analyzeWorkflow: (id: string) =>
    request<AnalysisResult>(`/workflows/${id}/analyze`, { method: "POST" }),

  getLatestAnalysis: (id: string) =>
    request<AnalysisResult>(`/workflows/${id}/analysis`),

  // What-If
  simulateWhatIf: (id: string, operations: WhatIfOperation[]) =>
    request<WhatIfResult>(`/workflows/${id}/what-if`, {
      method: "POST",
      body: JSON.stringify({ operations }),
    }),

  // Decisions
  recordDecision: (
    workflowId: string,
    analysisId: string,
    choice: "approved" | "rejected" | "needs_changes",
    notes: string,
    actor: string
  ) =>
    request<{ decision_id: string; choice: string }>(
      `/workflows/${workflowId}/decision`,
      {
        method: "POST",
        body: JSON.stringify({
          workflow_id: workflowId,
          analysis_id: analysisId,
          choice,
          notes,
          actor,
        }),
      }
    ),

  // Reports & Policy
  getPolicy: () => request<PolicyConfig>("/policy"),

  getReportJson: (analysisId: string) => request<any>(`/reports/${analysisId}?format=json`),

  getReportMarkdown: async (analysisId: string): Promise<string> => {
    const res = await fetch(`${BASE_URL}/reports/${analysisId}?format=md`);
    if (!res.ok) throw new Error("Failed to load report markdown");
    return res.text();
  },

  downloadReportPdf: (analysisId: string) => {
    window.open(`${BASE_URL}/reports/${analysisId}/pdf`, "_blank");
  },

  // Project Assessments
  assessGitHub: (repoUrl: string, branch?: string) =>
    request<any>("/assessments/github", {
      method: "POST",
      body: JSON.stringify({ repo_url: repoUrl, branch }),
    }),

  assessZip: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${BASE_URL}/assessments/zip`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail?.error?.message || `ZIP assessment failed (${res.status})`);
    }
    return res.json();
  },

  assessCicd: (content: string, filenameHint = "workflow.yml") =>
    request<any>("/assessments/cicd", {
      method: "POST",
      body: JSON.stringify({ content, filename_hint: filenameHint }),
    }),

  assessDiagram: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${BASE_URL}/assessments/diagram`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail?.error?.message || `Diagram assessment failed (${res.status})`);
    }
    return res.json();
  },

  listAssessments: (limit = 20) => request<any[]>(`/assessments?limit=${limit}`),

  getAssessment: (assessmentId: string) => request<any>(`/assessments/${assessmentId}`),

  getAssessmentByWorkflow: (workflowId: string) =>
    request<any>(`/assessments/by-workflow/${workflowId}`),

  // Audit
  listAudit: (page = 1, pageSize = 30) =>
    request<{ items: AuditEvent[]; page: number; page_size: number }>(
      `/audit?page=${page}&page_size=${pageSize}`
    ),
};
