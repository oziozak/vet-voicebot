# University Next Phase Plan
Updated: 2026-04-24

This plan replaces the need for another large scattered planning document. It is based on the current `develop` branch state after the latest university/auth/frontend/SMS-related changes.

## 1. What Changed Recently

Recent functional changes on `develop`:

- University web auth flow was improved.
- Forgot-password and reset-password pages were added to the frontend.
- Backend password validation was tightened:
  - minimum 8 characters
  - reset cannot reuse the current password
- Frontend error parsing was hardened for nested JSON error payloads.
- University slot deletion was made safer:
  - booked/blocked slots cannot be deleted
  - slots linked to appointment history also cannot be deleted
- Verimor SMS logging/status metadata was improved for debugging.
- University rollout/status docs were consolidated into `docs/university_status.md`.

Observed local-only changes:

- `.env.staging.example` removes legacy Twilio variables from the staging example.
- `app.log` is dirty but not a product change.

Focused backend validation run after reviewing these changes:

- `tests/test_auth_password_validation.py`
- `tests/test_university_router_and_tools_unit.py`
- `tests/test_verimor_sms.py`

Result: `21 passed`

## 2. Current Read of the Project

The university product itself is in much better shape than the repo structure.

Product-wise:

- Core university website flows look close to staging-complete.
- Auth/reset flow is now materially better.
- Slot deletion safety is in a safer place.
- SMS remains the main external blocker.

Repo-wise:

- The frontend is reasonably isolated in `university-web/`.
- The backend is still a monolith with too many top-level files (`main.py`, `auth.py`, `database.py`, `settings.py`, `agent.py`, `notifications.py`, etc.).
- University, vet, and beauty concerns still live in the same backend package surface.
- Legacy/noise artifacts still sit at repo root (`app.log`, `*.db`, `backup.sql`, `gcloud-credentials.json`, `gereksiz/`).
- The repo feels messy mainly because of structure and boundaries, not because the current code changes are bad.

## 3. Delivery Plan Before Any Major Refactor

### A. Close the remaining launch blocker

1. Resolve Verimor credential/auth issue.
2. Re-run these university SMS scenarios on staging:
   - patient booking SMS
   - vet cancel -> rebooking SMS
   - real-device delivery verification
3. Save one clean log sample for each SMS path after the provider issue is fixed.

### B. Re-run targeted regression after the recent changes

1. Forgot password request flow.
2. Reset password with:
   - valid new password
   - too-short password
   - same-as-current password
   - invalid/expired token
3. Patient appointment list and cancel flow.
4. Vet dashboard cancel flow and rebooking link generation.
5. Slot deletion rules:
   - free slot deletable
   - booked slot blocked
   - historical slot blocked
6. Structured backend errors must render clearly in the frontend.

### C. Production readiness

1. Finalize real production values for:
   - backend domain
   - frontend domain
   - SendGrid sender identity
   - Verimor credentials
2. Re-check `docs/university_fastapi_production_runbook.md`.
3. Run production preflight using `.env.production`.
4. Deploy backend first, then frontend.
5. Run production smoke tests:
   - login
   - forgot/reset password
   - vet listing
   - slot booking
   - patient cancel
   - vet cancel + rebooking
   - SMS delivery

## 4. Reorganization Decision

Yes, the codebase should be reorganized, but not with a big-bang rewrite.

Recommended rule:

- Stabilize launch-critical behavior first.
- Then do a phased structural cleanup with compatibility shims and green tests at each step.

Do **not** start by rewriting the agent, tools, and all routers together. That is the highest-risk path.

## 5. Incremental Reorganization Plan

### Phase 1: Repo hygiene

Goal: reduce noise without changing runtime behavior.

1. Keep `docs/university_status.md` as the single status file.
2. Move or remove non-source noise from repo root where appropriate:
   - `app.log`
   - local `*.db` artifacts
   - `backup.sql`
   - `gereksiz/`
3. Make sure credential-bearing local files are not treated as normal source assets.
4. Keep `.env.*.example` files aligned with the real integration set.

### Phase 2: Create a real backend package boundary

Goal: stop growing the root-level file sprawl.

Target shape:

```text
app/
  main.py
  core/
  api/
  domains/
  integrations/
  ai/
```

Implementation order:

1. Add `app/` package.
2. Keep current root `main.py` as a thin entrypoint that imports from `app.main`.
3. Move shared internals first:
   - `settings.py` -> `app/core/settings.py`
   - `context.py` -> `app/core/context.py`
   - `logger_config.py` -> `app/core/logging.py`
   - `observability.py` -> `app/core/observability.py`
4. Leave temporary compatibility imports in old paths until the codebase is fully switched.

### Phase 3: Isolate integrations from domain logic

Goal: separate provider code from business rules.

Move toward:

- `app/integrations/verimor.py`
- `app/integrations/calendar.py`
- `app/integrations/email.py`
- `app/integrations/storage.py`

Then keep business flows in domain services rather than calling provider modules from mixed locations.

### Phase 4: Split domains explicitly

Goal: stop mixing university/vet/beauty concerns in the same surface area.

Target direction:

- `app/domains/university/`
- `app/domains/vet/`
- `app/domains/beauty/`

For university, move first:

- university routers
- university booking/cancellation/rebooking services
- university schemas/types that are domain-specific

Do not force a full voice-agent split in the first pass. The university domain is safer to isolate first because its API surface is already relatively clear.

### Phase 5: Normalize backend API and service boundaries

Goal: make file ownership obvious.

Desired boundaries:

- routers: HTTP contract only
- services: business rules/orchestration
- integrations: third-party IO
- schemas: request/response/data models
- domain package owns its tests

This should reduce the current cross-import pattern between top-level modules, `services/`, `tools/`, and `api/routers/`.

## 6. Refactor Guardrails

Every reorganization step should keep these constraints:

1. No API contract break for the frontend unless explicitly planned.
2. No env var rename unless docs and deployment configs change in the same step.
3. No mixed refactor + feature work in the same PR.
4. Keep old import paths as shims during transition when needed.
5. Run focused tests after each phase before moving on.

## 7. Recommended Immediate Sequence

Use this order:

1. Finish Verimor/SMS validation.
2. Run the final university staging regression.
3. Prepare production env and deploy checklist.
4. After launch stabilization, do Phase 1 repo hygiene.
5. Then do Phase 2 package boundary.
6. Then isolate university domain code.

This gets the product out without locking in the current messy shape as the long-term structure.
