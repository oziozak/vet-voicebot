# Execution Plan v2: Istanbul University Veterinary Appointment System

Addresses all feedback from v1 review (8.5/10 verdict).

---

## Feedback Fixes (Locked Before Kickoff)

### Fix 1: Schema source of truth — Alembic only
All DDL goes through Alembic migrations. No manual SQL in Supabase dashboard.
Supabase is treated as a hosted Postgres — we connect with `DATABASE_URL` and manage schema through Alembic exactly as today.

### Fix 2: Models stay in `database.py`
New models (`Vet`, `VetAvailabilitySlot`, `RebookingToken`) are added to `database.py` alongside existing models. No `models/` refactor.

### Fix 3: Auth decision — locked
**Decision: Keep FastAPI-Users + JWT for the entire MVP.** No Supabase Auth migration during this project.
- Patient website uses FastAPI JWT endpoints for login/register.
- Engineer C builds auth against FastAPI from day one.
- Supabase Auth is a future-phase item only after university pilot is stable.
- This removes Phase 4 entirely and eliminates auth migration risk.

### Fix 4: Contract freeze by end of Week 2
All Pydantic request/response schemas frozen by end of Week 2. Engineer B owns the schema file. Engineer C and agent tools build against these contracts. Changes after freeze require all-team approval.

### Fix 5: Token + booking atomicity
Rebooking token `used_at` is set inside the same DB transaction as the new appointment insert. If booking fails, token stays unused.

```python
async with db.begin():
    claims = verify_rebooking_token(signed_token)
    token = await db.execute(
        select(RebookingToken).where(RebookingToken.jti == claims["jti"]).with_for_update()
    )
    token = token.scalar_one()
    # ... verify token ...
    appointment = Appointment(...)
    db.add(appointment)
    slot.status = "booked"
    token.used_at = datetime.utcnow()
    # all-or-nothing commit
```

### Fix 6: Feature flag + clinic slug gate
All university logic gated behind:
- `UNIVERSITY_FLOW_ENABLED` env var (default `False`)
- Clinic-level check: `clinic.business_type == "university_vet"`

Existing vet and beauty flows are untouched. New booking/slot/vet endpoints only activate for university-type clinics.

```python
# In routers — reject early if not university clinic
if clinic.business_type != "university_vet":
    raise HTTPException(404, "Not available for this clinic type")
```

### Fix 7: Workload rebalance
Calendar adapter updates and SMS retry/notification worker moved from Ozan to Engineer B.

### Fix 8: Appointment uniqueness corrected for multi-vet clinics
Current `appointments` uniqueness by `(clinic_id, start_time)` is not valid for university flow.  
Migration must replace it with:
- Partial unique index for legacy flows where `vet_id IS NULL`: `(clinic_id, start_time)`
- Partial unique index for university flow where `vet_id IS NOT NULL`: `(clinic_id, vet_id, start_time)`

### Fix 9: Rebooking links use signed token, not raw `jti`
SMS links carry a signed short-lived token (JWT-like payload with `jti`, `sub`, `clinic_id`, `appointment_id`, `exp`).  
Backend verifies signature first, then locks token row by `jti`.

### Fix 10: Timezone policy locked
All university slot times are handled as timezone-aware UTC in service layer.  
For backward compatibility with existing appointment columns, values are normalized to UTC before write/read.

---

## Team Roles (Revised)

| Engineer | Scope |
|---|---|
| **Ozan** | Supabase setup, DB schema (Alembic), SQLAlchemy models in `database.py`, core booking/cancellation/rebooking transaction services, feature flag, coordination, staging/prod deploy |
| **Engineer B** | All API routers, Pydantic schemas (contract owner), voice agent tools + prompt, Google Calendar adapter updates, SMS retry worker, rate limiting |
| **Engineer C** | Next.js patient website, all pages, FastAPI JWT auth integration from frontend, vet photo upload, mobile responsiveness, Turkish strings |

---

## Week 1-2: Foundation

### Ozan

1. **Supabase project** — create in EU region (Frankfurt), get connection string
2. **Point `DATABASE_URL`** to Supabase Postgres, verify existing tests pass, verify existing vet/beauty flows work unchanged
3. **Add `business_type = "university_vet"`** as a valid value — update Clinic model if needed (currently just a string column, no constraint)
4. **Add feature flag + new env vars** — in `settings.py`, add:
   ```python
   UNIVERSITY_FLOW_ENABLED: bool = _get_env_bool("UNIVERSITY_FLOW_ENABLED", default=False)
   REBOOKING_SECRET: str = os.getenv("REBOOKING_SECRET", "")   # required in prod
   UNIVERSITY_WEB_URL: str = os.getenv("UNIVERSITY_WEB_URL", "http://localhost:3000")
   SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")           # for Storage uploads
   SUPABASE_SERVICE_KEY: str = os.getenv("SUPABASE_SERVICE_KEY", "")
   ```
   Add all five to `.env.example`. `REBOOKING_SECRET` must be validated as non-empty in production (`validate_production_config`).

4a. **`services/token_utils.py`** — implement using `python-jose` (already in deps via FastAPI-Users):
   ```python
   from jose import jwt, JWTError
   from settings import settings
   import uuid, datetime

   ALGORITHM = "HS256"

   def sign_rebooking_token(
       *, jti: str, patient_user_id: str, clinic_id: int, appointment_id: int, expires_hours: int = 72
   ) -> str:
       payload = {
           "jti": jti,
           "sub": patient_user_id,
           "clinic_id": clinic_id,
           "appointment_id": appointment_id,
           "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=expires_hours),
       }
       return jwt.encode(payload, settings.REBOOKING_SECRET, algorithm=ALGORITHM)

   def verify_rebooking_token(token: str) -> dict:
       """Returns claims dict. Raises InvalidTokenError on any failure."""
       try:
           return jwt.decode(token, settings.REBOOKING_SECRET, algorithms=[ALGORITHM])
       except JWTError as e:
           raise InvalidTokenError(str(e))
   ```
   Both `cancel_by_vet()` (Ozan) and the rebook validate endpoint (Engineer B) import from here.

5. **Alembic migration** — single migration file adding all new tables and columns:

   New models in `database.py`:

   ```python
   class Vet(Base):
       __tablename__ = "vets"
       id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
       clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
       user_id = Column(UUID(as_uuid=True), unique=True, nullable=True)
       full_name = Column(String, nullable=False)
       title = Column(String, nullable=True)
       specialty = Column(String, nullable=True)
       bio = Column(String, nullable=True)
       photo_path = Column(String, nullable=True)
       phone = Column(String, nullable=True)
       email = Column(String, nullable=True)
       is_active = Column(Boolean, nullable=False, default=True)
       is_public = Column(Boolean, nullable=False, default=True)
       created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
       updated_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"), onupdate=datetime.datetime.utcnow)
       clinic = relationship("Clinic")
       slots = relationship("VetAvailabilitySlot", back_populates="vet")
   ```

   ```python
   class VetAvailabilitySlot(Base):
       __tablename__ = "vet_availability_slots"
       id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
       clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
       vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=False)
       start_at = Column(DateTime(timezone=True), nullable=False)
       end_at = Column(DateTime(timezone=True), nullable=False)
       status = Column(String, nullable=False, default="available")  # available|booked|blocked|cancelled
       created_by = Column(UUID(as_uuid=True), nullable=True)
       created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
       updated_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"), onupdate=datetime.datetime.utcnow)
       vet = relationship("Vet", back_populates="slots")
       clinic = relationship("Clinic")
       __table_args__ = (
           sa.CheckConstraint("end_at > start_at", name="ck_slot_end_after_start"),
           # Do not add (vet_id, start_at) unique; it blocks recreate-after-cancel.
           # Overlap protection is handled by exclusion constraint in migration.
       )
   ```

   ```python
   class RebookingToken(Base):
       __tablename__ = "rebooking_tokens"
       id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
       jti = Column(String, unique=True, nullable=False, index=True)
       clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
       appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=False)
       patient_user_id = Column(UUID(as_uuid=True), nullable=False)
       # Note: patient_user_id intentionally has no ForeignKey("users.id") — tokens
       # must survive if a user row is deleted; integrity enforced at application level.
       preferred_vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=True)
       expires_at = Column(DateTime(timezone=True), nullable=False)
       used_at = Column(DateTime(timezone=True), nullable=True)
       created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
   ```

   Appointment alterations (added to existing `Appointment` class):
   ```python
   # New nullable columns — nullable so existing vet/beauty appointments are unaffected
   vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=True)
   slot_id = Column(UUID(as_uuid=True), ForeignKey("vet_availability_slots.id"), nullable=True)
   # Note: DO NOT add unique=True here. Uniqueness is a partial index in migration
   # (WHERE status NOT IN ('cancelled_by_vet','cancelled_by_patient')) so a freed slot
   # can be rebooked without violating the constraint on the old cancelled appointment row.
   status = Column(String, nullable=True, default=None)  # nullable for backward compat — only university appointments use this
   cancelled_at = Column(DateTime(timezone=True), nullable=True)
   cancelled_by = Column(UUID(as_uuid=True), nullable=True)
   cancellation_reason = Column(String, nullable=True)

   # Update __table_args__ in Appointment model to match migration strategy:
   # remove hard UniqueConstraint('clinic_id', 'start_time', ...)
   # keep uniqueness in DB via partial indexes created by migration
   ```

   Alembic migration includes raw SQL for exclusion constraint + appointment uniqueness fix:
   ```python
   from alembic import op
   import sqlalchemy as sa

   def upgrade():
       bind = op.get_bind()
       inspector = sa.inspect(bind)
       is_pg = bind.dialect.name == "postgresql"
       existing_uc = {c["name"] for c in inspector.get_unique_constraints("appointments")}

       # PostgreSQL-only: exclusion constraint requires btree_gist extension
       if is_pg:
           op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
           op.execute("""
               ALTER TABLE vet_availability_slots
               ADD CONSTRAINT ex_slots_no_overlap
               EXCLUDE USING gist (
                   vet_id WITH =,
                   tstzrange(start_at, end_at, '[)') WITH &&
               )
               WHERE (status IN ('available','booked','blocked'))
           """)

       # Replace legacy unique constraint for multi-vet support (PostgreSQL only).
       # For non-PG (SQLite test DB), keep legacy uniqueness as fallback.
       if is_pg and "unique_clinic_start_time" in existing_uc:
           with op.batch_alter_table("appointments", schema=None) as batch_op:
               batch_op.drop_constraint("unique_clinic_start_time", type_="unique")

       if is_pg:
           op.execute("""
               CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_legacy_clinic_start
               ON appointments (clinic_id, start_time)
               WHERE vet_id IS NULL
           """)
           op.execute("""
               CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_university_clinic_vet_start
               ON appointments (clinic_id, vet_id, start_time)
               WHERE vet_id IS NOT NULL
           """)
           # Partial unique index for slot_id: allows same slot to be rebooked after cancellation
           op.execute("""
               CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_active_slot
               ON appointments (slot_id)
               WHERE slot_id IS NOT NULL
                 AND COALESCE(status, 'scheduled') NOT IN ('cancelled_by_vet', 'cancelled_by_patient')
           """)
       else:
           # SQLite fallback: keep basic anti-double-booking guard if legacy constraint
           # is missing in this environment.
           if "unique_clinic_start_time" not in existing_uc:
               op.create_index(
                   "uq_appt_sqlite_clinic_start",
                   "appointments",
                   ["clinic_id", "start_time"],
                   unique=True,
               )

       # Queue table for SMS retries
       op.create_table(
           "pending_notifications",
           sa.Column("id", sa.Integer(), primary_key=True),
           sa.Column("channel", sa.String(), nullable=False),  # sms/email
           sa.Column("event_type", sa.String(), nullable=False),
           sa.Column("payload_json", sa.Text(), nullable=False),
           sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
           sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=False),
           sa.Column("status", sa.String(), nullable=False, server_default="pending"),
           sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
           sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
       )
   ```

   Also add `PendingNotification` model to `database.py` so Engineer B's worker can use the ORM (not raw SQL):

   ```python
   class PendingNotification(Base):
       __tablename__ = "pending_notifications"
       id = Column(Integer, primary_key=True)
       channel = Column(String, nullable=False)          # "sms" | "email"
       event_type = Column(String, nullable=False)        # e.g. "booking_confirmation"
       payload_json = Column(String, nullable=False)      # JSON string
       attempts = Column(Integer, nullable=False, server_default="0")
       next_retry_at = Column(DateTime(timezone=True), nullable=False)
       status = Column(String, nullable=False, server_default="pending")  # pending|sent|failed
       created_at = Column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))
       updated_at = Column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))
   ```

6. **Supabase Storage bucket** — create `vet-photos` bucket (public), test upload/read
7. **Seed script** — `seed_university_data.py`: create a university clinic with `business_type="university_vet"`, insert 3-5 test vets with availability slots
8. **Verify backward compat** — run `pytest -q`, confirm all existing tests still pass with new columns being nullable

### Engineer B

1. **Read codebase** — full read of `database.py`, `services/appointment_service.py`, `tools/appointments.py`, `services/google_calendar_client.py`, `services/verimor_sms.py`
2. **Read the plan** — this document, understand every endpoint and transaction flow
3. **Write Pydantic schemas** — `schemas_university.py` (or add to `schemas.py`):

   ```python
   # --- Vets ---
   class VetResponse(BaseModel):
       id: UUID
       full_name: str
       title: str | None
       specialty: str | None
       bio: str | None
       photo_url: str | None  # resolved from photo_path at response time
       is_active: bool

   class VetListResponse(BaseModel):
       vets: list[VetResponse]

   # --- Slots ---
   class SlotCreateRequest(BaseModel):
       start_at: datetime  # ISO 8601 with timezone
       end_at: datetime

   class SlotBulkCreateRequest(BaseModel):
       slots: list[SlotCreateRequest]  # max 50

   class SlotResponse(BaseModel):
       id: UUID
       vet_id: UUID
       start_at: datetime
       end_at: datetime
       status: str

   class SlotListResponse(BaseModel):
       slots: list[SlotResponse]

   # --- Booking ---
   class UniversityBookingRequest(BaseModel):
       vet_id: UUID
       slot_id: UUID
       pet_name: str | None = None
       pet_species: str | None = None
       service_name: str | None = None
       owner_name: str
       owner_phone: str
       owner_email: str | None = None

   class BookingResponse(BaseModel):
       appointment_id: int
       vet_name: str
       start_time: datetime
       end_time: datetime
       status: str
       google_calendar_link: str | None = None

   # --- Cancellation ---
   class VetCancelRequest(BaseModel):
       reason: str | None = None

   class VetCancelResponse(BaseModel):
       appointment_id: int
       rebooking_url: str
       sms_sent: bool

   # --- Rebooking ---
   class RebookRequest(BaseModel):
       token: str  # signed rebooking token from SMS URL
       vet_id: UUID
       slot_id: UUID
       # patient info not needed — pulled from original appointment via token

   class RebookResponse(BaseModel):
       new_appointment_id: int
       vet_name: str
       start_time: datetime
       end_time: datetime
   ```

4. **Share schemas with Engineer C** — Engineer C copies TypeScript types from these Pydantic models
5. **Stub routers** — create empty files with route signatures:
   - `api/routers/university_vets.py`
   - `api/routers/university_slots.py`
   - `api/routers/university_appointments.py`

### Engineer C

1. **Read the plan** — this document, understand all pages and auth flow
2. **Scaffold Next.js** — `npx create-next-app@latest university-web --app --tailwind --typescript`
3. **Project structure:**
   ```
   university-web/
   ├── app/
   │   ├── page.tsx              # landing
   │   ├── vets/page.tsx         # vet listing
   │   ├── vets/[id]/page.tsx    # vet detail + slots
   │   ├── book/[vetId]/page.tsx # booking flow
   │   ├── appointments/page.tsx # patient's appointments
   │   ├── login/page.tsx        # FastAPI JWT login
   │   ├── register/page.tsx     # FastAPI JWT register
   │   └── rebook/page.tsx       # rebooking from SMS link
   ├── components/
   │   ├── VetCard.tsx
   │   ├── SlotPicker.tsx
   │   ├── BookingConfirmation.tsx
   │   └── Navbar.tsx
   └── lib/
       ├── api.ts                # fetch wrapper with JWT header
       ├── auth.ts               # login/register/token storage
       └── types.ts              # matches Engineer B's Pydantic schemas
   ```
4. **Build all pages with mock data** — static UI, mobile-responsive, Turkish text
5. **Auth integration** — build login/register pages using FastAPI JWT endpoints (`/auth/jwt/login`, `/auth/register`). Store JWT in localStorage for MVP and send `Authorization: Bearer <token>` on API calls.
6. **TypeScript types** — translate Engineer B's Pydantic schemas to `types.ts`

### Week 2 Checkpoint (Gate)

Before moving to Week 3, all three engineers verify:
- [x] Supabase DB is reachable, `alembic upgrade head` runs clean
- [x] Existing `pytest -q` passes (backward compat)
- [x] Pydantic schemas are final and shared — **contract freeze**
- [x] Next.js renders all pages with mock data
- [x] Feature flag `UNIVERSITY_FLOW_ENABLED=false` by default, existing flows unaffected
- [x] University test clinic seeded with vets (linked to user accounts) and slots
- [x] Legacy `appointments` uniqueness replaced with partial indexes for university compatibility
- [x] `uq_appt_active_slot` partial index created (not `unique=True` on column)
- [x] `pending_notifications` table exists and `PendingNotification` ORM model is in `database.py`
- [x] `services/token_utils.py` exists — `sign_rebooking_token` / `verify_rebooking_token` tested
- [x] All five new env vars (`UNIVERSITY_FLOW_ENABLED`, `REBOOKING_SECRET`, `UNIVERSITY_WEB_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`) added to `settings.py` and `.env.example`

---

## Week 3-4: Backend APIs + Frontend Connection

### Ozan

1. **Core booking transaction** — `services/university_booking_service.py`:

   ```python
   async def book_appointment(
       db: AsyncSession,
       clinic_id: int,
       vet_id: UUID,
       slot_id: UUID,
       user_id: UUID,
       pet_id: int | None,
       service_name: str | None,
   ) -> Appointment:
       async with db.begin():
           slot = await db.execute(
               select(VetAvailabilitySlot)
               .where(VetAvailabilitySlot.id == slot_id)
               .with_for_update()
           )
           slot = slot.scalar_one_or_none()
           if not slot or slot.status != "available":
               raise SlotUnavailableError(slot_id)
           if slot.vet_id != vet_id or slot.clinic_id != clinic_id:
               raise SlotMismatchError()

           appointment = Appointment(
               clinic_id=clinic_id,
               user_id=user_id,
               vet_id=vet_id,
               slot_id=slot_id,
               pet_id=pet_id,
               service_name=service_name,
               start_time=to_utc_naive(slot.start_at),
               end_time=to_utc_naive(slot.end_at),
               status="scheduled",
           )
           db.add(appointment)
           slot.status = "booked"
       return appointment
   ```

   Also add shared helpers in this module:
   - `to_utc_naive(dt_value)` for writing to existing appointment columns
   - `to_clinic_timezone(dt_value, clinic_tz)` for response formatting

2. **Cancellation service** — `services/university_cancellation_service.py`:

   ```python
   async def cancel_by_vet(
       db: AsyncSession,
       appointment_id: int,
       vet_user_id: UUID,
       reason: str | None,
   ) -> tuple[RebookingToken, str, str]:  # token, signed_token, rebooking_url
       async with db.begin():
           appt = await db.get(Appointment, appointment_id, with_for_update=True)
           if not appt:
               raise AppointmentNotFoundError(appointment_id)

           # Verify vet ownership — vet.user_id must not be None (guard against unlinked vets)
           vet_result = await db.execute(select(Vet).where(Vet.user_id == vet_user_id))
           vet = vet_result.scalar_one_or_none()
           if not vet:
               raise PermissionError("No vet record linked to this user account")
           if appt.vet_id != vet.id:
               raise PermissionError("Vet does not own this appointment")

           appt.status = "cancelled_by_vet"
           appt.cancelled_at = datetime.utcnow()
           appt.cancelled_by = vet_user_id
           appt.cancellation_reason = reason

           slot = await db.get(VetAvailabilitySlot, appt.slot_id, with_for_update=True)
           if not slot:
               raise SlotUnavailableError(appt.slot_id)
           slot.status = "available"

           jti = str(uuid.uuid4())
           token = RebookingToken(
               jti=jti,
               clinic_id=appt.clinic_id,
               appointment_id=appt.id,
               patient_user_id=appt.user_id,
               preferred_vet_id=appt.vet_id,
               expires_at=datetime.utcnow() + timedelta(hours=72),
           )
           db.add(token)
           signed_token = sign_rebooking_token(
               jti=jti,
               patient_user_id=str(appt.user_id),
               clinic_id=appt.clinic_id,
               appointment_id=appt.id,
               expires_hours=72,
           )
           # Construct the rebooking URL here so the caller (router) can put it in the SMS body
           rebooking_url = f"{settings.UNIVERSITY_WEB_URL}/rebook?token={signed_token}"
       return token, signed_token, rebooking_url
   ```

   The router's async SMS step sends: `"Randevunuz iptal edildi. Yeniden rezervasyon için: {rebooking_url}"`

3. **Patient cancellation service** — `services/university_cancellation_service.py` (same file, add below `cancel_by_vet`):

   ```python
   async def cancel_by_patient(
       db: AsyncSession,
       appointment_id: int,
       patient_user_id: UUID,
   ) -> None:
       async with db.begin():
           appt = await db.get(Appointment, appointment_id, with_for_update=True)
           if not appt:
               raise AppointmentNotFoundError(appointment_id)
           if appt.user_id != patient_user_id:
               raise PermissionError("Not your appointment")
           if appt.status not in ("scheduled", None):
               raise AppointmentAlreadyCancelledError(appointment_id)

           appt.status = "cancelled_by_patient"
           appt.cancelled_at = datetime.utcnow()
           appt.cancelled_by = patient_user_id

           slot = await db.get(VetAvailabilitySlot, appt.slot_id, with_for_update=True)
           if slot:
               slot.status = "available"
       # Caller (router) fires async task: notify vet via SMS
   ```

4. **Rebooking service** — `services/university_rebooking_service.py`:

   ```python
   async def rebook_with_token(
       db: AsyncSession,
       signed_token: str,
       new_vet_id: UUID,
       new_slot_id: UUID,
   ) -> Appointment:
       claims = verify_rebooking_token(signed_token)
       jti = claims["jti"]
       async with db.begin():
           token = await db.execute(
               select(RebookingToken)
               .where(RebookingToken.jti == jti)
               .with_for_update()
           )
           token = token.scalar_one_or_none()
           if not token or token.used_at or token.expires_at < datetime.utcnow():
               raise InvalidTokenError()

           # Book the new appointment (same transaction)
           slot = await db.execute(
               select(VetAvailabilitySlot)
               .where(VetAvailabilitySlot.id == new_slot_id)
               .with_for_update()
           )
           slot = slot.scalar_one_or_none()
           if not slot or slot.status != "available":
               raise SlotUnavailableError(new_slot_id)

           appointment = Appointment(
               clinic_id=token.clinic_id,
               user_id=token.patient_user_id,
               vet_id=new_vet_id,
               slot_id=new_slot_id,
               start_time=to_utc_naive(slot.start_at),
               end_time=to_utc_naive(slot.end_at),
               status="scheduled",
           )
           db.add(appointment)
           slot.status = "booked"
           token.used_at = datetime.utcnow()  # atomic with booking
       return appointment
   ```

5. **Review Engineer B's PRs**
6. **Supabase Storage helper** — small function to get public URL from `photo_path`

### Engineer B

1. **Public vet endpoints** — `api/routers/university_vets.py`:
   - `GET /api/v1/{clinic_slug}/university/vets` — list active public vets (no auth)
   - `GET /api/v1/{clinic_slug}/university/vets/{vet_id}` — vet detail with photo URL (no auth)
   - `GET /api/v1/{clinic_slug}/university/vets/{vet_id}/slots?date_from=&date_to=` — available slots for a vet
   - **`POST /api/v1/{clinic_slug}/university/admin/vets`** — create a vet record (auth: admin/superadmin role only). Body: `{full_name, title, specialty, bio, phone, email, user_id?}`. Without this endpoint the university IT team cannot onboard vets without direct DB access.
   - **`PATCH /api/v1/{clinic_slug}/university/admin/vets/{vet_id}`** — update vet info / link `user_id` to an existing FastAPI-Users account
   - All endpoints check `clinic.business_type == "university_vet"`, return 404 otherwise

2. **Slot management** — `api/routers/university_slots.py`:
   - `POST /api/v1/{clinic_slug}/university/vets/me/slots` — create single slot (auth: vet role)
   - `POST /api/v1/{clinic_slug}/university/vets/me/slots/bulk` — create multiple slots (max 50, auth: vet role)
   - `GET /api/v1/{clinic_slug}/university/vets/me/slots?date_from=&date_to=` — list own slots
   - `DELETE /api/v1/{clinic_slug}/university/vets/me/slots/{slot_id}` — delete only if `status="available"`
   - Validation: no past dates, min duration >= clinic's `appointment_duration_minutes`, overlap pre-check (catch DB constraint gracefully)

3. **Appointment endpoints** — `api/routers/university_appointments.py`:
   - `POST /api/v1/{clinic_slug}/university/appointments` — **User resolution**: router calls `find_or_create_guest_user_by_phone(db, owner_phone, clinic_id, name=owner_name)` (already exists in `database.py`) to get `user_id`, then calls Ozan's `book_appointment(db, clinic_id, vet_id, slot_id, user_id, ...)`. Then async: SMS confirmation + Google Calendar event.
   - `POST /api/v1/{clinic_slug}/university/appointments/{id}/cancel-by-vet` — calls Ozan's `cancel_by_vet()` which returns `(token, signed_token, rebooking_url)`, then async: SMS patient with `rebooking_url` + delete Google Calendar event
   - `POST /api/v1/{clinic_slug}/university/appointments/{id}/cancel-by-patient` — calls Ozan's `cancel_by_patient()`, then async: notify vet via SMS
   - `GET /api/v1/{clinic_slug}/university/appointments/rebook/validate?token=...` — calls `verify_rebooking_token()` from `services/token_utils.py`, return preferred vet and original appointment info
   - `POST /api/v1/{clinic_slug}/university/appointments/rebook` — calls Ozan's `rebook_with_token()`, then async: SMS confirmation + Google Calendar event
   - `GET /api/v1/{clinic_slug}/university/appointments/me` — patient's own appointments (auth required)

4. **Google Calendar adapter update** — modify `services/google_calendar_client.py`:
   - Add vet name to event summary: `"Randevu: {patient_name} - {vet_name}"`
   - New function `cancel_calendar_event_only(clinic, event_id)` — deletes event without triggering SMS (SMS is now handled by cancellation service)

5. **SMS retry worker** — `services/notification_worker.py`:
   - Use the migrated `pending_notifications` table (`channel`, `event_type`, `payload_json`, `attempts`, `next_retry_at`, `status`)
   - Background task that runs every 60 seconds, picks up failed/pending SMS, retries (max 3 attempts)
   - Verimor error → write to queue → worker retries

6. **Voice agent tools** — `tools/university_vets.py` + `tools/university_appointments.py`:
   - `list_vets(specialty: str | None = None)` — returns `[{name, title, specialty}]`
   - `list_vet_slots(vet_name: str, date: str | None = None)` — fuzzy match vet name → return `[{slot_id, date, time_range}]`
   - Add `create_university_appointment(...)` in `tools/university_appointments.py` — requires `vet_name`/`slot_id`, resolves to `vet_id`, calls `book_appointment()` service

7. **University agent prompt** — `prompts/agent_prompt_university.py`:
   - Turkish prompt with vet selection flow
   - Rules: always confirm vet choice, always confirm slot, handle ambiguity

8. **Register routers** in `main.py` — gated by `UNIVERSITY_FLOW_ENABLED`

### Engineer C

1. **Set up API client** — `lib/api.ts`:
   ```typescript
   // Base wrapper with JWT auth header
   async function apiFetch<T>(path: string, options?: RequestInit): Promise<T>

   // Endpoints (matching Engineer B's frozen schemas)
   export const getVets = (clinicSlug: string) => apiFetch<VetListResponse>(...)
   export const getVetDetail = (clinicSlug: string, vetId: string) => apiFetch<VetResponse>(...)
   export const getAvailableSlots = (clinicSlug: string, vetId: string, dateFrom: string, dateTo: string) => apiFetch<SlotListResponse>(...)
   export const createAppointment = (clinicSlug: string, data: BookingRequest) => apiFetch<BookingResponse>(...)
   export const getMyAppointments = (clinicSlug: string) => apiFetch<BookingResponse[]>(...)
   export const cancelAppointment = (clinicSlug: string, appointmentId: number) => apiFetch<void>(...)
   export const rebook = (clinicSlug: string, data: RebookRequest) => apiFetch<RebookResponse>(...)
   ```

2. **Auth pages** — login + register against FastAPI JWT:
   - `POST /auth/jwt/login` with form data (`username`, `password`)
   - `POST /auth/register` with JSON body
   - Store token, add to all subsequent requests

3. **Connect pages to real APIs** — replace mock data as Engineer B's endpoints come online:
   - `/vets` → `getVets()`
   - `/vets/[id]` → `getVetDetail()` + `getAvailableSlots()`
   - `/book/[vetId]` → slot picker + `createAppointment()`
   - `/appointments` → `getMyAppointments()` + cancel button
   - `/rebook?token=...` → validate token, show slots, call `rebook()`

4. **Vet photo upload** — upload directly to Supabase Storage from browser (Supabase JS client for storage only), save path via FastAPI endpoint

5. **Vet dashboard pages** (same Next.js app, role-gated routes):
   - `/vet-dashboard` — vet's own schedule view
   - `/vet-dashboard/slots` — manage availability (create/delete slots)
   - `/vet-dashboard/appointments` — view own appointments, cancel button

### Week 4 Checkpoint (Gate)

- [x] Full booking flow works: pick vet → pick slot → book → appointment visible
- [x] Vet cancellation → SMS sent with rebooking link
- [x] Rebooking link → new appointment (token consumed, can't reuse)
- [x] Agent can list vets, list slots, book appointment via voice
- [x] All new endpoints return 404 for non-university clinics
- [x] Existing vet/beauty `pytest` still passes

---

## Week 5-6: Integration + Polish

### Ozan
1. Write integration tests for booking transaction:
   - Concurrent booking: two requests for same slot, only one succeeds
   - Slot exclusion constraint: overlapping slot creation rejected
   - Rebooking atomicity: token only consumed if booking commits
2. Set up RLS policies on Supabase as defense-in-depth (read-only, backend uses service role key for writes)
3. Set up staging environment — separate Supabase project
4. Review all PRs, verify feature flag isolation
5. Load test: 50 concurrent booking requests for same slot

### Engineer B
1. Add rate limiting to university endpoints (booking: 5/min per user, cancel: 3/min per user)
2. Write unit tests for all routers and agent tools
3. Edge case handling:
   - Vet tries to delete a booked slot → reject with error message
   - Rebooking: chosen slot taken during confirmation → return error, token stays unused
   - Agent fuzzy match returns 0 vets → ask caller to try different name/specialty
4. SMS message templates — finalize Turkish text for: confirmation, vet cancellation + rebooking link, patient cancellation notification to vet
5. Verify agent end-to-end with Vapi test calls

### Engineer C
1. Build `/rebook?token=...` page fully:
   - On load: `GET /api/v1/{slug}/university/appointments/rebook/validate?token=...` → get clinic, preferred vet, original appointment info
   - Show preferred vet's slots, allow switching vet
   - On confirm: `POST /rebook` → success page
   - Handle expired/used token: friendly error message + link to regular booking
2. Polish mobile layout on all pages
3. Loading states, error states, empty states
4. All user-facing text in Turkish
5. Vet photo display (from Supabase Storage public URL)
6. SEO meta tags for public pages (`/vets`, `/vets/[id]`)

---

## Week 7: Hardening + Launch

### Shared tasks

| Task | Owner |
|---|---|
| Load test: concurrent bookings | Ozan |
| Rebooking token: expired, used, replayed | Engineer B |
| Agent full flow with Vapi | Engineer B |
| Mobile test (iOS Safari, Android Chrome) | Engineer C |1
| Turkish characters in SMS | Engineer B |
| Production Supabase project | Ozan |
| DNS coordination with university IT | Ozan |
| KVKK aydınlatma metni on register page | Engineer C |
| Deploy FastAPI to production | Ozan |
| Deploy Next.js to Vercel | Engineer C |
| UAT with university stakeholders | All |
| Bug fixes from UAT | All |
| Rollback plan documented | Ozan |
| Go-live | All |

---

## Dependency Graph

```
Week 1-2 (parallel, gate at end):

  Ozan [Supabase + Alembic + models]  ──┐
  Engineer B [Pydantic schemas + stubs]  ├── GATE: contract freeze
  Engineer C [Next.js + mock UI + auth]  ┘

Week 3-4 (sequential dependency):

  Ozan [booking/cancel/rebook services] ──► Engineer B [routers call services]
                                            Engineer B [APIs ready] ──► Engineer C [connects to APIs]
  Engineer B [agent tools] runs in parallel with router work
  Engineer C [auth + API client] can start before all APIs are done

Week 5-6 (parallel):

  Ozan [integration tests + staging + RLS]
  Engineer B [unit tests + rate limits + SMS + edge cases]
  Engineer C [rebook page + polish + mobile]

Week 7 (converge):

  All ──► testing ──► UAT ──► launch
```

---

## Backward Compatibility Checklist

- [ ] All new columns on `appointments` are nullable — existing rows unaffected
- [ ] New models (`Vet`, `VetAvailabilitySlot`, `RebookingToken`, `PendingNotification`) are standalone — no FK changes to existing tables except nullable columns on `appointments`
- [ ] `UNIVERSITY_FLOW_ENABLED=false` means all new routers return 404
- [ ] `business_type="university_vet"` is a new value — existing `"vet"` and `"beauty"` routing untouched
- [ ] Agent routing in `voice.py` / `agent.py` — new `university_vet` type gets its own prompt + tools, doesn't touch vet/beauty agents
- [ ] Existing `pytest -q` must pass at every checkpoint before merging
- [ ] Legacy uniqueness behavior preserved for `vet_id IS NULL`; university allows same `start_time` across different vets
- [ ] No raw `jti` is exposed in URLs; only signed rebooking token is accepted by rebook endpoints
- [ ] Migration dialect guard (`is_pg = bind.dialect.name == "postgresql"`) ensures all PostgreSQL-specific SQL (exclusion constraint, partial indexes) is skipped on SQLite test DB
- [ ] `slot_id` on `Appointment` has no ORM `unique=True`; uniqueness enforced by partial DB index that excludes cancelled rows — allows rebooking the same slot after cancellation
- [ ] `RebookingToken.patient_user_id` has no FK intentionally — tokens survive user deletion; integrity enforced at application level
- [ ] `REBOOKING_SECRET` validated as non-empty in `validate_production_config()` before startup
- [ ] Vets without a linked `user_id` cannot cancel appointments — guard returns clear error; only vets with a linked FastAPI-Users account can authenticate and cancel

---

## Files Created/Modified Summary

### New files:
- `services/token_utils.py` — `sign_rebooking_token()` + `verify_rebooking_token()` using python-jose (Ozan, Week 1-2)
- `services/university_booking_service.py` — booking transaction (Ozan)
- `services/university_cancellation_service.py` — `cancel_by_vet()` + `cancel_by_patient()` + token creation (Ozan)
- `services/university_rebooking_service.py` — rebook with token (Ozan)
- `services/notification_worker.py` — SMS retry queue (Engineer B)
- `schemas_university.py` — all Pydantic schemas (Engineer B, frozen Week 2)
- `api/routers/university_vets.py` — vet listing + admin vet create/update endpoints (Engineer B)
- `api/routers/university_slots.py` — slot management endpoints (Engineer B)
- `api/routers/university_appointments.py` — booking/cancel/rebook endpoints (Engineer B)
- `tools/university_vets.py` — agent tools for vet/slot listing (Engineer B)
- `tools/university_appointments.py` — university booking tool for voice agent (Engineer B)
- `prompts/agent_prompt_university.py` — Turkish university agent prompt (Engineer B)
- `seed_university_data.py` — test data seeder (Ozan)
- `university-web/` — entire Next.js project (Engineer C)

### Modified files:
- `database.py` — add `Vet`, `VetAvailabilitySlot`, `RebookingToken`, `PendingNotification` models + new columns on `Appointment` (Ozan)
- `settings.py` — add `UNIVERSITY_FLOW_ENABLED`, `REBOOKING_SECRET`, `UNIVERSITY_WEB_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` (Ozan)
- `main.py` — register new routers conditionally on `UNIVERSITY_FLOW_ENABLED` (Engineer B)
- `agent.py` — add `university_vet` business type routing (Engineer B)
- `services/google_calendar_client.py` — add vet name to events, add `cancel_event_only()` (Engineer B)
- `alembic/versions/xxx_add_university_tables.py` — migration with `is_pg` dialect guard (Ozan)

### NOT modified:
- `tools/appointments.py` — existing vet/beauty tools untouched; university logic in new `tools/university_vets.py` and `tools/university_appointments.py`
- `prompts/agent_prompt.py` — existing vet prompt untouched
- `prompts/agent_prompt_beauty.py` — existing beauty prompt untouched
- `api/routers/voice.py` — only adds new `elif business_type == "university_vet"` branch
- `api/routers/dashboard.py` — existing dashboard untouched
