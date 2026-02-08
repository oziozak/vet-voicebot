# Beauty Salon Pre-Deploy Plan (Revised)
Updated: 2026-02-08

Use each phase below as a self-contained prompt for a coding agent.
Complete one phase at a time, review changes, then continue.

---

## Why this revision exists

The original plan direction is good, but the current repo has baseline mismatches that must be fixed first:

1. `database.py` currently has **duplicate** `get_service_price_flat` definitions.
2. `tests/test_api_endpoints.py` still targets removed legacy Twilio routes (`/voice`, `/handle-speech-stage2`) while production flow is `/api/vapi/chat/completions`.
3. `tests/test_beauty_pivot.py` currently expects Turkish tool description text (`"güzellik salonu"`) but the tool docstring is ASCII.
4. The original plan used `thefuzz`, while current code uses `rapidfuzz` with `fuzzywuzzy` fallback.

This revised plan resolves those first, then continues with pre-deploy hardening.

---

## Phase 0: Baseline Alignment (Mandatory)

### Task
Align test baseline and helper functions with current architecture before adding new features.

### Changes Required

#### 1) Remove duplicate helper in `database.py`
- Keep exactly one `get_service_price_flat` implementation.
- Use one consistent default-clinic policy (`clinic_id=None -> actual_clinic_id=1`) and remove the duplicate version.

#### 2) Add clinic service query helper in `database.py`
Add:
```python
async def get_service_names_for_clinic(db: AsyncSession, clinic_id: int) -> List[str]:
    """Return distinct service names priced for a specific clinic."""
    result = await db.execute(
        select(Service.service_name)
        .join(ClinicServicePrice, Service.id == ClinicServicePrice.service_id)
        .where(ClinicServicePrice.clinic_id == clinic_id)
        .distinct()
        .order_by(Service.service_name)
    )
    return result.scalars().all()
```

#### 3) Fix stale API tests
- Update `tests/test_api_endpoints.py` to stop asserting removed legacy endpoints.
- Replace with tests that validate `/api/vapi/chat/completions` behavior and emergency transfer payload logic.
- If you want to keep legacy tests for historical reference, mark them `xfail` with explicit reason.

#### 4) Resolve beauty tool description mismatch
Pick one and keep it consistent:
1. Change `query_price_beauty` docstring to include `"güzellik salonu"`.
2. Or update test to match normalized/ascii copy if that is your product standard.

Recommended: use Turkish-facing text in docstring and keep test expectation in Turkish.

### Verification
Run:
```bash
pytest -q tests/test_beauty_tools_unit.py
pytest -q tests/test_beauty_pivot.py
pytest -q tests/test_api_endpoints.py
```
All three must pass before Phase 1.

---

## Phase 1: Tenant Resolution Safety + Turkish Response Text

### Task
Prevent silent tenant fallback in production and ensure beauty pricing responses preserve Turkish characters.

### Changes Required

#### 1) Add strict tenant flag
**File:** `settings.py`
```python
STRICT_TENANT_RESOLUTION: bool = _get_env_bool("STRICT_TENANT_RESOLUTION", default=False)
```

**File:** `.env.example`
```env
STRICT_TENANT_RESOLUTION=false  # true in production to prevent test-clinic fallbacks
```

#### 2) Guard `caller_phone` fallback in `api/routers/voice.py`
Current behavior always injects a test number.
Change logic:
- If strict mode: keep `caller_phone=None` and continue.
- If non-strict: keep existing test fallback.

#### 3) Guard `clinic_phone` fallback in `api/routers/voice.py`
- In strict mode: reject request with fallback OpenAI-style JSON response.
- In non-strict mode: keep existing test fallback.

Important ordering fix:
- `requested_model` is currently computed **after** fallback extraction.
- Move `requested_model` extraction above strict fallback checks (or avoid passing it there).

#### 4) Turkish character fix in `tools/pricing.py`
Update beauty response strings to Turkish characters:
- `hakkında`, `anlayamadım`, `Lütfen`, `tanımlı`, `ücreti`, `Türk Lirası`, `Lirasıdır`, etc.
- Apply both single-service and multi-service haircut response paths.

#### 5) Keep vet text unchanged
Only update `query_price_beauty` user-facing strings unless explicitly needed elsewhere.

### Tests to add
Create `tests/test_phase1_safety.py`:
1. `STRICT_TENANT_RESOLUTION=True` + missing `clinic_phone` => returns graceful error response and does not use test clinic fallback.
2. `STRICT_TENANT_RESOLUTION=False` + missing `clinic_phone` => existing fallback still works.
3. `STRICT_TENANT_RESOLUTION=True` + missing `caller_phone` => flow continues with `caller_phone=None`.
4. Beauty pricing outputs Turkish characters correctly.

### Verification
```bash
pytest -q tests/test_phase1_safety.py
pytest -q tests/test_beauty_tools_unit.py
pytest -q tests/test_beauty_pivot.py
```

---

## Phase 2: Beauty Service Validation + Working Hours Guard

### Task
Add server-side validation to prevent invalid beauty services and out-of-hours bookings.

### Changes Required

#### 1) Service validation in `tools/appointments.py` (`create_appointment`)
For beauty only:
- Load clinic-specific services via `database.get_service_names_for_clinic(...)`.
- Normalize user input with `_normalize_beauty_text` from `tools/pricing.py`.
- Exact normalized match first.
- Fuzzy fallback using `WRatio` from the same stack already used in repo.
- If no good match, return:
```text
Bu hizmeti sunmuyoruz. Sunduğumuz hizmetler: ...
```

Dependency note:
- Do not introduce `thefuzz` unless you also update dependencies.
- Reuse existing `rapidfuzz`/`fuzzywuzzy` pattern for consistency.

#### 2) Working-hours guard in `services/appointment_service.py`
In `schedule_event()`, after `start/end` calculation and before availability check:
- Reject if outside `[working_hours_start, working_hours_end]`.
- Return status `rejected` with user-friendly message.

#### 3) Handle rejected status in `tools/appointments.py`
In `create_appointment`, map:
```python
if status == "rejected":
    return result.get("message", "Bu saat uygun değil.")
```

#### 4) Type consistency
Update `handle_appointment_request` signature to accept `pet_id: int | None` to match current beauty flow.

### Tests to add
Create `tests/test_phase2_validation.py`:
1. Invalid beauty service returns available service list.
2. Fuzzy-matchable service normalizes to canonical clinic service.
3. Out-of-hours booking returns rejection message.
4. Vet flow remains unchanged (still uses pet logic and no beauty service gate).

### Verification
```bash
pytest -q tests/test_phase2_validation.py
pytest -q tests/test_beauty_tools_unit.py
pytest -q tests/test_appointment_tools.py
```

---

## Phase 3: Real Callback Workflow (No Fake Human Handoff)

### Task
Add a real callback pipeline for beauty calls asking for a human.

### Changes Required

#### 1) Schema updates in `database.py`
Add to `Clinic`:
```python
owner_phone = Column(String, nullable=True)
```

Add new model:
```python
class CallbackRequest(Base):
    __tablename__ = "callback_requests"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    caller_phone = Column(String, nullable=True)
    caller_name = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))

    clinic = relationship("Clinic")
```

#### 2) DB helper
Add:
```python
async def create_callback_request(
    db: AsyncSession,
    clinic_id: int,
    caller_phone: str | None,
    caller_name: str | None,
    reason: str | None,
) -> CallbackRequest:
    ...
```

#### 3) Add `request_callback` tool in `tools/misc.py`
- Do not replace file blindly; append new tool while preserving existing tools.
- Read `clinic_context` + `user_call_context`.
- Persist callback request.
- Send SMS to `Clinic.owner_phone` via `notifications.send_sms(..., fire_and_forget=True)`.
- If SMS fails, tool should still return success if DB save succeeded.

#### 4) Add tool to beauty agent only
**File:** `agent.py`
- Add `request_callback` to beauty tool list.
- Keep vet list unchanged.

#### 5) Update beauty prompt rule 17
**File:** `prompts/agent_prompt_beauty.py`
- Explicitly instruct calling `request_callback` for human-handoff intent.
- Keep “no transfer” policy for beauty.

#### 6) Add dashboard endpoint for callbacks
**File:** `api/routers/dashboard.py`
Add endpoint:
- `GET /{clinic_slug}/callbacks` (mounted under `/api/v1` by `main.py`)
- Returns pending callbacks ordered by latest first.
- Keep existing auth dependency behavior.

#### 7) Migration
Create and apply Alembic migration for:
- `clinics.owner_phone`
- new `callback_requests` table

### Tests to add
Create `tests/test_phase3_callback.py`:
1. `request_callback` creates DB record.
2. Beauty tool list includes `request_callback`.
3. Vet tool list does not include `request_callback`.
4. Dashboard callbacks endpoint returns pending items.

### Verification
```bash
pytest -q tests/test_phase3_callback.py
pytest -q tests/test_beauty_pivot.py
pytest -q tests/test_beauty_tools_unit.py
```

---

## Phase 4: Observability for Appointment Tools + Protected Metrics Endpoint

### Task
Instrument appointment tools and expose metrics safely.

### Changes Required

#### 1) Instrument appointment tools in `tools/appointments.py`
Apply existing observability pattern to:
- `create_appointment`
- `list_appointments`
- `modify_appointment`
- `find_and_confirm_cancellation`
- `confirm_cancellation`

Recommended statuses:
- `success`, `duplicate`, `suggestion`, `rejected`, `invalid`, `validation_failed`, `not_found`, `error`

#### 2) Add metrics endpoint
Create `api/routers/metrics.py`:
```python
from fastapi import APIRouter
from observability import get_metrics_snapshot

metrics_router = APIRouter(prefix="/internal", tags=["internal"])

@metrics_router.get("/metrics")
async def metrics():
    return get_metrics_snapshot()
```

Register in `main.py`:
```python
from api.routers.metrics import metrics_router
app.include_router(metrics_router)
```

#### 3) Protect metrics endpoint
Do not leave metrics open in production. Add one of:
1. Internal token header check (`INTERNAL_METRICS_TOKEN` env-based).
2. Private network / reverse-proxy ACL.

Recommended: token guard now, network guard in deployment.

### Tests to add
Create `tests/test_phase4_observability.py`:
1. `create_appointment` increments `tool_calls` metric.
2. `GET /internal/metrics` returns `counters` and `durations`.
3. Metrics endpoint requires token when token is configured.

### Verification
```bash
pytest -q tests/test_phase4_observability.py
pytest -q tests/test_beauty_tools_unit.py
```

---

## Go / No-Go Checklist

Before real salon deployment:

- [ ] `STRICT_TENANT_RESOLUTION=true` in production.
- [ ] No default test clinic fallback in production traffic.
- [ ] Beauty service validation active.
- [ ] Working-hours guard active.
- [ ] Callback tool stores DB records and sends owner SMS.
- [ ] Beauty pricing responses preserve Turkish characters.
- [ ] Appointment tools emit observability metrics.
- [ ] `/internal/metrics` is protected.
- [ ] Targeted phase test suites all pass.
- [ ] Real salon phone number + Google Calendar connected.
- [ ] End-to-end Vapi call test completes booking and callback paths.

---

## Rollback Strategy

- Set `STRICT_TENANT_RESOLUTION=false` to re-enable fallback behavior (temporary only).
- Remove `request_callback` from beauty tool list without reverting migrations.
- Gate beauty service validation with a feature flag if rollout issues appear.
- Metrics endpoint can be disabled by router removal or token enforcement.
- Vet behavior remains isolated and unchanged throughout.

---

## Phase 5: Launch Gate (Operational)

This phase is operational hardening before first real salon deployment.

### Required artifacts

1. Preflight script:
   - `scripts/utils/launch_gate_preflight.py`
2. Launch checklist:
   - `docs/launch_gate_checklist.md`

### Verification

```bash
python scripts/utils/launch_gate_preflight.py --require-production
pytest -q
```

### Exit criteria

1. Preflight returns zero fail items.
2. Full test suite remains green.
3. API smoke scenarios in `docs/launch_gate_checklist.md` pass.
4. Canary rollout to 1 salon is stable for 24h.
