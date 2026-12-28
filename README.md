# Deploywise AI

**Workflow risk analysis and What-If simulation for software delivery pipelines.**

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.121%2B-009688?logo=fastapi&logoColor=white)
![React 18](https://img.shields.io/badge/React-18-20232A?logo=react)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-28704A)

Deploywise AI reviews a delivery pipeline before it runs. It finds missing tests, security scans, approvals and rollback plans, scores the release from 0 to 100, and lets you test a safer pipeline before you change the real one.

Scores and verdicts come only from fixed rules and scanners. AI models can explain the results, but they cannot change them.

![Overview page listing recent assessments with their scores and verdicts](docs/images/overview.png)

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Workflow before and after](#workflow-before-and-after)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Rules](#rules)
- [Scoring](#scoring)
- [Scanners](#scanners)
- [Configuration](#configuration)
- [API](#api)
- [Development](#development)
- [Limitations](#limitations)
- [License](#license)

## Features

- **Project assessment** from a public GitHub repository, ZIP archive, CI/CD YAML (GitHub Actions or GitLab CI), diagram (PNG, JPEG, SVG or PDF), or workflow JSON.
- **Ten deterministic rules** that check tests, security, approval, rollback, ownership, ordering, monitoring and staging.
- **Built-in scanners** for committed secrets, Dockerfile problems and dependency manifests.
- **What-If simulation** that adds missing gates in memory and compares the score before and after. The saved workflow is never modified.
- **Workflow builder** with templates and keyword-based stage generation.
- **Reports** in PDF, Markdown and JSON, plus an audit trail of analyses and reviewer decisions.

## Quick start

You need Python 3.11 or later, Node.js 20.19 or later, and Git. No API key is required.

**1. Start the backend**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Linux and macOS: source .venv/bin/activate
pip install -e ".[dev]"
python -m uvicorn app.main:app --port 8000
```

**2. Start the frontend** in a second terminal

```bash
cd frontend
npm install
npm run dev
```

**3. Open <http://localhost:3000>** and click **01 Bad Release** to see a blocked pipeline. The [demonstration walkthrough](docs/DEMO_SCRIPT.md) covers the rest.

Interactive API documentation is at <http://localhost:8000/docs>.

### Docker

```bash
docker compose up --build
```

The application is then available at <http://localhost:3000>. Data is kept in the `deploywise-data` volume.

## Workflow before and after

This example is a GitHub Actions release with three jobs. Its unit tests are allowed to fail, and it deploys straight to production.

**Existing pipeline: 51/100, blocked**

![Existing pipeline with build, unit tests and production deployment stages](docs/images/workflow-existing.png)

**Recommended pipeline, with missing gates in blue**

![Recommended pipeline that adds a security scan, staging deployment, staging validation, approval, rollback plan and health check](docs/images/workflow-recommended.png)

## Screenshots

### Project assessment

![Assessment results for a ZIP archive, showing a blocked release and its coverage](docs/images/assessment-results.png)

### Recommended changes

![Recommended pipeline diagram and the reason for each added stage](docs/images/assessment-diagram.png)

### Risk analysis

![Risk analysis with the assurance score and deductions by category](docs/images/risk-analysis.png)

### What-If simulation

![What-If simulation raising the assurance score from 51 to 100](docs/images/what-if-simulation.png)

<details>
<summary>More screenshots</summary>

**Submit a project**

![Project submission form with CI/CD YAML](docs/images/assess-project.png)

**Findings**

![List of assessment findings](docs/images/findings.png)

**Workflow builder**

![Workflow builder with templates](docs/images/workflow-builder.png)

**Reports**

![Report preview](docs/images/reports.png)

**Audit trail**

![Audit trail](docs/images/audit-trail.png)

**Policy and settings**

![Scoring policy and system status](docs/images/policy-settings.png)

</details>

## How it works

```mermaid
flowchart TD
    A["GitHub, ZIP, CI/CD YAML, diagram or JSON"] --> B["Ingestion and project discovery"]
    B --> C["Workflow graph"]
    B --> D["Scanners: secrets, Docker, dependencies"]
    C --> E["Rules R01 to R10"]
    E --> F["Score"]
    E --> G["Verdict"]
    F --> G
    D -->|"blocking findings"| G
    F --> H["Results, What-If simulation, reports"]
    G --> H
    D --> H
    E -.-> I["AI reviewers, advisory only"]
    I -.-> H
```

The same workflow, policy version and rule set always give the same score. If the AI provider is unavailable, the analysis still completes. See [Architecture](docs/ARCHITECTURE.md) and [Decisions](docs/DECISIONS.md) for details.

## Rules

| ID | Check | Category | Severity | Blocks release |
|:---|:---|:---|:---|:---:|
| R01 | No tests before production | Testing | High | No |
| R02 | No security scan before production | Security | Critical | **Yes** |
| R03 | No approval before production | Governance | Critical | **Yes** |
| R04 | No rollback plan | Recovery | High, or Critical with a high blast radius | No |
| R05 | Stage has no owner | Governance | Medium, or High for deployment stages | No |
| R06 | Gate placed after the deployment it protects | Dependency | High | No |
| R07 | No monitoring after deployment | Recovery | Medium | No |
| R08 | Dependencies changed without a check | Dependency | High | No |
| R09 | Tests can be skipped or ignored | Testing | High | No |
| R10 | No staging deployment and validation | Testing | Medium | No |

## Scoring

The **Delivery Assurance Score** is 100 minus the weighted risk points. A score of 100 means that no rule was violated.

1. Each finding adds risk points to its category: Critical 50, High 30, Medium 15, Low 5.
2. Each category is capped at 100 points.
3. Categories are weighted: Security 25%, Testing 25%, Recovery 20%, Dependency 15%, Governance 15%.

| Verdict | Condition |
|:---|:---|
| **PASS** | Score above 70 |
| **NEEDS REVIEW** | Score above 40, up to 70 |
| **HIGH RISK** | Score of 40 or lower |
| **BLOCKED** | Any blocking finding, regardless of score |

A critical scanner finding, such as a committed credential, also blocks the release. Scanner findings do not change the numeric score. The policy is stored in [`default_policy_v1.yaml`](data/policies/default_policy_v1.yaml).

## Scanners

| Scanner | Included | Checks |
|:---|:---:|:---|
| Secrets | Yes | Cloud keys, access tokens, private keys and hardcoded passwords. Matches are redacted in reports. |
| Docker | Yes | Unpinned base images, root user, secrets in build instructions, missing health check |
| Dependencies | Yes | Missing lockfiles and unpinned versions |
| gitleaks, bandit, semgrep, trivy, osv-scanner, checkov | Optional | Run when installed on the backend host |

Assessment coverage shows how many of these checks ran. A scanner that is not installed is listed as skipped, never as passed.

## Configuration

The defaults work without any configuration. To change them, copy the template and edit `backend/.env`:

```bash
cd backend
cp .env.example .env
```

| Variable | Default | Purpose |
|:---|:---|:---|
| `LLM_PROVIDER` | `fake` | `fake` (offline), `ollama` (local) or `gemini` |
| `GEMINI_API_KEY` | empty | Required for `gemini` |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini model name |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server |
| `DATABASE_URL` | `sqlite+aiosqlite:///./deploywise.db` | Database location |

Never commit `.env`. It is excluded by `.gitignore`.

## API

| Method | Path | Purpose |
|:---|:---|:---|
| `GET` | `/health` | Service, database and AI provider status |
| `GET` | `/policy` | Scoring policy |
| `POST` | `/assessments/github` | Assess a public GitHub repository |
| `POST` | `/assessments/zip` | Assess a ZIP archive (up to 50 MB) |
| `POST` | `/assessments/cicd` | Assess CI/CD YAML |
| `POST` | `/assessments/diagram` | Assess a diagram (up to 10 MB) |
| `GET` | `/assessments` | List assessments |
| `GET` | `/assessments/{id}` | Get one assessment |
| `POST` | `/workflows` | Create a workflow |
| `POST` | `/workflows/import` | Import a workflow JSON file |
| `GET` | `/workflows` | List workflows |
| `GET` | `/workflows/{id}` | Get one workflow |
| `POST` | `/workflows/{id}/analyze` | Run an analysis |
| `GET` | `/workflows/{id}/analysis` | Get the latest analysis |
| `POST` | `/workflows/{id}/what-if` | Simulate changes in memory |
| `POST` | `/workflows/{id}/decision` | Record a reviewer decision |
| `GET` | `/reports/{analysis_id}` | Export JSON, or Markdown with `?format=md` |
| `GET` | `/reports/{analysis_id}/pdf` | Download the PDF report |
| `GET` | `/audit` | List audit events |

## Development

```text
backend/app/
  api/          HTTP endpoints
  core/         Graph, rules, scoring and data contracts
  ingestion/    GitHub, ZIP, CI/CD and diagram parsers
  scanners/     Native scanners and external tool adapters
  services/     Analysis, assessment, diagrams and guidance
  agents/ llm/  Advisory reviewers and AI providers
  reporting/    PDF reports
  db/           Models and sessions
backend/tests/  Automated tests
frontend/src/   React application
data/           Scoring policy and sample workflows
docs/           Architecture, decisions, walkthrough and images
```

Run the checks before you submit a change:

```bash
cd backend
pytest
ruff check app tests
mypy app

cd ../frontend
npm run build
```

## Limitations

- The API has no authentication. Run it locally or behind your own access control.
- Only public GitHub repositories can be assessed.
- If a project has no readable CI/CD workflow, an assumed build, test and deploy pipeline is analysed and labelled as an assumption.
- Reading PNG and JPEG diagrams requires Gemini. Without it, the result is based on an assumed pipeline and labelled that way.
- Results are based on static analysis. They do not prove that a deployment will succeed.

## License

Released under the [MIT License](LICENSE).
