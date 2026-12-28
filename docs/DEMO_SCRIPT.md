# Deploywise AI: Demonstration Walkthrough

A ten-minute tour of risk analysis, What-If simulation and project assessment. It runs offline with the default `fake` AI provider.

## Step 1: Start the application

1. Start the backend from `backend/`: `python -m uvicorn app.main:app --port 8000`
2. Start the frontend from `frontend/`: `npm run dev`
3. Open `http://localhost:3000`.
4. Open **Policy & Settings** and confirm that the database is `ok` and the provider is `fake`.

## Step 2: Load a risky pipeline

1. On **Overview**, click **01 Bad Release**.
2. The pipeline is saved and analysed. It scores **51/100** and the verdict is **BLOCKED**.
3. Two rules block the release: R02 (no security scan) and R03 (no approval gate).

## Step 3: Inspect a finding

1. In **Risk Findings**, select the R02 finding.
2. The drawer shows the evidence, why it matters, the recommended fix and how to verify it.

## Step 4: Simulate a fix

1. Click **Simulate Changes (What-If)**.
2. Click **Auto-Remediate and Simulate**, or add single gates such as **+ Security Scan**.
3. The assurance score moves from **51** to **100** and the verdict becomes **PASS**.
4. Compare the **Existing** and **Proposed** diagrams. The saved workflow has not changed.
5. Click **Save as New Workflow** to keep the proposal as a separate workflow.

## Step 5: Record a decision

1. On **Risk Analysis**, enter a reviewer name and notes, then click **Log Review Decision**.
2. Open **Audit Trail** to see the entry.

## Step 6: Assess a real project

1. Open **Assess Project** and submit a public GitHub URL, a ZIP archive, CI/CD YAML or a diagram.
2. Review the coverage, findings, recommended pipeline and remediation roadmap.
3. Click **PDF Report**, or use **Reports & Export** for Markdown and JSON.
