<<<<<<< HEAD
# Self-Correcting Multilingual SQL & Data Analyst Agent

Ask questions about your CSV data in **English, Hindi, Marathi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Punjabi, Urdu — or romanized Hinglish** — and get a validated, self-correcting SQL query, interactive Recharts visualization (Bar / Line / Pie / Table), localized AI insight, and full **LangGraph execution trace**.

## Quick Start

### Option A: Zero-Setup Local Demo (SQLite fallback)
If Docker/MySQL isn't running, the backend automatically falls back to a local SQLite database (`backend/sql_agent.db`) with read-only URI enforcement.

1. **Add an API Key** in `backend/.env` (`GEMINI_API_KEY` or `GROQ_API_KEY`).
2. **Start Backend** (from project root):
   ```powershell
   python -m uvicorn backend.main:app --reload --port 8000
   ```
3. **Start Frontend**:
   ```powershell
   cd frontend
   npm install
   npm run dev   # http://localhost:5173
   ```
4. Click **Load Sample Sales CSV** (or upload your own `.csv`) and run a query!

### Option B: Full Stack with Docker + MySQL 8
```powershell
docker compose up --build
```
- **Frontend:** http://localhost:5173
- **Backend API:** http://localhost:8000/docs
- **phpMyAdmin:** http://localhost:8080
- **MySQL 8:** port `3306` (`sql_app` for ingestion/DDL, `sql_ro` read-only for agent queries)

## Architecture
- **LangGraph Loop** (`backend/agent.py`): `detect_language → normalize → generate_sql → validate → execute_sql → format_response`, with `fix_error` retrying up to 3 times on validation or execution errors.
- **SQL Security** (`backend/security.py`): `sqlglot` AST parsing, `SELECT`-only enforcement, keyword/comment blocklist, automatic `LIMIT` cap, and execution over a **read-only** database connection.
- **Multilingual Support** (`backend/language.py`, `frontend/src/i18n.ts`): Unicode script detection, Hinglish keyword heuristics, manual override, and RTL support for Urdu.
- **Frontend** (`frontend/src/App.jsx`, `ChartRenderer.jsx`): React + Vite + Tailwind CSS + Recharts (Bar, Line, Pie, Table) + collapsible LangGraph trace.
=======
# Multilingual-SQL-Data-Analyst
>>>>>>> a9545296b0a6e169b919d42b655b5ad83207e0c7
