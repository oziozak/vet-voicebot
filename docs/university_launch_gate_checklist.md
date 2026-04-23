# University Launch Gate Checklist
Updated: 2026-03-09

This checklist is the final go/no-go gate for the university veterinary launch.

Current staging status as of 2026-04-23:

- PASS: user registration / login
- PASS: booking
- PASS: patient cancel
- PASS: vet cancel
- PASS: rebooking
- PASS: cancelled-slot reuse
- PASS: concurrency / single-winner slot booking
- PASS: Google Calendar create flow
- BLOCKED: Verimor SMS delivery (`HTTP 401 Geçersiz kullanıcı adı/şifre`)
- NOT READY: production launch

---

## 1) Branch + Baseline

1. Merge `university/ozan/week7-hardening` into `feature/university-mvp`.
2. Merge `feature/university-mvp` into `develop`.
3. Run staging validation from `develop`.
4. Only after staging sign-off, merge `develop` into `main` and deploy production from `main`.
5. Confirm latest backend tests:
   `pytest -q`
6. Confirm university critical suites:
   `pytest -q tests/test_university_services.py tests/test_university_router_and_tools_unit.py tests/test_api_endpoints.py`
7. Re-check `docs/execution-plan-v2.md` and confirm there are no rollout-critical university items left unimplemented.

Pass criteria:

1. No failing tests.
2. Only expected PostgreSQL-only skips are allowed.
3. No rollout-critical item remains open in `docs/execution-plan-v2.md`.

---

## 2) Production Preflight

Run:

```bash
python scripts/utils/launch_gate_preflight.py \
  --env-file .env.production \
  --require-production \
  --require-university
```

Pass criteria:

1. `APP_ENV=production`
2. `DATABASE_URL` is PostgreSQL asyncpg, not SQLite
3. `STRICT_TENANT_RESOLUTION=true`
4. `INTERNAL_METRICS_TOKEN` is set
5. `ALLOWED_ORIGINS` and `ALLOWED_HOSTS` do not contain localhost
6. `LOG_REDACT_PII=1`
7. `UNIVERSITY_FLOW_ENABLED=true`
8. `REBOOKING_SECRET` is set
9. `UNIVERSITY_WEB_URL` is a real HTTPS domain
10. `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are set
11. `GOOGLE_APPLICATION_CREDENTIALS` points to an existing file
12. `VERIMOR_USERNAME`, `VERIMOR_PASSWORD`, and `VERIMOR_HEADER` are set

If any `FAIL` appears, do not deploy.

---

## 3) Database + Supabase Gate

1. Production Supabase project exists and is separate from staging.
2. Run:
   `APP_ENV=production alembic upgrade head`
3. Verify RLS:
   - `vets`
   - `vet_availability_slots`
   - `appointments`
4. Verify production storage bucket / public photo URLs work for vet photos.
5. Take a backup snapshot before launch.

---

## 4) University Booking Smoke Tests

Run against staging first, then production after deploy.

Required scenarios:

1. List vets
2. List slots for one vet
3. Create booking
4. Cancel by patient
5. Cancel by vet
6. Rebook with valid token
7. Rebook with expired/used token
8. Verify appointment appears correctly in vet dashboard

Pass criteria:

1. No double booking
2. One-time rebooking token behavior holds
3. Cancellation frees the slot
4. Booking path returns real data, not mock data

---

## 5) Agent / Notification Gate

1. Vapi full flow completes without 500s.
2. Turkish SMS text renders correctly.
3. Google Calendar event is created and later cleaned up correctly on cancellation.
4. No raw DB exceptions are returned from booking, cancellation, or rebooking flows.

Current staging evidence:

1. Google Calendar create flow is passing in staging as of 2026-04-23.
2. SMS is currently failing in staging because Verimor returns `401 Geçersiz kullanıcı adı/şifre`.
3. Do not mark this gate PASS until one booking SMS and one cancellation / rebooking SMS are actually received or at least accepted by Verimor with a campaign ID.

---

## 6) Launch Ops Gate

1. Production DNS is pointed at the correct backend/frontend targets.
2. FastAPI production deploy is healthy.
3. Next.js production deploy is healthy.
4. Metrics endpoint is protected and reachable internally.
5. Rollback plan is reviewed and ready.

---

## 7) Go / No-Go Decision

Go only if:

1. Preflight is all PASS with no FAIL.
2. UAT is signed off by university stakeholders.
3. Load test result remains `1 success / 49 slot_unavailable / 0 error`.
4. Rollback plan owners and commands are confirmed.
5. `develop` has been merged into `main` only after staging validation is complete.

If any critical issue appears:

1. Stop go-live.
2. Roll back using `docs/university_rollback_plan.md`.
3. Fix on branch.
4. Re-run preflight and smoke tests.
