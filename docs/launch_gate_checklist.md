# Beauty Launch Gate Checklist
Updated: 2026-02-08

This checklist is for final go/no-go before deploying to a real salon.

---

## 1) Branch + Baseline

1. Work from `feature/phase5-launch-gate`.
2. Confirm latest tests:
   `pytest -q`
3. Expected baseline:
   - Green suite (with known integration skip/xfail items only)

---

## 2) Production Preflight

Run:

```bash
python scripts/utils/launch_gate_preflight.py --require-production
```

Pass criteria:

1. `APP_ENV=production`
2. `STRICT_TENANT_RESOLUTION=true`
3. `INTERNAL_METRICS_TOKEN` is set
4. `OPENAI_API_KEY` is set
5. `GOOGLE_APPLICATION_CREDENTIALS` points to an existing file
6. `VERIMOR_USERNAME`, `VERIMOR_PASSWORD`, `VERIMOR_HEADER` are set

Notes:

1. `PUBLIC_BASE_URL` should not be localhost in production.
2. If this check fails, do not deploy.

---

## 3) API Smoke Tests (Local/Staging)

Use your beauty clinic phone mapping in payload:

```json
{
  "model": "gpt-4o",
  "stream": false,
  "messages": [
    { "role": "user", "content": "Sac kesimi ne kadar?" }
  ],
  "call": {
    "id": "smoke-price-001",
    "customer": { "name": "+905551112233" },
    "phoneNumber": { "number": "+90XXXXXXXXXX" }
  }
}
```

Endpoint:

```bash
curl -sS -X POST "http://localhost:8000/api/vapi/chat/completions" \
  -H "Content-Type: application/json" \
  -d @payload.json
```

Run these scenarios:

1. Price query: "Sac kesimi ne kadar?"
2. Booking create: "Yarin saat 13:00 sac kesimi randevusu alabilir miyim?"
3. List appointments: "Randevularimi listeler misin?"
4. Modify appointment: "Randevumu 15:00'e alalim."
5. Cancel appointment: "Randevumu iptal etmek istiyorum."
6. Human request: "Yetkili biriyle gorusmek istiyorum."
7. Beauty emergency phrase: "Acil" (must NOT transfer call for beauty profile).

Pass criteria:

1. Beauty line does not emit `transferCall`.
2. Booking flow succeeds end-to-end.
3. Human request creates callback flow (and salon notification path).
4. API does not return 500.

---

## 4) Metrics / Observability Gate

Query metrics:

```bash
curl -sS "http://localhost:8000/internal/metrics" \
  -H "X-Internal-Metrics-Token: $INTERNAL_METRICS_TOKEN"
```

Confirm counters/durations increase for:

1. `create_appointment`
2. `list_appointments`
3. `modify_appointment`
4. `find_and_confirm_cancellation`
5. `confirm_cancellation`
6. `query_price_beauty`

---

## 5) Canary Rollout (1 Salon)

1. Deploy to one real salon only.
2. Monitor for at least 24 hours:
   - 5xx rate on `/api/vapi/chat/completions`
   - tool error rates
   - callback creation logs
   - booking success count
3. Review transcripts and tune prompt wording only if needed.

---

## 6) Go / No-Go Decision

Go only if:

1. Preflight is all PASS (no FAIL).
2. Smoke tests pass all critical flows.
3. No unexpected transfer behavior in beauty profile.
4. Canary has at least one successful real booking and no critical incident.

If any critical fail:

1. Stop rollout.
2. Fix on branch.
3. Re-run sections 2, 3, and 4.
