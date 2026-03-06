# Week 5-6 Staging Setup (University Flow)

This runbook sets up a separate staging environment with its own Supabase project.

## 1) Create a dedicated Supabase staging project

- Region: EU (Frankfurt) to match production latency profile.
- Keep staging and production projects fully separate.
- In Supabase Dashboard copy:
  - Project URL (`SUPABASE_URL`)
  - Service Role Key (`SUPABASE_SERVICE_KEY`)
  - Postgres connection string (for `DATABASE_URL`)

## 2) Prepare backend staging env

```bash
cp .env.staging.example .env.staging
```

Fill `.env.staging` with staging values:
- `APP_ENV=staging`
- `DATABASE_URL` (Supabase Postgres URL, asyncpg format)
- `UNIVERSITY_FLOW_ENABLED=true`
- `REBOOKING_SECRET`
- `UNIVERSITY_WEB_URL` (staging frontend URL)
- `SUPABASE_URL`
- `SUPABASE_SERVICE_KEY`
- core secrets (`SECRET_KEY`, `OPENAI_API_KEY`)

## 3) Run staging preflight

```bash
python scripts/utils/staging_preflight.py --env-file .env.staging
```

Fix all `FAIL` checks before deploying.

## 4) Apply schema to staging DB

```bash
APP_ENV=staging DATABASE_URL="<staging-db-url>" alembic upgrade head
```

## 5) Verify university RLS on staging

Run in Supabase SQL editor:

```sql
select tablename, rowsecurity
from pg_tables
where schemaname='public'
  and tablename in ('vets','vet_availability_slots','appointments');

select tablename, policyname, cmd, roles
from pg_policies
where schemaname='public'
  and tablename in ('vets','vet_availability_slots','appointments');
```

Expected: rowsecurity enabled and 5 read policies present.

## 6) Seed and smoke test

```bash
APP_ENV=staging python seed_university_data.py
pytest -q tests/test_university_services.py
```

## 7) Run concurrent booking load test (Task 5)

```bash
APP_ENV=staging python scripts/utils/university_booking_load_test.py --requests 50 --clinic-slug istanbul-universitesi-vet
```

Expected result:
- `success: 1`
- `slot_unavailable: 49`
- `error: 0`
- `RESULT: PASS`

## 8) Deploy staging app instance

- Deploy backend using `.env.staging`.
- Point staging frontend to staging backend API URL.
- Confirm booking -> cancel -> rebook flow works end-to-end.
