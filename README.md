# Ordivanta — Manufacturing Workforce Scheduling & Same-Day Absence Recovery

> **Stop rebuilding factory shift rosters in Excel when someone calls in sick.**  
> Ordivanta helps mid-sized manufacturing plants generate valid shift schedules, recover from same-day worker absences with minimal disruption, and explain every staffing gap before it hits the shop floor.

---

## 1. The Problem Ordivanta Solves

Manufacturing planners spend hours each week maintaining shift rosters in spreadsheets. When a certified operator calls out before a shift or production demand spikes, manual fixes create three costly problems:

1. **Unfilled critical workstations:** Line leads scramble to find qualified replacements across work cells without violating skill or certification rules.
2. **Ripple-effect churn:** Moving one worker manually often breaks someone else's schedule, forcing unnecessary reassignments across the plant.
3. **Silent rule violations:** Fatigue/rest-period conflicts, overtime caps, and missing certifications slip through until payroll or an audit catches them.

Ordivanta replaces brittle spreadsheet firefighting with a constraint-verified scheduling engine that measures what planners care about:
- **Hours to build or recover a roster**
- **Unfilled shift positions**
- **Overtime hours**
- **Schedule stability (% of existing shifts preserved during recovery)**

---

## 2. Product Walkthrough & Screenshots

### Operations Dashboard
Monitor active plant scenarios, solver status (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `NOT_SOLVED`), coverage rate, and independent validation results in one place.

![Ordivanta Operations Dashboard](docs/figures/screenshot_dashboard_overview.png)

### Same-Day Absence & Disruption Recovery
Evaluate single-worker call-outs or facility-wide absenteeism and demand surges. The **Lexicographic Recovery MILP** prioritizes critical work cells and minimizes schedule churn compared to rebuilding from scratch.

![Ordivanta Disruption Recovery](docs/figures/screenshot_disruption_recovery.png)

### Module 1 — Multi-Day Shift Planning
Plan multi-day shift coverage across production units while balancing total scheduled hours and workload fairness.

![Module 1 Shift Planning](docs/figures/screenshot_module1_shift_planning.png)

### Module 2 — Workstation Task Allocation
Assign multi-skilled operators to discrete workstation tasks while respecting skill requirements and non-overlapping time windows.

![Module 2 Task Allocation](docs/figures/screenshot_module2_task_allocation.png)

### Dataset Provenance & Validation Audit
Track benchmark provenance, checksums, and constraint compatibility transparently before running comparisons.

![Dataset Provenance](docs/figures/screenshot_provenance_page.png)

---

## 3. Architecture & Core Capabilities

![Ordivanta System Architecture](docs/figures/fig1_system_architecture.png)

Ordivanta separates the planner UI from the mathematical solver and validates every schedule twice:

1. **Input Validation (`backend/app/validation/input_validator.py`):** Rejects malformed IDs, invalid shift times, and broken references with structured error codes before solving.
2. **Optimization Engine (`backend/app/optimization/`):**
   - **Two-Stage Lexicographic MILP (PuLP + HiGHS):** Primary exact solver minimizing total scheduled hours (Stage 1) and workload deviation (Stage 2).
   - **Lexicographic Recovery MILP (`recovery_milp_scheduler.py`):** Models bounded shortage slack and minimizes schedule churn during worker absences.
   - **Greedy Baseline & ALNS Metaheuristic:** Fast comparison baselines for benchmarking.
3. **Independent Post-Solve Validator (`backend/app/validation/schedule_validator.py`):** Recomputes coverage, availability, qualification, single-assignment-per-shift, rest intervals, and max hours directly from source inputs—never trusting solver variables alone.
4. **Safe Export:** CSV export is blocked (`409 EXPORT_NOT_PERMITTED`) for `INFEASIBLE` or `ERROR` runs so invalid rosters cannot be exported to the floor.

> **Mathematical Details:** Full MILP formulations, objective definitions, and recovery constraints have been moved to [`docs/MATHEMATICAL_FORMULATION.md`](docs/MATHEMATICAL_FORMULATION.md) and [`docs/RECOVERY_MILP_FORMULATION.md`](docs/RECOVERY_MILP_FORMULATION.md).

---

## 4. Technology Stack

| Layer | Choice | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Web UI** | Next.js + React + TypeScript | Next.js 16.x / React 19 | Multi-page planner interface (App Router) |
| **Styling & Charts** | Tailwind CSS v4 + Recharts | Tailwind 4 / Recharts 3 | Design tokens from [`docs/DESIGN.md`](docs/DESIGN.md) |
| **API** | FastAPI + Pydantic v2 | FastAPI 0.111+ (Python 3.11–3.13) | Typed REST endpoints and OpenAPI docs |
| **Optimization** | PuLP + HiGHS | PuLP 2.8+ / `highspy` 1.7+ | Exact MILP and Lexicographic Recovery |
| **Persistence** | SQLAlchemy + SQLite / PostgreSQL | SQLAlchemy 2.0 (`aiosqlite`) | Local persistence with PostgreSQL migration path |
| **Testing** | pytest + pytest-asyncio | pytest 8.2+ | Unit, API integration, and solver tests |

---

## 5. Local Development

### Prerequisites
- Python 3.11, 3.12, or 3.13
- Node.js 20+ and `pnpm`

### 1. Environment Setup
```powershell
Copy-Item .env.example backend\.env
Copy-Item .env.example frontend\.env.local
```

### 2. Start the Backend (FastAPI + HiGHS)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/health`

### 3. Start the Frontend (Next.js)
```powershell
cd frontend
pnpm install
pnpm run dev
```
- Web UI: `http://localhost:3000`

### 4. Run Backend Tests
```powershell
backend\.venv\Scripts\pytest backend\tests
```

---

## 6. Deployment Guide

Ordivanta ships with container definitions ([`docker-compose.yml`](docker-compose.yml), [`backend/Dockerfile`](backend/Dockerfile), [`frontend/Dockerfile`](frontend/Dockerfile)) and supports three deployment models. See [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) for full instructions.

### Option A: Docker Compose (Recommended for Single-Server / Pilot)
```bash
git clone https://github.com/git791/Ordivanta.git
cd Ordivanta
docker compose up -d --build
docker compose ps
```
- **Frontend:** `http://<SERVER_IP>:3000`
- **Backend API:** `http://<SERVER_IP>:8000/docs`
- **Health Check:** `http://<SERVER_IP>:8000/api/health`

### Option B: Cloud PaaS (Railway / Render + Vercel)
1. **Backend (`backend/`):**
   - Build: `pip install -e .`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health check path: `/api/health`
   - Set `ALLOWED_ORIGINS` to your exact frontend domain (avoid wildcard regexes in production).
2. **Frontend (`frontend/`):**
   - Build: `pnpm install && pnpm run build`
   - Start: `pnpm run start`
   - Set `NEXT_PUBLIC_API_BASE_URL` to your deployed backend URL.

### Option C: Linux VM (Systemd + Caddy Automatic HTTPS)
Run `uvicorn` (`127.0.0.1:8000`) and `pnpm run start -p 3000` (`127.0.0.1:3000`) as systemd services behind a Caddy reverse proxy for automatic TLS certificates:
```caddy
your-domain.com {
    reverse_proxy /api/* 127.0.0.1:8000
    reverse_proxy /docs 127.0.0.1:8000
    reverse_proxy /openapi.json 127.0.0.1:8000
    reverse_proxy 127.0.0.1:3000
}
```

### Key Environment Variables

| Variable | Service | Default | Description |
| :--- | :--- | :--- | :--- |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | `http://localhost:8000` | Backend API base URL reachable by browser |
| `DATABASE_URL` | Backend | `sqlite+aiosqlite:///./ordivanta.db` | Async SQLAlchemy database URL |
| `ALLOWED_ORIGINS` | Backend | `["http://localhost:3000"]` | Explicit CORS origin allowlist |
| `SOLVER_TIME_LIMIT` | Backend | `60` | Default MILP solver timeout (seconds) |

---

## 7. API Overview

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check and solver availability |
| `GET` / `POST` | `/api/employees`, `/api/units`, `/api/shifts` | Manage workforce, units, and shift definitions |
| `GET` / `POST` / `DELETE` | `/api/scenarios` | Create, list, and manage scenarios |
| `POST` | `/api/scenarios/{id}/validate` | Validate scenario against domain rules |
| `POST` | `/api/schedules/solve` | Run MILP, Recovery MILP, Greedy, or ALNS |
| `GET` | `/api/schedules/{run_id}` | Retrieve run status, assignments, and violations |
| `GET` | `/api/schedules/{run_id}/export` | Download verified CSV roster |
| `GET` / `POST` | `/api/datasets/...` | Browse and load synthetic or benchmark datasets |
| `GET` / `POST` | `/api/manufacturing/...` | Plant policy, lifecycle transitions, and replacement candidates |

---

## 8. Product Roadmap & Current Limitations

### Commercialization Stages
| Stage | Scope | Ready When |
| :--- | :--- | :--- |
| **1. Pilot** | Live absence recovery connected in UI, Excel/CSV import for staff & shifts, plain-language *"why can't this be staffed?"* explanations | One factory planner uses it alongside their current Excel method for several weeks |
| **2. Sellable** | User sign-in & RBAC roles, multi-tenant plant isolation, PostgreSQL + persistent audit log, monetary wage rates & overtime cost | A manufacturing customer can onboard and run without developer help |
| **3. Enterprise** | SSO (OIDC/SAML), HR/payroll/attendance integrations, configurable labour-law rules, background solve queue (Celery + Redis), monitoring & PITR backups | Passes a customer's IT and security review |

### Current Prototype Limitations (Before Customer Rollout)
- **Authentication & Multi-Tenancy:** Not yet implemented; API routes are currently unauthenticated and backed by local SQLite.
- **Demo Page (`frontend/app/demo/page.tsx`):** Currently displays simulated showcase numbers rather than live `recovery_mode` API solves; wiring it to `POST /api/schedules/solve` is the first pre-customer task.
- **Rest-Period Default:** `min_rest_hours` currently defaults to `0.0` in core solve schemas (`11.0` in manufacturing replacement/policy modules) and must be enabled by default for factory use.
- **Wage Rates:** Monetary hourly wage rates are not yet in the input schema; optimization minimizes scheduled hours and workload fairness.

---

## 9. Documentation & Team

- **Product & Architecture:** [`docs/PRD.md`](docs/PRD.md) · [`docs/TECHNICAL_DESIGN.md`](docs/TECHNICAL_DESIGN.md) · [`docs/DESIGN.md`](docs/DESIGN.md)
- **Mathematical Formulations:** [`docs/MATHEMATICAL_FORMULATION.md`](docs/MATHEMATICAL_FORMULATION.md) · [`docs/RECOVERY_MILP_FORMULATION.md`](docs/RECOVERY_MILP_FORMULATION.md)
- **Deployment & Commercialization:** [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) · [`docs/COMMERCIAL_ROADMAP.md`](docs/COMMERCIAL_ROADMAP.md) · [`docs/RESEARCH_HANDOFF.md`](docs/RESEARCH_HANDOFF.md)

**Team Members**
- Abhishek
- Krrish Sharma
- Mohammed Ayaan Adil Ahmed
- Tejas J Ambig
