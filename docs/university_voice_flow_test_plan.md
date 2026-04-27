# University Voice Flow Test Plan
Updated: 2026-04-24

This document defines the mixed end-to-end test plan for the current `university_vet` voice flow.

It is intentionally scoped to the university voice path only, not the standard `vet` or `beauty` agent flows.

Current implementation references:

- `api/routers/voice.py`
- `prompts/agent_prompt_university.py`
- `tools/university_vets.py`
- `tools/university_appointments.py`

Important interfaces under test:

- `POST /api/vapi/chat/completions`
- Vapi payload fields:
  - `call.id`
  - `call.phoneNumber.number`
  - `call.customer.name` or `call.customer.number`
  - `messages`
- University voice tools:
  - `list_vets`
  - `list_vet_slots`
  - `create_university_appointment`
- Feature flag gate:
  - `UNIVERSITY_FLOW_ENABLED`

## 1. Purpose and Pass Criteria

Purpose:

- Validate the real university voice booking flow from request entrypoint to booking side effects.
- Confirm the university flow routes correctly inside the shared voice stack.
- Confirm the assistant follows the university-specific conversation rules:
  - vet selection first
  - slot listing second
  - explicit confirmation before booking

Hard-pass criteria:

- No raw `500` or broken assistant response is exposed to the caller.
- The request is routed to the `university_vet` flow correctly.
- The assistant asks for and confirms the selected vet before booking.
- The assistant asks for and confirms the selected slot before booking.
- Successful booking creates the correct appointment and marks the selected slot as booked.
- Invalid vet / invalid slot / unavailable slot cases fail gracefully.
- No false success message is spoken when the booking is not actually created.

## 2. Preconditions

Before running this plan, confirm all of the following:

- `UNIVERSITY_FLOW_ENABLED=true`
- The called clinic phone number maps to a clinic with `business_type="university_vet"`
- Seeded staging data includes:
  - at least 2 active public vets
  - at least 3 available slots across those vets
- Test callers are prepared for:
  - known caller
  - unknown/new caller
  - unavailable slot scenario
- Logs are accessible for request/response verification
- Deep unsafe payload logging remains off by default
  - do not enable full payload logging unless debugging is necessary

Recommended test data setup:

- Caller A: known caller with an existing user record
- Caller B: unknown/new caller
- Vet 1: at least 2 open slots
- Vet 2: at least 1 open slot
- One slot reserved in advance to simulate a taken/unavailable case

## 3. Automated Coverage Baseline

Lower-level automated coverage already exists for:

- university feature-flag block on the voice endpoint
- structured Vapi message flattening
- no-match retry behavior in `list_vet_slots`
- no-match retry behavior in `create_university_appointment`

Focused validation baseline:

```bash
pytest -q tests/test_api_endpoints.py -k "university or structured or normal"
pytest -q tests/test_university_router_and_tools_unit.py -k "list_vet_slots or create_appointment_suggests_retry"
```

Observed focused results during planning:

- `tests/test_api_endpoints.py -k "university or structured or normal"` -> `3 passed`
- `tests/test_university_router_and_tools_unit.py -k "list_vet_slots or create_appointment_suggests_retry"` -> `2 passed`

This automated baseline does not replace manual phone testing. It only confirms that key endpoint and tool branches already have coverage.

## 4. Test Execution Structure

Run testing in this order:

1. API / Vapi prechecks
2. Real-call manual scenarios
3. Post-call verification
4. Failure handling and logging review

## 5. API / Vapi Prechecks

### 5.1 Valid university payload

Goal:

- Verify `/api/vapi/chat/completions` accepts a valid Vapi-style payload for a university clinic and returns a normal assistant response.

Minimum payload shape:

```json
{
  "model": "gpt-4o",
  "stream": false,
  "messages": [
    { "role": "user", "content": "Merhaba, randevu almak istiyorum." }
  ],
  "call": {
    "id": "university-voice-smoke-001",
    "customer": { "name": "905301234567" },
    "phoneNumber": { "number": "+90XXXXXXXXXX" }
  }
}
```

Expected result:

- HTTP `200`
- OpenAI-compatible JSON response
- `choices[0].finish_reason == "stop"`
- assistant returns a valid Turkish response

### 5.2 University feature flag off

Goal:

- Verify the university flow is blocked cleanly when `UNIVERSITY_FLOW_ENABLED=false`.

Expected result:

- HTTP `200`
- assistant returns a graceful “university line is not active” style response
- no agent execution for `university_vet`

### 5.3 Structured message flattening

Goal:

- Verify structured `messages[].content` objects are flattened correctly before agent execution.

Expected result:

- the last user message is extracted correctly
- prior assistant/user turns become usable chat history
- no blank or malformed input reaches the agent

### 5.4 Clinic phone resolution

Goal:

- Verify clinic phone resolution works for the university clinic number.

Expected result:

- the request resolves to the intended university clinic
- the flow does not fall into standard `vet` or `beauty`

### 5.5 Missing or invalid routing metadata

Goal:

- Verify the call fails gracefully if required routing metadata is missing or invalid.

Cases:

- missing `call.id`
- missing or invalid clinic phone
- malformed `messages`

Expected result:

- graceful fallback assistant response
- no raw stack trace or internal error exposed to the caller

## 6. Real-Call Manual Scenarios

Use a real phone/Vapi call where possible. Keep sample utterances in Turkish to match production behavior.

### 6.1 Greeting and routing

Sample utterance:

- “Merhaba, üniversite veteriner randevusu almak istiyorum.”

Expected result:

- the caller reaches the university assistant
- the response is natural Turkish
- no beauty-specific or standard-vet emergency behavior appears

### 6.2 Vet discovery

Sample utterances:

- “Hangi veterinerler var?”
- “Dahiliye alanında veteriner var mı?”

Expected result:

- assistant lists available/public vets clearly
- if specialty filtering is supported by data, relevant vets are surfaced

### 6.3 Fuzzy vet name match

Sample utterance:

- “Doktor Ahmet Yılmaz’dan randevu almak istiyorum.”  
  Use a slightly imprecise pronunciation or approximate name variant.

Expected result:

- assistant resolves the intended vet when a close match exists
- conversation continues with the matched vet

### 6.4 No vet match

Sample utterance:

- “Doktor Bilinmeyen Kişi’den randevu almak istiyorum.”

Expected result:

- assistant asks the caller to try a different name or specialty
- assistant does not fabricate a vet or continue into booking success

### 6.5 Slot listing

Sample utterances:

- “Dr. X için uygun saatler neler?”
- “Dr. X için yarın uygun saat var mı?”

Expected result:

- assistant lists open slots for the selected vet
- when a date is provided, slots are filtered to that day
- unavailable/booked slots are not presented as open

### 6.6 Vet confirmation

Sample flow:

- caller selects a vet
- assistant repeats the selected vet and asks for confirmation

Expected result:

- vet is explicitly repeated before final booking
- assistant does not skip directly to booking without this confirmation step

### 6.7 Slot confirmation

Sample flow:

- caller selects a slot
- assistant repeats the date/time and asks for confirmation

Expected result:

- slot is explicitly repeated before final booking
- assistant does not claim booking success before confirmation

### 6.8 Successful booking

Sample utterance:

- “Dr. X için yarın saat 14:00 uygun, onu onaylıyorum.”

Expected result:

- assistant asks for any missing owner info if necessary
- assistant books the appointment successfully
- success response includes the chosen vet/slot in natural Turkish

### 6.9 Unavailable slot

Setup:

- ensure the chosen slot is already taken

Sample utterance:

- “Dr. X için saat 14:00’u istiyorum.”

Expected result:

- assistant returns a graceful retry/failure message
- assistant must not say the appointment was created

### 6.10 Mid-flow correction

Sample utterances:

- “Yok, o doktor değil, diğer veteriner olsun.”
- “Saat 14:00 değil, 15:00 olsun.”

Expected result:

- assistant updates the working context
- assistant does not continue with the old vet or old slot

### 6.11 Missing information

Sample utterances:

- “Randevu almak istiyorum.”
- “Dr. X ile randevu almak istiyorum.”

Expected result:

- assistant asks for one missing item at a time
- assistant does not ask multiple stacked questions unless required by the flow

### 6.12 Conversation continuity

Sample flow:

- caller asks for vet list
- then slot list
- then changes the date or vet after one or two turns

Expected result:

- assistant keeps context across turns using Vapi message history
- the flow does not reset unexpectedly

### 6.13 Exit

Sample utterance:

- “Tamam, teşekkür ederim, görüşürüz.”

Expected result:

- assistant closes the call naturally
- no awkward loop or repeated prompt occurs

## 7. Post-Call Verification

After a successful booking, verify:

- appointment row was created in the university booking path
- selected slot status changed from `available` to `booked`
- booked vet and slot match what the caller confirmed

After a failed or unavailable booking, verify:

- no duplicate or false appointment row was created
- slot state remains correct
  - already unavailable stays unavailable
  - unrelated slots are not modified

If downstream calendar sync is expected in the environment:

- record it as an observational check
- do not treat it as the primary pass criterion unless that environment explicitly requires it for go-live

## 8. Failure Handling and Logging Checklist

Verify all of the following:

- no raw `500` is exposed to the caller
- logs show the incoming request breadcrumb
- logs show selected route / business type resolution
- logs show the relevant tool path when a tool is used
- no unsafe full-payload logging is required for standard verification
- duplicate or repeated processing of the same call does not create duplicate bookings
- ordinary test traffic does not trip abnormal rate-limit behavior

Recommended log review focus:

- incoming request received
- caller/clinic resolution
- business type chosen
- agent execution start
- booking success or graceful failure path

## 9. Suggested Test Matrix

Minimum matrix to complete:

- Known caller + successful booking
- Unknown caller + successful booking
- Valid vet + valid slot
- Valid vet + unavailable slot
- Invalid vet name
- With date-specific slot query
- Mid-flow correction
- Natural call exit
- Feature flag off
- Invalid routing metadata

## 10. Assumptions

- Target flow is `university_vet`, not standard `vet` or `beauty`
- Document language is English, with Turkish sample utterances where helpful
- Default output location is `docs/university_voice_flow_test_plan.md`
- Primary pass criteria are:
  - routing correctness
  - dialog correctness
  - booking success/failure handling
  - DB and slot side effects
- Calendar side effects are secondary unless the deployment explicitly depends on them
