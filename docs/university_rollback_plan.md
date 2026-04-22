# University Production Rollback Plan
Updated: 2026-03-09

This plan is for production rollback if the university launch introduces booking, cancellation, rebooking, agent, or deployment failures.

---

## Rollback Triggers

Rollback immediately if any of these occur after production deploy:

1. Double booking is observed
2. Booking or rebooking returns sustained 5xx responses
3. Rebooking tokens are accepted more than once
4. Frontend cannot complete booking flow
5. Vapi or notification path creates invalid customer outcomes
6. Production data exposure or RLS issue is detected

---

## Owners

1. Backend rollback owner: Ozan
2. Frontend rollback owner: Engineer C
3. Agent / tooling rollback owner: Engineer B

---

## Immediate Containment

1. Disable new university traffic by setting `UNIVERSITY_FLOW_ENABLED=false` and redeploying backend.
2. Pause any production comms that direct users into the flow.
3. Announce incident status internally before further changes.

This is the fastest safe containment step because router registration is already feature-flag gated.

---

## Backend Rollback

If the latest backend deploy is the source of failure:

1. Re-deploy the previous known-good backend image / commit.
2. Re-run:
   `python scripts/utils/launch_gate_preflight.py --env-file .env.production --require-production`
3. Verify:
   - `/health` or equivalent app startup succeeds
   - booking routes are disabled if `UNIVERSITY_FLOW_ENABLED=false`
   - internal metrics endpoint still responds with token

---

## Frontend Rollback

If the issue is on the Next.js side only:

1. Revert Vercel to the previous deployment.
2. Keep backend unchanged unless API misuse is also present.
3. Re-test:
   - vet list page
   - slot selection
   - booking submit
   - rebooking page

---

## Database Rollback

Avoid schema rollback first unless the incident is proven to be migration-related.

Preferred order:

1. Roll back application deploy
2. Disable university traffic
3. Restore database only if data corruption or incompatible schema behavior is confirmed

If database restore is required:

1. Use the pre-launch backup snapshot from Supabase
2. Restore to a fresh recovery target first
3. Validate restored data before re-pointing production traffic

Do not run ad-hoc destructive SQL directly in production as the first response.

---

## Validation After Rollback

1. Confirm production app starts without config failures
2. Confirm no public booking traffic can enter broken university routes
3. Confirm existing non-university flows remain healthy
4. Confirm metrics and logs are still available for incident review

---

## Re-Launch Criteria

Do not re-enable university traffic until:

1. Root cause is identified
2. Fix is reviewed and merged
3. Staging smoke tests pass
4. Load test passes again
5. UAT-critical path is revalidated
6. `docs/execution-plan-v2.md` is re-checked for any missed rollout-critical requirement related to the incident
