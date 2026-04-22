# University FastAPI Production Runbook
Updated: 2026-03-09

This runbook covers Ozan's production Week 7 tasks that happen outside the codebase but must follow repo-backed checks.

Release flow for this runbook:

1. Merge `university/ozan/week7-hardening` into `feature/university-mvp`.
2. Merge `feature/university-mvp` into `develop`.
3. Complete staging validation from `develop`.
4. Merge `develop` into `main`.
5. Run this production deploy flow from `main`.

---

## 1) Production Supabase Project

1. Create a production Supabase project separate from staging.
2. Use the same region profile as staging unless university infra requires another region.
3. Collect and store:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_KEY`
   - production PostgreSQL `DATABASE_URL`
4. Restore no staging data into production unless explicitly approved.

---

## 2) Production Env File

Start from:

```bash
cp .env.production.example .env.production
```

Then fill real values for:

1. `DATABASE_URL`
2. `SECRET_KEY`
3. `OPENAI_API_KEY`
4. `GOOGLE_APPLICATION_CREDENTIALS`
5. `VERIMOR_*`
6. `INTERNAL_METRICS_TOKEN`
7. `REBOOKING_SECRET`
8. `UNIVERSITY_WEB_URL`
9. `SUPABASE_URL`
10. `SUPABASE_SERVICE_KEY`

---

## 3) Launch Gate Preflight

Run before every production deployment:

```bash
python scripts/utils/launch_gate_preflight.py \
  --env-file .env.production \
  --require-production \
  --require-university
```

Do not deploy if any `FAIL` appears.

Before production deploy, also re-check `docs/execution-plan-v2.md` and confirm there is no rollout-critical university requirement left unimplemented.

---

## 4) Database Migration

Load production env, then apply migrations:

```bash
set -a; source .env.production; set +a
APP_ENV=production alembic upgrade head
```

Verify:

1. University tables exist
2. RLS is enabled on:
   - `vets`
   - `vet_availability_slots`
   - `appointments`
3. Latest migrations are applied, including:
   - `f6e2d1c9a4b7`
   - `g7h8i9j0k1l2`

Take a backup snapshot before enabling public traffic.

---

## 5) FastAPI Deploy

This repo already has a production Dockerfile and startup command.

Container behavior:

1. Runs `gunicorn main:app`
2. Uses `uvicorn.workers.UvicornWorker`
3. Exposes `/health` and `/health/detailed`
4. Supports `PORT`, `WORKERS`, and `TIMEOUT`

Recommended deploy sequence:

1. Build and deploy backend image
2. Confirm `/health` returns `healthy`
3. Confirm `/health/detailed` shows healthy database
4. Confirm university routers are enabled only when `UNIVERSITY_FLOW_ENABLED=true`

---

## 6) DNS Coordination

Coordinate with university IT for:

1. Backend/API hostname
2. Frontend hostname
3. TLS / HTTPS ownership and certificate handling
4. Final cutover time window

Minimum DNS validation:

1. `PUBLIC_BASE_URL` resolves to backend
2. `UNIVERSITY_WEB_URL` resolves to frontend
3. No localhost values remain in env

---

## 7) Post-Deploy Smoke Checks

1. Run the university launch checklist in:
   [docs/university_launch_gate_checklist.md](/Users/ozanozak/PycharmProjects/deneme/docs/university_launch_gate_checklist.md)
2. Confirm metrics endpoint requires token
3. Confirm production booking flow works end-to-end
4. Confirm rollback plan is ready:
   [docs/university_rollback_plan.md](/Users/ozanozak/PycharmProjects/deneme/docs/university_rollback_plan.md)
5. Confirm the deployed code came from `main`, not directly from a feature branch.
