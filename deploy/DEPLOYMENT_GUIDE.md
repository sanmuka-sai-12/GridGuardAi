# GridGuardAI — Deployment & Operations Guide (`UI-20`)

## 1. Local Windows Development Startup

```powershell
# 1. Ensure PostgreSQL container is running on port 5433
docker compose up -d postgres

# 2. Apply database migrations cleanly to current head (e5f6a7b8c9d0)
.\.venv\Scripts\alembic.exe upgrade head

# 3. Configure environment credentials (do NOT commit .env)
# Copy .env.example -> .env and set GRIDGUARD_AUTH_SECRET + GRIDGUARD_ADMIN_PASSWORD

# 4. Start FastAPI Backend (port 8000)
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000

# 5. Start React + Vite Frontend (port 5173, proxies /api -> 127.0.0.1:8000)
cd frontend
npm install
npm run dev
```

---

## 2. Low-Cost / Free-Tier Demonstration Deployment

- **Frontend (Static Bundle):** Build `frontend/` (`npm run build` -> `frontend/dist`) and deploy cleanly on free **Vercel**, **Netlify**, or **Cloudflare Pages**, pointing `/api/*` rewrites to the backend URL (or serve via [Dockerfile.frontend](file:///d:/GridGuardAi/deploy/Dockerfile.frontend) + [nginx.conf](file:///d:/GridGuardAi/deploy/nginx.conf)).
- **Backend + PostgreSQL:**
  - Database: Free-tier **Neon** or **Supabase** PostgreSQL 17, migrated via `alembic upgrade head`.
  - Compute: **Render** / **Railway** / **Oracle Cloud Always Free VM** running [Dockerfile.backend](file:///d:/GridGuardAi/deploy/Dockerfile.backend).
  - **Free-Tier Resource Caveat:** LightGBM/RandomForest models + `Qiskit Aer` 6–12 qubit simulations fit comfortably inside `512 MB–1 GB` RAM (`~460 MB` RSS verified); free `512 MB` instances may sleep on inactivity (`~30s` cold start) and should keep `max_local_simulation_qubits <= 12`.

---

Mount the versioned runtime datasets at `/app/data` and the trained model artifacts at `/app/artifacts` for the backend container. The build context excludes both directories and local `.env` files. Supply environment variables through the hosting platform.

## 3. Health Checks, Backups & Security Checklist

- **Liveness / Subsystem Telemetry:** `GET /api/health` and `GET /api/monitoring/health`
- **Database Backup (PostgreSQL):**
  ```powershell
  pg_dump -h 127.0.0.1 -p 5433 -U gridguard_admin -F c -f gridguard_backup.dump gridguard
  ```
- **Production Hardening:** Always set a 64-char random `GRIDGUARD_AUTH_SECRET`, strong `GRIDGUARD_ADMIN_PASSWORD` / `GRIDGUARD_OPERATOR_PASSWORD`, `GRIDGUARD_ENV=production`, and `GRIDGUARDAI_ENABLE_QUANTUM_HW=false` unless valid IBM Quantum quota is intended.
