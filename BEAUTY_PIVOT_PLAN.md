# Beauty Market Pivot — Implementation Plan

## Context

Our vet clinic voice AI works but faces market resistance in healthcare. The beauty market (barbers, nail salons) has the same core need — answering calls and booking appointments — with zero liability risk. Goal: deploy to 1-3 beauty salons ASAP for real-world testing and first revenue.

**Architecture decision:** Single database, single codebase. A `business_type` field on Clinic routes to different prompts, tools, and behavior. All vet functionality stays untouched.

**Phone/SMS provider:** Verimor for both inbound numbers (connected to Vapi via SIP) and outbound SMS. The column `twilio_phone_number` on Clinic will be renamed to `phone_number` to reflect this.

**Team:** 3 engineers — Ozan (lead) + Engineer A + Engineer B.

---

## Work Split & Dependencies

```
              Day 1                      Day 2                    Day 3            Day 4-5
         ┌────────────────┐        ┌────────────────┐      ┌──────────────┐   ┌──────────────┐
OZAN     │ Write beauty   │        │ agent.py       │      │ Integration  │   │ Onboard real │
(Lead)   │ salon prompt   │        │ routing +      │      │ testing +    │   │ salon, tune  │
         │ (independent)  │        │ voice.py       │      │ prompt tuning│   │ prompts      │
         └────────────────┘        └────────────────┘      └──────────────┘   └──────────────┘

         ┌────────────────┐        ┌────────────────┐
ENG A    │ Schema changes │──merge─▶ appointment_   │
         │ + migration +  │   ▲    │ service.py +   │
         │ phone rename   │   │    │ dashboard.py   │
         │ (independent)  │   │    └────────────────┘
         └────────────────┘   │
                              │
         ┌────────────────┐   │    ┌────────────────┐
ENG B    │ Seed data +    │   │    │ Pricing tool + │
         │ tool_schemas   │   │    │ appointment    │
         │ (independent)  │   └────│ tool updates   │
         └────────────────┘        │ (NEEDS A's     │
                                   │  merge first!) │
                                   └────────────────┘
```

### Dependency Rules

- **Day 1:** Everyone works independently. No blockers.
- **Day 2:** Engineer B's work depends on Engineer A's Day 1 branch being merged first (tools need the new schema columns). Ozan's work is independent both days.
- **Day 3:** All branches merged. Everyone tests together.

### Branch Strategy

- **Ozan:** `feature/beauty-prompt`
- **Engineer A:** `feature/beauty-schema`
- **Engineer B:** `feature/beauty-tools` (starts Day 1 tasks, then rebases on A's merge for Day 2)

---

## OZAN (Lead) — Product & AI Layer

### Day 1: Write the Beauty Salon Prompt

**Create file:** `prompts/agent_prompt_beauty.py`

This is the most critical task. The voice experience is 90% determined by the prompt. Use `prompts/agent_prompt.py` as your structural template but rewrite all content for beauty salons.

**What to keep from vet prompt (same structure):**
- Date/time reading rule (natural Turkish, never ISO format)
- `user_context` JSON handling and identity management (Rules 3, 5)
- Information gathering rule: ask ONE missing piece at a time (Rule 6)
- Stay in role (Rule 7)
- Chat history usage (Rule 8)
- Never fake actions — always call tools (Rule 9)
- Eager tool calling (Rule 10)
- Cancellation flow — 2-step with find_and_confirm then confirm (Rule 11)
- List appointments (Rule 12)
- Modify appointment flow with event ID selection (Rule 13)
- Brief and natural conversation (Rule 16)
- Knowledge base usage for salon FAQ (Rule 18)
- Confirm after action + exit conversation (Rules 19, 20)

**What to change:**
- Opening line: `"Sen, '{clinic_name}' guzellik salonu icin calisan, profesyonel ve dogal bir asistansin."` (not veteriner klinigi)
- **Remove entirely:** Rule 14 (pet selection), Rule 17 (emergency transfer)
- **Remove from tool list in prompt:** `trigger_emergency_transfer` — never mention it
- **Replace Rule 15 (service normalization):** Beauty services instead of vet:
  - "sac kesimi", "tiras", "kesim" → `service="Sac Kesimi"`
  - "boya", "boyama", "rofle" → `service="Sac Boyama"`
  - "fon" → `service="Fon"`
  - "manikur" → `service="Manikur"`
  - "pedikur" → `service="Pedikur"`
  - "cilt bakimi" → `service="Cilt Bakimi"`
  - "kas alimi", "kas dizayn" → `service="Kas Dizayni"`
  - "agda" → `service="Agda"`
- **Add "talk to human" rule:** When caller insists on speaking to a person, say: "Numaranizi aldim, en kisa surede sizinle iletisime gececegiz. Baska bir konuda yardimci olabilir miyim?" — no transfer happens
- **No pet_name:** The `create_appointment` tool no longer requires `pet_name` for beauty. Prompt should NOT ask for pet name. Required info: customer name (if new), date, time, service.
- **Pricing:** Tell the agent to use `query_price_beauty` tool for pricing queries.

**Export as:** `BEAUTY_SYSTEM_PROMPT` variable

### Day 2: Agent Routing & Voice Layer

#### Update agent.py

**File:** `agent.py`

1. Import both prompts:
   ```python
   from prompts.agent_prompt import SYSTEM_PROMPT
   from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
   ```

2. Change `__init__` to accept `business_type`:
   ```python
   def __init__(self, business_type: str = "vet"):
   ```

3. Select prompt based on business_type:
   ```python
   if business_type == "beauty":
       system_prompt = BEAUTY_SYSTEM_PROMPT
   else:
       system_prompt = SYSTEM_PROMPT
   ```

4. Select tools based on business_type:
   - **beauty:** `query_price_beauty`, `create_appointment`, `find_and_confirm_cancellation`, `confirm_cancellation`, `exit_conversation`, `list_appointments`, `modify_appointment`, `query_knowledge_base`
   - **vet:** same as current (all 9 tools including `trigger_emergency_transfer` and `query_price`)

5. Fix Zemberek crash (line 37): Wrap `get_zemberek()` in try/except so the app doesn't crash on import failure.

#### Update voice.py — Agent caching per business_type

**File:** `api/routers/voice.py`

1. Replace single global agent with a dict cache:
   ```python
   _agents: dict[str, LangChainAgent] = {}

   def _get_agent(business_type: str) -> LangChainAgent:
       if business_type not in _agents:
           _agents[business_type] = LangChainAgent(business_type=business_type)
       return _agents[business_type]
   ```

2. In the webhook handler, after clinic is resolved, get the right agent:
   ```python
   agent = _get_agent(clinic.business_type)
   ```

3. Safety net — if emergency status returned for beauty, ignore it:
   ```python
   if status == "emergency" and clinic.business_type == "beauty":
       status = "continue"
   ```

---

## ENGINEER A — Schema & Service Layer

### Day 1: Database Schema + Migration + Phone Rename

**Branch:** `git checkout -b feature/beauty-schema`

#### Task A1: Add `business_type` to Clinic model

**File:** `database.py`, inside `Clinic` class (after `is_active` line ~125)

Add:
```python
business_type = Column(String, nullable=False, default="vet", server_default="vet")
```

`server_default="vet"` means all existing clinic rows automatically get "vet" — zero breakage.

#### Task A2: Make `pet_id` nullable on Appointment

**File:** `database.py`, line 250

Change:
```python
pet_id = Column(Integer, ForeignKey("pets.id"), nullable=False)
```
To:
```python
pet_id = Column(Integer, ForeignKey("pets.id"), nullable=True)
```

Beauty appointments won't have pets. Vet appointments still provide pet_id — nothing breaks.

#### Task A3: Add flat `price` column to ClinicServicePrice

**File:** `database.py`, inside `ClinicServicePrice` class (after `price_for_exotic_animals` line ~225)

Add:
```python
price = Column(String, nullable=True)  # Flat price for non-vet businesses (beauty salons etc.)
```

Beauty salons use this single price column. Vet clinics keep using the 6 animal-type columns.

#### Task A4: Rename `twilio_phone_number` to `phone_number`

We use Verimor, not Twilio. The column name should reflect this.

**File:** `database.py`, line 111

Change:
```python
twilio_phone_number = Column(String, nullable=False, unique=True)
```
To:
```python
phone_number = Column(String, nullable=False, unique=True)
```

Also rename the function `find_clinic_by_twilio_number` → `find_clinic_by_phone_number` in database.py.

**Then search and replace `twilio_phone_number` in ALL these files:**

| # | File | What to change |
|---|------|---------------|
| 1 | `database.py` | Column definition + function name |
| 2 | `api/routers/voice.py` | Function call |
| 3 | `api/routers/superadmin.py` | Clinic create/update |
| 4 | `templates/superadmin_clinics.html` | Form field label |
| 5 | `scheduler.py` | Field reference |
| 6 | `seed_multitenant_data.py` | Seed data dict key |
| 7 | `scripts/setup/seed_database.py` | Seed data dict key |
| 8 | `scripts/setup/create_test_data.py` | Seed data dict key |
| 9 | `scripts/clinic_management/list_clinics.py` | Display |
| 10 | `migrate.py` | Field reference |
| 11 | `tests/test_api_endpoints.py` | Test fixtures |
| 12 | `tests/test_agent_memory.py` | Test fixtures |
| 13 | `tests/test_reminders.py` | Test fixtures |
| 14 | `alembic/versions/b58b3ce27d19_*.py` | Initial migration |

**Important:** The Alembic migration must handle this as a column RENAME (not drop+create) to preserve data.

#### Task A5: Add `business_type` to ClinicCtx

**File:** `schemas.py`, inside `ClinicCtx` dataclass (line ~53)

Add field:
```python
business_type: str = "vet"
```

Also update `default_clinic_ctx()` to include `business_type="vet"` in the return.

**File:** `api/dependencies.py` — Where `ClinicCtx(...)` is constructed from the DB model, add:
```python
business_type=clinic_model.business_type,
```

#### Task A6: Add `get_service_price_flat` DB helper

**File:** `database.py` (near the existing `get_service_price_for_clinic` function)

Add:
```python
async def get_service_price_flat(db: AsyncSession, clinic_id: int | None, service_name: str) -> str | None:
    """Get flat price for a service (used by beauty salons)."""
    stmt = (
        select(ClinicServicePrice.price)
        .join(Service, Service.id == ClinicServicePrice.service_id)
        .where(Service.service_name == service_name)
    )
    if clinic_id is not None:
        stmt = stmt.where(ClinicServicePrice.clinic_id == clinic_id)

    result = await db.execute(stmt)
    return result.scalar_one_or_none()
```

#### Task A7: Create Alembic migration

```bash
alembic revision --autogenerate -m "add beauty support: business_type, nullable pet_id, flat price, rename phone"
```

**Review the generated migration carefully:**
- The `twilio_phone_number` → `phone_number` rename might be auto-detected as drop+add. If so, manually fix it to use `op.alter_column(..., new_column_name=...)` or `batch_op.alter_column(...)`.
- Verify `business_type` has `server_default="vet"`.
- Verify `pet_id` nullable change is present.
- Verify `price` column add is present.

#### Task A8: Run tests

```bash
pytest -q
```

All existing tests must pass. Fix any failures from the phone_number rename (update test fixtures that reference `twilio_phone_number`).

### Day 2: Service Layer Updates

**(Start after your Day 1 branch is merged into develop)**

#### Task A9: Update appointment_service.py for optional pet

**File:** `services/appointment_service.py`

1. **Function signature** (`schedule_event`, line 52): Change `pet_id: int` to `pet_id: int | None`

2. **Summary generation** (around line 72-78):
   ```python
   if pet_name and pet_name.strip():
       pet_label = pet_name.strip().capitalize()
       summary = f"{pet_label} - {summary_service_part}"
   else:
       summary = summary_service_part
   ```

3. **Description** (line 82):
   ```python
   if pet_label and pet_label != "Evcil Dostunuz":
       description = f"Sahip: {full_name or 'Belirtilmedi'} (Tel: {contact_info})\nHayvan: {pet_label}"
   else:
       description = f"Musteri: {full_name or 'Belirtilmedi'} (Tel: {contact_info})"
   ```

4. **Idempotency key** (line 90):
   ```python
   pet_part = str(pet_id) if pet_id else "no_pet"
   key = f"{clinic.id}:{user_id}:{pet_part}:{service}:{start.isoformat()}"
   ```

#### Task A10: Update dashboard.py response model

**File:** `api/routers/dashboard.py`

1. In `DashboardAppointment` (line 38): Change `pet_name: str` to `pet_name: str = ""`
2. In the GET endpoint, handle missing pet: `pet_name=appt.pet.pet_name if appt.pet else ""`

---

## ENGINEER B — Tools & Seed Data

### Day 1: Seed Data + Schema Update (independent, no blockers)

**Branch:** `git checkout -b feature/beauty-tools`

#### Task B1: Create beauty seed script

**New file:** `seed_beauty_data.py`

Copy the structure of `seed_multitenant_data.py` but for a beauty salon. Here's exactly what to seed:

**Clinic:**
```python
{
    "slug": "demo-kuafor",
    "name": "Demo Kuafor Salonu",
    "google_calendar_id": "REPLACE_WITH_REAL_CALENDAR",
    "phone_number": "+90XXXXXXXXXX",  # Verimor number
    "timezone": "Europe/Istanbul",
    "working_hours_start": time(9, 0),
    "working_hours_end": time(20, 0),
    "appointment_duration_minutes": 30,
    "emergency_phone_number": None,
    "email": "demo@kuafor.com",
    "address": "Istanbul",
    "is_active": True,
    "business_type": "beauty"
}
```

**Services:**
```python
services_data = [
    {"service_name": "Sac Kesimi (Erkek)", "category": "Sac", "description": "Erkek sac kesimi"},
    {"service_name": "Sac Kesimi (Kadin)", "category": "Sac", "description": "Kadin sac kesimi"},
    {"service_name": "Sac Boyama", "category": "Sac", "description": "Sac boyama hizmeti"},
    {"service_name": "Fon", "category": "Sac", "description": "Fon cekim hizmeti"},
    {"service_name": "Manikur", "category": "Tirnak", "description": "El bakimi ve tirnak susleme"},
    {"service_name": "Pedikur", "category": "Tirnak", "description": "Ayak bakimi"},
    {"service_name": "Agda", "category": "Vucut", "description": "Agda hizmeti"},
    {"service_name": "Cilt Bakimi", "category": "Cilt", "description": "Yuz cilt bakimi"},
    {"service_name": "Kas Dizayni", "category": "Yuz", "description": "Kas sekillendirme"},
    {"service_name": "Sakal Tirasi", "category": "Erkek", "description": "Sakal tirasi ve bakimi"},
]
```

**Prices** (use the `price` column, NOT the animal columns):
```python
prices = {
    "Sac Kesimi (Erkek)": "250 TL",
    "Sac Kesimi (Kadin)": "500 TL",
    "Sac Boyama": "800 TL",
    "Fon": "200 TL",
    "Manikur": "300 TL",
    "Pedikur": "350 TL",
    "Agda": "400 TL",
    "Cilt Bakimi": "600 TL",
    "Kas Dizayni": "150 TL",
    "Sakal Tirasi": "200 TL",
}
```

**Admin user:**
```python
{
    "email": "admin@demokuafor.com",
    "full_name": "Salon Admin",
    "phone_number": "+90XXXXXXXXXX",
    "role": "admin",
    "clinic_id": demo_clinic.id,
    "is_verified": True
}
```

**Do NOT create any Pet records.**

#### Task B2: Make `pet_name` optional in tool schema

**File:** `tools/tool_schemas.py`

Find the `AppointmentCreateInput` class. Change `pet_name` from required to optional:
```python
pet_name: Optional[str] = None  # Required for vet, not needed for beauty
```

If there's a validator for `pet_name`, make it skip validation when value is `None`.

### Day 2: Tool Updates (WAIT for Engineer A's branch to merge first!)

**Rebase your branch:** `git rebase develop` (after A's merge)

#### Task B3: Update create_appointment tool for beauty

**File:** `tools/appointments.py`, function `create_appointment` (line 21-126)

1. After line 36 (`clinic = clinic_context.get()`), add:
   ```python
   is_beauty = clinic.business_type == "beauty"
   ```

2. Replace line 88 (pet creation). Change:
   ```python
   pet = await database.find_or_create_pet(db, user_id=user_obj.id, clinic_id=clinic_id_for_user, pet_name=pet_name, species="")
   ```
   To:
   ```python
   if is_beauty:
       pet = None
       pet_id = None
   else:
       if not pet_name:
           return "Randevu olusturabilmem icin evcil hayvaninizin adini ogrenebilir miyim?"
       pet = await database.find_or_create_pet(db, user_id=user_obj.id, clinic_id=clinic_id_for_user, pet_name=pet_name, species="")
       pet_id = pet.id
   ```

3. Update the `details` dict (line 92-100):
   ```python
   details = {
       "appointment_date": appointment_date,
       "appointment_time": appointment_time,
       "service": service,
       "full_name": final_owner_name,
       "owner_email": final_owner_email,
       "owner_phone": owner_phone
   }
   if pet_name:
       details["pet_name"] = pet_name
   ```

4. Update the `svc.handle_appointment_request` call (line 102):
   ```python
   result = await svc.handle_appointment_request(
       clinic=clinic, user_id=user_obj.id,
       pet_id=pet_id if not is_beauty else None,
       details=details
   )
   ```

5. Update the SMS text (lines 111-113):
   ```python
   if is_beauty:
       sms_text = (
           f"Sayin {final_owner_name or 'Musterimiz'}, {appointment_date} {appointment_time} "
           f"tarihindeki {service} randevunuz olusturulmustur. {clinic_name}."
       )
   else:
       sms_text = (
           f"Sayin {pet_name} sahibi, {appointment_date} {appointment_time} "
           f"tarihindeki randevunuz olusturulmustur. {clinic_name}."
       )
   ```

#### Task B4: Create beauty pricing tool

**File:** `tools/pricing.py`

Add a NEW function below the existing `query_price` (do NOT modify `query_price`):

```python
@tool
async def query_price_beauty(user_query: str) -> str:
    """Bir guzellik salonu hizmetinin (sac kesimi, manikur, fon gibi) fiyatini ogrenmek icin kullanilir. Kullanicinin sorusunu girdi olarak alir. Ornek: 'Sac kesimi ne kadar?'"""

    increment_metric("tool_calls", {"tool": "query_price_beauty"})
    _t0 = perf_counter()

    if not user_query or not user_query.strip():
        return "Ne hakkinda fiyat bilgisi istediginizi anlayamadim."

    clinic = clinic_context.get()
    if not clinic:
        return "Salon bilgisi bulunamadi. Lutfen tekrar deneyin."

    clinic_id = None if clinic.id == 'default' else int(clinic.id)

    async with database.SessionLocal() as db:
        all_services = await database.get_all_service_names(db)

        best_match = process.extractOne(user_query.lower(), all_services, scorer=WRatio)

        if not best_match or best_match[1] <= MATCH_THRESHOLD:
            return "Sordugunuz hizmeti tam anlayamadim. Lutfen daha net belirtir misiniz? (Orn: 'Sac kesimi ne kadar?')"

        detected_service = best_match[0]

        price = await database.get_service_price_flat(db, clinic_id=clinic_id, service_name=detected_service)
        if not price:
            return f"'{detected_service}' hizmeti icin fiyat bilgisi bulunamadi."

        price_for_tts = price.replace('.', '').replace(',', '')
        if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
            price_for_tts = price_for_tts.upper().replace("TL", " Turk Lirasi").strip()

        return f"'{detected_service}' hizmetinin ucreti: {price_for_tts} Turk Lirasidir."
```

---

## Day 3: Integration Testing (All 3 Together)

All branches merged into develop. Everyone tests together.

### Test Checklist

| # | Test | Expected Result |
|---|------|----------------|
| 1 | `pytest -q` | All existing tests pass (vet regression) |
| 2 | `uvicorn main:app --reload` | App starts without crashes or Zemberek errors |
| 3 | Call beauty demo number, book appointment | Google Calendar event created, SMS sent, DB record has `pet_id=NULL` |
| 4 | Ask "Sac kesimi ne kadar?" on beauty line | Returns "250 Turk Lirasi" |
| 5 | Say "acil" on beauty line | Normal response, NO call transfer |
| 6 | Say "birisiyle gorusmek istiyorum" on beauty line | Agent offers callback, no transfer |
| 7 | Call existing vet clinic number | Everything works as before (pet required, emergency transfer works) |
| 8 | List/modify/cancel on beauty line | All work without pet references in responses |

---

## Day 4-5: Demo & First Salon

1. Get a real Verimor number for the demo salon
2. Connect it to Vapi via SIP trunk
3. Connect a real Google Calendar
4. Seed the real salon's services and prices via the seed script
5. Call it 20+ times, fix prompt issues from transcripts
6. Walk into a real barber shop, demo on speakerphone
7. Onboard first paying salon

---

## Files Modified — Full Summary

| File | Who | Change |
|------|-----|--------|
| `database.py` | Eng A | Add `business_type` on Clinic, `pet_id` nullable, `price` column, rename `twilio_phone_number` → `phone_number`, add `get_service_price_flat()` |
| `schemas.py` | Eng A | Add `business_type` to ClinicCtx |
| `api/dependencies.py` | Eng A | Pass `business_type` when constructing ClinicCtx |
| `services/appointment_service.py` | Eng A | Handle `pet_id=None`, update summary/description |
| `api/routers/dashboard.py` | Eng A | Make `pet_name` optional in response |
| 14 files referencing `twilio_phone_number` | Eng A | Rename to `phone_number` |
| `alembic/versions/xxx.py` | Eng A | **New** — migration |
| `prompts/agent_prompt_beauty.py` | Ozan | **New** — beauty salon system prompt |
| `agent.py` | Ozan | Business_type routing for prompt/tools, Zemberek fix |
| `api/routers/voice.py` | Ozan | Agent cache per business_type, emergency safety net |
| `tools/pricing.py` | Eng B | Add `query_price_beauty` tool |
| `tools/appointments.py` | Eng B | Make pet optional for beauty, update SMS |
| `tools/tool_schemas.py` | Eng B | Make `pet_name` optional |
| `seed_beauty_data.py` | Eng B | **New** — beauty salon seed data |
