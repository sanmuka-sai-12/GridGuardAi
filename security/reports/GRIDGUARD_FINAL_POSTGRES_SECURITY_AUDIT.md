# GridGuardAI v4 — Final PostgreSQL Security & TLS Audit

- **Audit Area:** `AUDIT 2 — PostgreSQL Security and TLS`
- **Audit Mode:** Strict Read-Only (`2026-12-04T23:42:00+05:30`)
- **Overall Area Status:** **`PASS` (Local Docker Loopback Mode)** / **`PARTIAL` (External Network Deployment Pre-requisite: TLS `off`)**

---

## 1. Detailed Findings

### Finding `PG-SEC-01`: Least-Privilege Runtime Role, Schema ACLs & Password Encryption
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`**
- **Existing Implementation:** [001_roles_and_schema_privileges.sql](file:///d:/GridGuardAi/security/sql/001_roles_and_schema_privileges.sql), [session.py](file:///d:/GridGuardAi/data_platform/db/session.py), [alembic/env.py](file:///d:/GridGuardAi/alembic/env.py), [logging_utils.py](file:///d:/GridGuardAi/data_platform/logging_utils.py).
- **Execution Evidence:** Live query against PostgreSQL `17.11` (`localhost:5433`, container `gridguard-postgres`):
  - `current_user = 'gridguard_runtime'`, `rolsuper = False`, `rolcreatedb = False`, `rolcreaterole = False`, `rolbypassrls = False`, `rolcanlogin = True`.
  - `password_encryption = 'scram-sha-256'`.
  - `alembic_version` & DDL owned exclusively by `gridguard_migrator` (`rolsuper = False`); `gridguard_runtime` blocked from DDL, `DROP`, `DELETE`, and `alembic_version` writes (`test_check73_live_postgres_least_privilege_boundaries PASSED`).
  - `.env` hardened to owner-only read (`kudir:(R)`, `BUILTIN\Administrators:(F)`, `NT AUTHORITY\SYSTEM:(F)`; `Authenticated Users` and `BUILTIN\Users` removed); connection strings redacted via `redact_secrets`.
- **Affected Files:** [docker-compose.yml](file:///d:/GridGuardAi/docker-compose.yml), `.env`, [session.py](file:///d:/GridGuardAi/data_platform/db/session.py).
- **Blocks Data Pipeline Closure?:** **No**.
- **Verification Procedure:** `pytest tests/unit/test_security_phase1.py -v`.

### Finding `PG-SEC-02`: Network Exposure Bounded to `127.0.0.1` vs. Container `ssl = off` & `pg_hba` Local `trust`
- **Severity:** `MEDIUM` *(High only if exposed beyond localhost)*
- **Status:** **`PARTIAL`** *(Safe for single-host loopback; TLS required prior to multi-host deployment)*
- **Existing Implementation:** [docker-compose.yml](file:///d:/GridGuardAi/docker-compose.yml#L10-L11) publishes port `${POSTGRES_BIND_HOST:-127.0.0.1}:${POSTGRES_PORT:-5433}:5432`. Inside the container, `SHOW listen_addresses` = `*`, `SHOW ssl` = `off`, and `pg_hba_file_rules` uses `trust` only for container-internal `127.0.0.1`/`::1`/`local` and `scram-sha-256` for external Docker bridge/host connections (`('host', ['all'], ['all'], 'all', 'scram-sha-256', None)`).
- **Root Cause:** Default `postgres:17` Docker image initializes without TLS certificates (`ssl = off`) and with container-local `trust` lines; host access traverses Docker bridge and hits `scram-sha-256`.
- **Security Impact:** Host port `5433` is bound exclusively to `127.0.0.1` (not exposed on external LAN/WAN), mitigating remote sniffing on this development laptop; however, deploying backend and Postgres on separate hosts without enabling `ssl = on` + `hostssl ... scram-sha-256` would expose credentials/queries over the network.
- **Recommended Remediation:**
  1. Keep `127.0.0.1` host binding documented for local single-host operation.
  2. Before any multi-host/staging deployment, mount server TLS cert/key in Docker Postgres, set `ssl=on`, enforce `hostssl` in `pg_hba.conf`, and require `sslmode=verify-full` / `require` in `DATABASE_URL` & `ALEMBIC_DATABASE_URL`.
- **Blocks Data Pipeline Closure?:** **No** (single-host `127.0.0.1` verified; explicit TLS gate documented as non-blocking pre-external-deployment requirement).
- **Verification Procedure:** Check `docker ps` port binding (`127.0.0.1:5433->5432`), `SHOW ssl`, and `SELECT * FROM pg_hba_file_rules`.
