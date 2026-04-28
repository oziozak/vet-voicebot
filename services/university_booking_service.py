import datetime
import logging
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database import Appointment, VetAvailabilitySlot

logger = logging.getLogger(__name__)


class UniversityBookingError(Exception):
    """Base exception for university booking flow."""


class SlotUnavailableError(UniversityBookingError):
    """Raised when the selected slot is not available anymore."""

    def __init__(self, slot_id: uuid.UUID):
        super().__init__(f"Slot is unavailable: {slot_id}")
        self.slot_id = slot_id


class SlotMismatchError(UniversityBookingError):
    """Raised when slot does not belong to expected clinic/vet."""


def to_utc_naive(dt_value: datetime.datetime) -> datetime.datetime:
    """
    Normalize datetime to UTC-naive for legacy Appointment.start_time/end_time columns.
    """
    if dt_value.tzinfo is None:
        return dt_value
    return dt_value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def to_clinic_timezone(dt_value: datetime.datetime, clinic_tz: str) -> datetime.datetime:
    """
    Convert datetime value to clinic timezone for response formatting.
    """
    if dt_value.tzinfo is None:
        dt_value = dt_value.replace(tzinfo=datetime.timezone.utc)
    return dt_value.astimezone(ZoneInfo(clinic_tz))


def as_utc(dt_value: datetime.datetime) -> datetime.datetime:
    if dt_value.tzinfo is None:
        return dt_value.replace(tzinfo=datetime.timezone.utc)
    return dt_value.astimezone(datetime.timezone.utc)


async def _book_appointment_in_transaction(
    *,
    db: AsyncSession,
    clinic_id: int,
    vet_id: uuid.UUID,
    slot_id: uuid.UUID,
    user_id: uuid.UUID,
    pet_id: int | None,
    service_name: str | None,
) -> Appointment:
    """
    Execute booking logic inside an existing transaction.
    """
    slot_result = await db.execute(
        select(VetAvailabilitySlot)
        .where(VetAvailabilitySlot.id == slot_id)
        .with_for_update()
    )
    slot = slot_result.scalar_one_or_none()

    if not slot or slot.status != "available":
        raise SlotUnavailableError(slot_id)
    if slot.vet_id != vet_id or slot.clinic_id != clinic_id:
        raise SlotMismatchError("Slot does not match clinic/vet")
    if as_utc(slot.start_at) <= datetime.datetime.now(datetime.timezone.utc):
        raise SlotUnavailableError(slot_id)

    appointment = Appointment(
        # Calendar event is created asynchronously after DB booking succeeds.
        google_calendar_event_id=None,
        clinic_id=clinic_id,
        user_id=user_id,
        pet_id=pet_id,
        service_name=service_name,
        start_time=to_utc_naive(slot.start_at),
        end_time=to_utc_naive(slot.end_at),
        created_by_user_id=user_id,
        vet_id=vet_id,
        slot_id=slot_id,
        status="scheduled",
    )
    db.add(appointment)

    slot.status = "booked"
    await db.flush()
    return appointment


async def book_appointment(
    db: AsyncSession,
    clinic_id: int,
    vet_id: uuid.UUID,
    slot_id: uuid.UUID,
    user_id: uuid.UUID,
    pet_id: int | None,
    service_name: str | None,
) -> Appointment:
    """
    Atomic booking transaction with row-level slot lock.
    """
    try:
        async with db.begin():
            return await _book_appointment_in_transaction(
                db=db,
                clinic_id=clinic_id,
                vet_id=vet_id,
                slot_id=slot_id,
                user_id=user_id,
                pet_id=pet_id,
                service_name=service_name,
            )
    except IntegrityError as e:
        # Partial unique indexes may reject double-booking races.
        logger.error("Booking IntegrityError for slot %s: %s", slot_id, e.orig)
        raise SlotUnavailableError(slot_id) from e
