#!/usr/bin/env python3
"""Load test for university booking race conditions.

Runs N concurrent booking attempts against the same slot.
Expected outcome:
  - exactly 1 success
  - remaining requests fail with SlotUnavailableError

Usage:
  APP_ENV=staging python scripts/utils/university_booking_load_test.py
  APP_ENV=staging python scripts/utils/university_booking_load_test.py --requests 50
  APP_ENV=staging python scripts/utils/university_booking_load_test.py --clinic-slug istanbul-universitesi-vet
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import statistics
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Ensure project root imports work when script is executed directly.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database import Appointment, Clinic, SessionLocal, User, VetAvailabilitySlot
from services.university_booking_service import SlotUnavailableError, book_appointment
from settings import settings


DEFAULT_CLINIC_SLUG = "istanbul-universitesi-vet"


@dataclass
class AttemptResult:
    outcome: str
    latency_ms: float
    error_type: str | None = None
    error_message: str | None = None


def _to_utc_naive(dt_value):
    if dt_value.tzinfo is None:
        return dt_value
    return dt_value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


async def _has_start_time_conflict(
    *,
    db: AsyncSession,
    clinic_id: int,
    start_time_utc_naive,
) -> bool:
    """
    Check for any existing appointment at the same clinic+start_time.
    This avoids picking a slot that is "available" but blocked by
    historical uniqueness constraints or existing appointments.
    """
    conflict_result = await db.execute(
        select(Appointment.id).where(
            Appointment.clinic_id == clinic_id,
            Appointment.start_time == start_time_utc_naive,
        )
    )
    return conflict_result.scalars().first() is not None


async def _resolve_target(
    *,
    db: AsyncSession,
    clinic_slug: str,
    explicit_slot_id: str | None,
    user_email: str | None,
) -> tuple[int, uuid.UUID, uuid.UUID, uuid.UUID]:
    clinic_result = await db.execute(
        select(Clinic).where(
            Clinic.slug == clinic_slug,
            Clinic.is_active == True,
            Clinic.business_type == "university_vet",
        )
    )
    clinic = clinic_result.scalar_one_or_none()
    if not clinic:
        raise RuntimeError(
            f"Clinic not found or not university_vet: slug={clinic_slug}"
        )

    if explicit_slot_id:
        slot_uuid = uuid.UUID(explicit_slot_id)
        slot_result = await db.execute(
            select(VetAvailabilitySlot).where(
                VetAvailabilitySlot.id == slot_uuid,
                VetAvailabilitySlot.clinic_id == clinic.id,
                VetAvailabilitySlot.status == "available",
            )
        )
    else:
        slot_result = await db.execute(
            select(VetAvailabilitySlot).where(
                VetAvailabilitySlot.clinic_id == clinic.id,
                VetAvailabilitySlot.status == "available",
            ).order_by(VetAvailabilitySlot.start_at.asc())
        )
    slots = slot_result.scalars().all()
    if not slots:
        raise RuntimeError(
            "No available slot found. Run seed_university_data.py or pass --slot-id."
        )

    slot = None
    if explicit_slot_id:
        candidate = slots[0]
        if await _has_start_time_conflict(
            db=db,
            clinic_id=clinic.id,
            start_time_utc_naive=_to_utc_naive(candidate.start_at),
        ):
            raise RuntimeError(
                "Explicit slot has an existing appointment at same start_time; "
                "pick another slot or run without --slot-id to auto-select a clean slot."
            )
        slot = candidate
    else:
        for candidate in slots:
            if not await _has_start_time_conflict(
                db=db,
                clinic_id=clinic.id,
                start_time_utc_naive=_to_utc_naive(candidate.start_at),
            ):
                slot = candidate
                break
        if slot is None:
            raise RuntimeError(
                "All available slots are blocked by existing appointment start-time conflicts. "
                "Create fresh future slots and rerun."
            )

    email = user_email or f"loadtest-{uuid.uuid4().hex[:10]}@example.com"
    user = User(
        email=email,
        hashed_password="load-test-placeholder",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    return clinic.id, slot.vet_id, slot.id, user.id


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return ordered[f]
    return ordered[f] + (ordered[c] - ordered[f]) * (k - f)


async def _attempt_booking(
    *,
    start_gate: asyncio.Event,
    clinic_id: int,
    vet_id: uuid.UUID,
    slot_id: uuid.UUID,
    user_id: uuid.UUID,
    service_name: str,
) -> AttemptResult:
    await start_gate.wait()
    started = time.perf_counter()
    try:
        async with SessionLocal() as session:
            await book_appointment(
                db=session,
                clinic_id=clinic_id,
                vet_id=vet_id,
                slot_id=slot_id,
                user_id=user_id,
                pet_id=None,
                service_name=service_name,
            )
        return AttemptResult(outcome="success", latency_ms=(time.perf_counter() - started) * 1000)
    except SlotUnavailableError:
        return AttemptResult(outcome="slot_unavailable", latency_ms=(time.perf_counter() - started) * 1000)
    except Exception as e:
        return AttemptResult(
            outcome="error",
            latency_ms=(time.perf_counter() - started) * 1000,
            error_type=type(e).__name__,
            error_message=str(e)[:280],
        )


async def run_load_test(
    *,
    requests: int,
    clinic_slug: str,
    slot_id: str | None,
    user_email: str | None,
    service_name: str,
) -> int:
    if settings.is_production:
        print("Refusing to run load test in production.")
        return 2

    async with SessionLocal() as session:
        clinic_id, vet_id, resolved_slot_id, user_id = await _resolve_target(
            db=session,
            clinic_slug=clinic_slug,
            explicit_slot_id=slot_id,
            user_email=user_email,
        )

    print(
        f"Starting load test: requests={requests}, clinic_id={clinic_id}, "
        f"vet_id={vet_id}, slot_id={resolved_slot_id}"
    )

    start_gate = asyncio.Event()
    tasks = [
        asyncio.create_task(
            _attempt_booking(
                start_gate=start_gate,
                clinic_id=clinic_id,
                vet_id=vet_id,
                slot_id=resolved_slot_id,
                user_id=user_id,
                service_name=service_name,
            )
        )
        for _ in range(requests)
    ]

    start_gate.set()
    results = await asyncio.gather(*tasks)

    outcomes = Counter(r.outcome for r in results)
    latencies = [r.latency_ms for r in results]

    async with SessionLocal() as session:
        slot_result = await session.execute(
            select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == resolved_slot_id)
        )
        slot = slot_result.scalar_one()
        appointment_result = await session.execute(
            select(Appointment.id).where(Appointment.slot_id == resolved_slot_id)
        )
        appointment_ids = appointment_result.scalars().all()

    print("\nLoad test summary")
    print("=" * 72)
    print(f"success:          {outcomes.get('success', 0)}")
    print(f"slot_unavailable: {outcomes.get('slot_unavailable', 0)}")
    print(f"error:            {outcomes.get('error', 0)}")
    print(f"slot.status:      {slot.status}")
    print(f"appointments_on_slot: {len(appointment_ids)}")
    print(f"latency_min_ms:   {min(latencies):.2f}")
    print(f"latency_avg_ms:   {statistics.mean(latencies):.2f}")
    print(f"latency_p50_ms:   {_percentile(latencies, 0.50):.2f}")
    print(f"latency_p95_ms:   {_percentile(latencies, 0.95):.2f}")
    print(f"latency_max_ms:   {max(latencies):.2f}")
    error_types = Counter(r.error_type for r in results if r.error_type)
    if error_types:
        print("error_types:")
        for error_type, count in error_types.most_common():
            print(f"  - {error_type}: {count}")
        sample_messages = []
        for r in results:
            if r.error_message and r.error_message not in sample_messages:
                sample_messages.append(r.error_message)
            if len(sample_messages) >= 3:
                break
        if sample_messages:
            print("error_samples:")
            for msg in sample_messages:
                print(f"  - {msg}")
    print("=" * 72)

    expected_unavailable = requests - 1
    is_pass = (
        outcomes.get("success", 0) == 1
        and outcomes.get("slot_unavailable", 0) == expected_unavailable
        and outcomes.get("error", 0) == 0
        and slot.status == "booked"
        and len(appointment_ids) == 1
    )
    if not is_pass:
        print("RESULT: FAIL")
        return 1

    print("RESULT: PASS")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="University booking load test.")
    parser.add_argument("--requests", type=int, default=50, help="Number of concurrent booking attempts")
    parser.add_argument("--clinic-slug", default=DEFAULT_CLINIC_SLUG, help="Target clinic slug")
    parser.add_argument("--slot-id", default=None, help="Optional explicit slot UUID")
    parser.add_argument("--user-email", default=None, help="Optional user email created for load test")
    parser.add_argument("--service-name", default="Load Test Muayene", help="Appointment service name")
    return parser.parse_args()


async def _main() -> int:
    args = parse_args()
    if args.requests < 2:
        print("--requests must be >= 2")
        return 2
    return await run_load_test(
        requests=args.requests,
        clinic_slug=args.clinic_slug,
        slot_id=args.slot_id,
        user_email=args.user_email,
        service_name=args.service_name,
    )


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
