# Task Management App

FastAPI web app connected to PostgreSQL with login, dashboard, and daily task CRUD (Kanban, timeline, workflows).

## Setup
1. Install Python 3.10+
2. `pip install -r requirements.txt`
3. Configure `.env` (see `.env.example`)
4. Create database `TASK` in PostgreSQL
5. Run `python seed.py` then `python run.py` (or `bash run.sh`)
6. Open http://localhost:8000, login admin / admin123

## Structure
- app/ backend + templates
- migrations/ SQL DDL
- run.sh / push.sh
