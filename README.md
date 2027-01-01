# Student Attendance Management System (SAMS)

A complete, **100% offline-first** Student Attendance Management System built with **Python, FastAPI, SQLAlchemy, SQLite, Jinja2, and self-contained CSS/vanilla JS**.

Designed with a clean layered architecture (Repositories → Services → Routes) for a Software Engineering Principles course and ready for future AI agent integration via direct service-layer calls.

## Architecture

- `app/main.py` — FastAPI entrypoint, startup DB table creation, idempotent auto-seeding, static mount, and error handlers.
- `app/database.py` — SQLite engine (`attendance.db` with `PRAGMA foreign_keys=ON`) and SQLAlchemy session factory.
- `app/auth.py` — Direct `bcrypt` password hashing, HMAC-signed HTTP-only session cookies (`itsdangerous`), and strict RBAC dependencies.
- `app/models/` — SQLAlchemy ORM models (`users`, `courses`, `enrollments`, `attendance_records`, `review_requests`).
- `app/schemas/` — Pydantic v2 request/response validation schemas.
- `app/repositories/` — Data access layer (all SQLAlchemy/SQLite queries isolated here).
- `app/services/` — Framework-agnostic business logic layer raising domain exceptions (ready for AI agents to call directly).
- `app/routes/` — Jinja2 HTML page routes and `/api/...` JSON REST API routes.
- `app/templates/` & `app/static/` — 100% offline frontend (no external CDNs, fonts, or icon libraries).
- `app/seed.py` — Auto-seed script populating `attendance.db` on first run if empty.
- `tests/` — Automated `pytest` suite covering auth, RBAC, attendance workflows, and review requests.

## Attendance Rate Formula

\[
\text{Attendance Rate} = \frac{\text{Present} + \text{Late}}{\text{Total} - \text{Excused}} \times 100
\]

- When a course has `0` countable records (no records yet or all `excused`), its rate is `null` (`N/A` in the UI) and it is **not** flagged as below 75%.
- Any course with a countable rate strictly below `75.0%` is highlighted visually on the Student dashboard and flagged in Admin/Staff summaries.

## Setup Instructions

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt
```

## Run the Server

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser. On first startup, `attendance.db` is created and automatically seeded if empty.

You can also run the seed script standalone:

```powershell
python -m app.seed
```

## Demo Login Credentials

| Role | Name | Email | Password |
|---|---|---|---|
| Admin | Dr. Evelyn Carter | `admin@sams.edu` | `Admin@123` |
| Staff | Prof. Marcus Hayes | `staff1@sams.edu` | `Staff@123` |
| Staff | Prof. Priya Nair | `staff2@sams.edu` | `Staff@123` |
| Student | Alice Morgan | `alice@sams.edu` | `Student@123` |
| Student | Bob Chen | `bob@sams.edu` | `Student@123` |
| Student | Carol Patel | `carol@sams.edu` | `Student@123` |
| Student | David Kim | `david@sams.edu` | `Student@123` |
| Student | Emma Wilson | `emma@sams.edu` | `Student@123` |

## Run Automated Tests

```powershell
pytest -v
```

## AI Agent Setup

SAMS includes a unified, role-aware **offline AI Agent** built on top of `app/services/` and deterministic integer analytics (`app/services/analytics_service.py`):

- **At-Risk Detection & Recovery Plans:** Pure Python math (no LLM math) flagging students with `< 75.0%` attendance or `>= 3` consecutive absences, and calculating exact classes needed via `max(0, 3 * countable_total - 4 * attended)`.
- **Admin Review Triage:** Structured recommendation (`Approve` / `Reject`, recommended status, confidence, reasoning, draft reply) with one-click **Apply to Form**. Never auto-approves.
- **Human-in-the-Loop (HITL) Write Safety:** Natural-language attendance updates (Admin/Staff) never mutate SQLite directly—they display a Confirmation Preview Card requiring explicit **Confirm** or **Cancel** by the proposing user.
- **Strict RBAC:** Students are strictly read-only (locked to their own data); Staff are scoped to assigned courses only; Triage is Admin-only.

### Option A: Automatic Offline Fallback Mode (Default — No Extra Install)

If Ollama is not running, the agent automatically uses the built-in zero-dependency `DeterministicFallbackProvider` and displays the **Offline Rule Engine** badge.

### Option B: Local LLM via Ollama

1. Install [Ollama](https://ollama.com) locally and pull the default compact model:
   ```powershell
   ollama pull qwen2.5:3b
   ```
2. Start Ollama (serves on `http://127.0.0.1:11434`), then start SAMS normally. The AI Assistant badge will automatically switch to **Local LLM (Ollama)**.

### Agent Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SAMS_AGENT_PROVIDER` | `auto` | `auto` (use Ollama if reachable, else fallback), `ollama`, or `fallback` |
| `SAMS_OLLAMA_MODEL` | `qwen2.5:3b` | Local Ollama model name |
| `SAMS_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama REST endpoint base URL |

## Wireframes (Figma)

- **Live Figma File:** [SAMS — Offline Attendance System Wireframes](https://www.figma.com/design/gKgrvDzXMwFiTjXIqlVfwL)

### 1. Login Portal
![Login Portal Wireframe](docs/wireframes/01-login-portal.png)

### 2. Admin Dashboard — Overview & At-Risk Alerts
![Admin Overview Wireframe](docs/wireframes/02-admin-overview.png)

### 3. Admin Dashboard — Review Requests & AI Triage
![Admin Review Triage Wireframe](docs/wireframes/03-admin-review-triage.png)

### 4. Staff Dashboard — Bulk Attendance & Scoped Alerts
![Staff Dashboard Wireframe](docs/wireframes/04-staff-dashboard.png)

### 5. Student Dashboard — AI Recovery Advisor & Reviews
![Student Dashboard Wireframe](docs/wireframes/05-student-dashboard.png)

### 6. AI Assistant Drawer & HITL Confirmation Preview
![AI Assistant Drawer & HITL Wireframe](docs/wireframes/06-ai-drawer-hitl.png)
