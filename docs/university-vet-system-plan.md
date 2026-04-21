# Technical Plan (Revised): Istanbul University Veterinary Appointment System

## 1. Project Summary

Build a veterinary appointment system for Istanbul University where:
- Vets upload and manage availability
- Patients book from a website by selecting a specific vet
- Voice agent books with the same vet-selection rules
- Vet cancellation sends SMS with a secure rebooking link
- Supabase is used as managed Postgres/Storage, while FastAPI remains the business-logic layer

---

## 2. Core Decisions (Locked)

1. **Single write path:** all appointment/slot/cancel writes go through FastAPI.
2. **Slot table is source of truth:** Google Calendar is only for confirmed appointment sync and visibility.
3. **No direct booking writes from frontend:** website and agent call the same backend booking endpoint.
4. **Phased auth migration:** do not remove FastAPI auth on day one.
5. **Security first:** clinic-scoped authorization, one-time rebooking tokens, auditability.

---

## 3. Current State vs Target State

| Aspect | Current (Vionera) | Revised Target (University) |
|---|---|---|
| Slot source | Google Calendar free/busy | `vet_availability_slots` in DB |
| Vet selection | Single-clinic flow | Required vet selection |
| Booking channels | Voice agent | Voice agent + patient website |
| Write path | Backend | Backend only (all channels) |
| Auth | FastAPI-Users + JWT | Phase 1 keep FastAPI auth, Phase 2 optional Supabase Auth |
| Database | PostgreSQL/SQLite | Supabase PostgreSQL |
| Storage | Local/existing | Supabase Storage for vet photos |
| Cancellation | Existing flow | Vet cancellation + secure rebooking link + SMS |

---

## 4. Architecture Overview

```text
Patient Web (Next.js)         Voice Agent (Vapi)
        |                           |
        | HTTPS                     | webhook
        v                           v
                 FastAPI (single business layer)
                 - auth checks
                 - booking rules
                 - conflict control
                 - cancellation + SMS
                 - calendar sync
                         |
                         v
                Supabase Postgres + Storage
                         |
                         v
                  Google Calendar (confirmed appts only)
```

### Channel data flow

- **Website read path**
  - Public pages (`/vets`) can read safe/public data.
  - Authenticated pages (`/appointments`, available slots) use backend endpoints.

- **Website write path**
  - `POST /appointments`, `POST /rebook`, `POST /cancel` always go through FastAPI.

- **Voice write path**
  - Agent tools call FastAPI only; same booking transaction logic as website.

This prevents drift between channels and keeps race-condition handling in one place.

---

## 5. Data Model (Revised)

## 5.1 `vets`

```sql
CREATE TABLE vets (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id     INTEGER NOT NULL REFERENCES clinics(id),
    user_id       UUID UNIQUE, -- linked app user/auth identity
    full_name     TEXT NOT NULL,
    title         TEXT,
    specialty     TEXT,
    bio           TEXT,
    photo_path    TEXT, -- storage path, not full signed URL
    phone         TEXT,
    email         TEXT,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    is_public     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_vets_clinic_active ON vets(clinic_id, is_active);
```

## 5.2 `vet_availability_slots`

Use timestamp ranges to block overlaps correctly.

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE vet_availability_slots (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id     INTEGER NOT NULL REFERENCES clinics(id),
    vet_id        UUID NOT NULL REFERENCES vets(id),
    start_at      TIMESTAMPTZ NOT NULL,
    end_at        TIMESTAMPTZ NOT NULL,
    status        TEXT NOT NULL DEFAULT 'available'
                  CHECK (status IN ('available','booked','blocked','cancelled')),
    created_by    UUID,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_at > start_at)
);

-- No overlap for active slot states for same vet
ALTER TABLE vet_availability_slots
ADD CONSTRAINT ex_slots_no_overlap
EXCLUDE USING gist (
    vet_id WITH =,
    tstzrange(start_at, end_at, '[)') WITH &&
)
WHERE (status IN ('available','booked','blocked'));

CREATE INDEX idx_slots_vet_time ON vet_availability_slots(vet_id, start_at);
CREATE INDEX idx_slots_clinic_status_time ON vet_availability_slots(clinic_id, status, start_at);
```

## 5.3 `appointments` (important changes)

```sql
ALTER TABLE appointments
    ADD COLUMN vet_id UUID REFERENCES vets(id),
    ADD COLUMN slot_id UUID UNIQUE REFERENCES vet_availability_slots(id),
    ADD COLUMN status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled','cancelled_by_vet','cancelled_by_patient','completed','no_show')),
    ADD COLUMN cancelled_at TIMESTAMPTZ,
    ADD COLUMN cancelled_by UUID,
    ADD COLUMN cancellation_reason TEXT;

CREATE INDEX idx_appointments_vet_start ON appointments(vet_id, appointment_time);
CREATE INDEX idx_appointments_user_start ON appointments(user_id, appointment_time);
```

Note: do not hard-delete cancelled appointments. Keep audit trail.

## 5.4 `profiles` (if/when Supabase Auth is adopted)

```sql
CREATE TABLE profiles (
    id            UUID PRIMARY KEY,
    clinic_id     INTEGER REFERENCES clinics(id),
    full_name     TEXT,
    phone         TEXT,
    role          TEXT NOT NULL DEFAULT 'patient'
                  CHECK (role IN ('admin','vet','patient')),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

## 5.5 `rebooking_tokens` (new)

```sql
CREATE TABLE rebooking_tokens (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    jti                    TEXT UNIQUE NOT NULL,
    clinic_id              INTEGER NOT NULL REFERENCES clinics(id),
    appointment_id         INTEGER NOT NULL REFERENCES appointments(id),
    patient_user_id        UUID NOT NULL,
    preferred_vet_id       UUID REFERENCES vets(id),
    expires_at             TIMESTAMPTZ NOT NULL,
    used_at                TIMESTAMPTZ,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_rebooking_tokens_jti ON rebooking_tokens(jti);
```

---

## 6. Access Control and RLS Strategy

Do not use broad policies like “Anyone can read available slots”.

### Recommended policy boundaries

- Public/anonymous:
  - Can read only `vets` where `is_active = true AND is_public = true`.
  - Cannot read patient appointments.

- Authenticated patient:
  - Can read own appointments only.
  - Can read available slots only for target clinic and bounded horizon (e.g., next 30 days).

- Vet:
  - Can manage only own slots.
  - Can read only own appointments.

- Admin:
  - Clinic-scoped full access.

### Practical implementation

- Keep **writes through FastAPI** using backend credentials.
- Use RLS mainly as defense-in-depth for frontend read queries.
- Add explicit clinic checks in backend service layer regardless of RLS.

---

## 7. API Design (Unified)

## 7.1 Vet slot management

- `POST /api/v1/{clinic_slug}/vets/me/slots`
- `GET /api/v1/{clinic_slug}/vets/me/slots`
- `PUT /api/v1/{clinic_slug}/vets/me/slots/{slot_id}`
- `DELETE /api/v1/{clinic_slug}/vets/me/slots/{slot_id}`
- `POST /api/v1/{clinic_slug}/vets/me/slots/recurring`

Rules:
- min duration >= clinic `appointment_duration_minutes`
- no past slots
- no overlap (DB exclusion + pre-check)

## 7.2 Booking (both website and agent use same endpoint)

- `POST /api/v1/{clinic_slug}/appointments`

Input:
- `vet_id`
- `slot_id`
- patient/pet/service metadata

Transactional flow:
1. `SELECT slot ... FOR UPDATE`
2. verify `status='available'` and clinic/vet consistency
3. insert appointment with `slot_id`
4. update slot `status='booked'`
5. commit
6. async send SMS + create Google event

## 7.3 Cancellation

- `POST /api/v1/{clinic_slug}/appointments/{appointment_id}/cancel-by-vet`

Flow:
1. validate vet ownership/admin permission
2. appointment `status -> cancelled_by_vet`
3. slot `status -> available`
4. create one-time rebooking token (72h)
5. send SMS with rebooking link
6. cancel Google Calendar event

## 7.4 Rebooking

- `POST /api/v1/{clinic_slug}/appointments/rebook`

Rules:
- JWT token must include `jti`, `sub`, `clinic_id`, `appointment_id`, `exp`
- token must exist in `rebooking_tokens` and `used_at IS NULL`
- mark token used atomically
- create new appointment with normal booking transaction

---

## 8. Voice Agent Changes

Add/modify tools:
- `list_vets(clinic_slug, specialty?)`
- `list_vet_slots(clinic_slug, vet_id, date?)`
- `create_appointment(clinic_slug, vet_id, slot_id, ...)`

Agent rules:
- confirm vet choice explicitly
- confirm slot before booking
- on fuzzy match ambiguity, ask user to choose from top 2-3 vets

---

## 9. Website Plan (Minimal but Production-Safe)

Stack:
- Next.js App Router
- Tailwind
- Supabase Storage for vet photos
- Backend API for all writes

Pages:
- `/` landing
- `/vets`
- `/vets/[id]`
- `/book/[vet_id]`
- `/appointments`
- `/login`
- `/rebook?token=...`

Realtime:
- Optional in MVP.
- If enabled, realtime only updates UI; backend transaction remains the true double-booking guard.

---

## 10. Google Calendar Strategy

### MVP (recommended)
- One shared clinic calendar.
- Create events only for **confirmed appointments**.
- Do **not** create events for free/available slots.

### Future
- Per-vet calendars if volume grows significantly.

---

## 11. Migration Plan (Revised)

## Phase 1 (Week 1-2): Supabase Postgres + Storage only
1. Create Supabase project in EU region.
2. Migrate schema/data.
3. Point FastAPI `DATABASE_URL` to Supabase.
4. Keep existing auth untouched.
5. Add `vets`, `vet_availability_slots`, `slot_id`, `rebooking_tokens`.

## Phase 2 (Week 3-4): Slot-based booking backend
1. Implement unified booking transaction.
2. Update agent tools to vet/slot-based flow.
3. Implement vet cancellation + one-time rebooking token.
4. Keep calendar sync for confirmed appointments only.

## Phase 3 (Week 4-6): Patient website MVP
1. Build vet listing/detail pages.
2. Build booking and appointments pages via FastAPI APIs.
3. Add photo uploads via Supabase Storage.
4. Add optional realtime updates.

## Phase 4 (Week 6-7): Optional auth migration
1. Introduce Supabase Auth for patients first.
2. Keep admin/vet auth stable until verified.
3. Migrate remaining roles only after UAT pass.

## Phase 5 (Week 7-8): Hardening + launch
1. Load tests and race-condition tests.
2. Security checks (RLS, token replay, rate limits, audit logs).
3. UAT with university stakeholders.
4. Production rollout with rollback plan.

---

## 12. Security, Compliance, and Ops

- KVKK/legal review before go-live.
- Data minimization: do not store unnecessary medical notes in public-access paths.
- Encrypt transport and protect secrets.
- PII-safe logs and redaction.
- Backups + restore drill before production.
- Rate limiting on booking, cancel, rebook endpoints.
- Alerting for SMS failures and booking transaction failures.

---

## 13. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Double booking under concurrency | High | `FOR UPDATE` lock + unique `slot_id` + exclusion constraint |
| Channel rule drift (web vs agent) | High | Single write path via FastAPI |
| Overexposed data through RLS | High | Clinic-scoped policies + least-privilege reads |
| Token replay on rebooking links | High | `jti` table, one-time use, short expiry |
| Auth migration breakage | Medium/High | Migrate auth last, phased rollout |
| SMS delivery issues | Medium | Retry queue + delivery monitoring |
| Calendar mismatch | Medium | Appointment status as truth; idempotent sync jobs |

---

## 14. Open Questions for University

1. Final auth policy: patient login required before seeing slots or only before booking?
2. SSO requirement (university identity provider) for vets/admins?
3. Target number of vets and expected daily bookings?
4. Service-specific duration rules?
5. Turkish-only or bilingual UI?
6. Required retention period for appointment/cancellation logs?
7. SLA and support window expectations?
8. Domain and hosting ownership (`*.istanbul.edu.tr`) and SSL process?
9. Budget tier for Supabase and monitoring tooling?
10. Any additional procurement/compliance constraints beyond KVKK?

---

## 15. Final Recommendation

Proceed with Supabase, but treat it as infrastructure (Postgres + Storage) first. Keep FastAPI as the central API and business-rules engine. This gives safer rollout, less rewrite risk, and consistent behavior across website and voice agent.
