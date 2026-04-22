# Istanbul University Rollout Plan

## Summary

This plan is the rollout path for taking the university veterinary flow from the current repo state into real-world testing and then production.

Current status:
- Backend full test suite is green locally.
- University-critical test suites are green locally.
- Staging and production preflight scripts already exist.
- Production runbook, staging runbook, and rollback plan already exist.

The remaining work is release alignment, environment setup, external integration verification, real-world staging validation, and controlled production cutover.

## Current Infra State

Current known infrastructure inventory:

- Supabase projects visible:
  - `vet-voicebot-production`
  - `vet-voicebot-staging`
  - `vionera-university-dev`
- All visible Supabase projects are in `eu-central-1`.
- Render services visible:
  - `vet-voicebot` — Docker service, currently showing failed deploy
  - `vet-db-new` — PostgreSQL 17, available
  - `vet-redis` — Valkey 8, available
- Vercel currently has no project created for `university-web`.

Operational status from rollout work:

- Local staging preflight passed.
- Staging database connection worked.
- Staging Alembic migrations were applied successfully.
- Staging university seed ran successfully after fixing the seed query issue.
- Render env variables are already configured.
- Vercel env variables are not configured yet.

## Branch Strategy

Use a standard release flow instead of deploying from the feature branch directly.

- `feature/university-mvp`: collect final university changes and fixes
- `develop`: staging deployment, pilot validation, and bug-fix verification
- `main`: production deployment branch

Required branch flow:
1. Merge `university/ozan/week7-hardening` into `feature/university-mvp`.
2. Merge `feature/university-mvp` into `develop`.
3. Deploy staging from `develop`.
4. Fix pilot issues on `feature/university-mvp`, then merge forward again into `develop`.
5. After staging sign-off, merge `develop` into `main`.
6. Deploy production only from `main`.

## Implementation Rule

`docs/execution-plan-v2.md` remains a required source-of-truth checklist during implementation.

Before calling the rollout ready:
- Re-check `docs/execution-plan-v2.md` for any required university items that were missed, deferred, or never merged.
- Treat both explicit checklist items and required implementation details in the document as mandatory if they affect rollout safety, backward compatibility, staging readiness, production readiness, or stakeholder testing.
- Implement any missing required items from `docs/execution-plan-v2.md` before declaring staging or production ready.
- Re-run the relevant tests and preflight checks after each such addition.

This means rollout work is not limited to this document alone. If `docs/execution-plan-v2.md` contains an unfinished requirement that matters for launch, it must be included in implementation.

## Staging Rollout

### Environment setup

- Create or confirm a separate Supabase staging project in EU Frankfurt.
- Prepare `.env.staging` with all required backend settings:
  - `APP_ENV=staging`
  - `DATABASE_URL`
  - `SECRET_KEY`
  - `OPENAI_API_KEY`
  - `PUBLIC_BASE_URL`
  - `ALLOWED_ORIGINS`
  - `ALLOWED_HOSTS`
  - `INTERNAL_METRICS_TOKEN`
  - `STRICT_TENANT_RESOLUTION=true`
  - `UNIVERSITY_FLOW_ENABLED=true`
  - `REBOOKING_SECRET`
  - `UNIVERSITY_WEB_URL`
  - `SUPABASE_URL`
  - `SUPABASE_SERVICE_KEY`
  - `GOOGLE_APPLICATION_CREDENTIALS`
  - `VERIMOR_USERNAME`
  - `VERIMOR_PASSWORD`
  - `VERIMOR_HEADER`
- Prepare frontend staging env for `university-web`:
  - `NEXT_PUBLIC_API_BASE_URL`
  - `NEXT_PUBLIC_CLINIC_SLUG`
  - `NEXT_PUBLIC_SUPABASE_URL`
  - `NEXT_PUBLIC_SUPABASE_ANON_KEY`

### Backend and DB

- Run `python scripts/utils/staging_preflight.py --env-file .env.staging`.
- Clear all `FAIL` results before deploying.
- Apply migrations to staging with Alembic.
- Verify RLS for `vets`, `vet_availability_slots`, and `appointments`.
- Seed university staging data.
- Verify test vets that need authenticated actions are linked to real user accounts.
- Deploy backend using the repo’s Docker-based path.
- Verify `/health` and `/health/detailed`.

### Frontend

- Deploy `university-web` to a staging frontend environment.
- Point it to the staging backend and staging Supabase project.
- Verify the live frontend uses real APIs rather than mock data for:
  - vets
  - slots
  - booking
  - appointments
  - cancellation
  - rebooking
- Confirm rebooking links use the staging frontend hostname.

## Pilot Validation

Run staging validation in this order:

1. Internal smoke tests.
2. Limited real-user pilot.
3. University stakeholder UAT.

Required staging scenarios:
- list vets
- list slots
- create booking
- cancel by patient
- cancel by vet
- rebook with valid token
- reject expired token
- reject used token
- verify appointment appears in vet dashboard
- verify Google Calendar create/delete behavior
- verify Turkish SMS text renders correctly
- verify Vapi full flow completes without raw server errors

Required load-test result:
- `1 success`
- `49 slot_unavailable`
- `0 error`

If staging reveals bugs:
- fix on `feature/university-mvp`
- merge forward into `develop`
- re-run staging validation

## Deferred Engineering Issues

These issues are important, but they are intentionally deferred until after staging rollout unless one of them blocks deployment or causes real failures.

- Scheduler singleton risk:
  - `main.py` starts the scheduler during app lifespan.
  - `Dockerfile` defaults to `WORKERS=4`.
  - This can cause scheduled jobs to run multiple times in production unless the scheduler is isolated or workers are constrained.
- `database.py` is too large and too coupled:
  - engine/session setup, models, auth DB integration, and query helpers are all mixed in one file.
  - Not an immediate blocker, but it increases maintenance risk.
- Pydantic v2 drift:
  - old `class Config` / `orm_mode` and `max_items` usage still exist and produce warnings in test runs.
  - Should be cleaned before major dependency upgrades.
- Dependency bloat:
  - dependency list is large and has overlapping packages.
  - Needs audit and trimming after rollout stabilization.

Tracking rule:

- Do not forget these items after rollout work.
- Keep them in the post-staging / post-launch engineering backlog.
- If any one of them becomes a real staging or production blocker, fix it immediately instead of deferring it.

## Immediate Next Steps

From the current infrastructure state, the next deployment tasks are:

1. Backend staging on Render:
   - use the existing `vet-voicebot` service instead of creating a new backend service unless Render settings are unusable
   - inspect the failed deploy logs first
   - confirm the service points to the correct repo and branch (`develop`)
   - confirm Docker deploy settings match the repo layout
   - redeploy using the staging environment variables already configured in Render
2. Frontend staging on Vercel:
   - create a new Vercel project from the repo
   - set the project root to `university-web`
   - configure staging env vars:
     - `NEXT_PUBLIC_API_BASE_URL`
     - `NEXT_PUBLIC_CLINIC_SLUG`
     - `NEXT_PUBLIC_SUPABASE_URL`
     - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
   - deploy from `develop`
3. Live staging validation:
   - verify backend `/health` and `/health/detailed`
   - verify frontend can list vets and slots
   - verify booking, patient cancel, vet cancel, and rebooking
   - run the load test and confirm the expected single-winner booking result

## Production Rollout

Production starts only after staging sign-off.

- Prepare `.env.production` from `.env.production.example`.
- Run:
  - `python scripts/utils/launch_gate_preflight.py --env-file .env.production --require-production --require-university`
- Do not deploy if any `FAIL` appears.
- Apply production migrations.
- Verify production Supabase, RLS, storage URLs, DNS, and HTTPS.
- Confirm rollback readiness using `docs/university_rollback_plan.md`.
- Merge `develop` into `main`.
- Deploy production from `main`.
- Run post-deploy smoke checks immediately.

## Validation Checklist

Run before staging deployment:
- `pytest -q`
- `pytest -q tests/test_university_services.py tests/test_university_router_and_tools_unit.py tests/test_api_endpoints.py`
- `python scripts/utils/staging_preflight.py --env-file .env.staging`

Run before production deployment:
- `pytest -q`
- `pytest -q tests/test_university_services.py tests/test_university_router_and_tools_unit.py tests/test_api_endpoints.py`
- `python scripts/utils/launch_gate_preflight.py --env-file .env.production --require-production --require-university`

## Timeline

Estimated time from current repo state:
- staging pilot ready: `2-4 working days` if external infra is partly ready
- first bug-fix cycle after live staging tests: `1-3 working days`
- production cutover after sign-off: `1-2 working days`

Realistic end-to-end path:
- `4-9 working days`

Main schedule risks:
- staging or production env setup
- DNS and domain coordination
- Supabase project readiness
- Google credentials / Calendar access
- Verimor SMS access
- stakeholder availability for UAT
