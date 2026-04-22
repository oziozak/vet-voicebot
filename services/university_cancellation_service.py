import datetime
import uuid
from urllib.parse import quote_plus

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from database import Appointment, RebookingToken, Vet, VetAvailabilitySlot
from services.token_utils import sign_rebooking_token
from settings import settings


class UniversityCancellationError(Exception):
    """Base exception for university cancellation flow."""


class AppointmentNotFoundError(UniversityCancellationError):
    def __init__(self, appointment_id: int):
        super().__init__(f"Appointment not found: {appointment_id}")
        self.appointment_id = appointment_id


class SlotNotFoundError(UniversityCancellationError):
    def __init__(self, slot_id: uuid.UUID | None):
        super().__init__(f"Slot not found: {slot_id}")
        self.slot_id = slot_id


class VetOwnershipError(UniversityCancellationError):
    """Raised when vet user does not own the appointment."""


class PatientOwnershipError(UniversityCancellationError):
    """Raised when patient user does not own the appointment."""


class AppointmentAlreadyCancelledError(UniversityCancellationError):
    """Raised when appointment is already cancelled."""


def _now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _build_rebooking_url(signed_token: str) -> str:
    base_url = settings.UNIVERSITY_WEB_URL.rstrip("/")
    encoded = quote_plus(signed_token)
    return f"{base_url}/rebook?token={encoded}"


async def _lock_appointment(db: AsyncSession, appointment_id: int) -> Appointment:
    appt_result = await db.execute(
        select(Appointment)
        .options(lazyload("*"))
        .where(Appointment.id == appointment_id)
        .with_for_update()
    )
    appt = appt_result.unique().scalar_one_or_none()
    if not appt:
        raise AppointmentNotFoundError(appointment_id)
    if appt.status not in {"scheduled", None}:
        raise AppointmentAlreadyCancelledError(
            f"Appointment status is not cancellable: {appointment_id} ({appt.status})"
        )
    return appt


async def _lock_slot(db: AsyncSession, slot_id: uuid.UUID | None) -> VetAvailabilitySlot:
    if not slot_id:
        raise SlotNotFoundError(slot_id)
    slot_result = await db.execute(
        select(VetAvailabilitySlot)
        .where(VetAvailabilitySlot.id == slot_id)
        .with_for_update()
    )
    slot = slot_result.scalar_one_or_none()
    if not slot:
        raise SlotNotFoundError(slot_id)
    return slot


async def cancel_by_vet(
    db: AsyncSession,
    appointment_id: int,
    vet_user_id: uuid.UUID,
    reason: str | None,
) -> tuple[RebookingToken, str, str]:
    """
    Cancel by vet, free slot, generate signed rebooking token + URL.
    """
    async with db.begin():
        appt = await _lock_appointment(db, appointment_id)

        vet_result = await db.execute(select(Vet).where(Vet.user_id == vet_user_id))
        vet = vet_result.scalar_one_or_none()
        if not vet:
            raise VetOwnershipError("No vet record linked to this user account")
        if appt.vet_id != vet.id:
            raise VetOwnershipError("Vet does not own this appointment")

        appt.status = "cancelled_by_vet"
        appt.cancelled_at = _now_utc()
        appt.cancelled_by = vet_user_id
        appt.cancellation_reason = reason

        slot = await _lock_slot(db, appt.slot_id)
        slot.status = "available"

        jti = str(uuid.uuid4())
        expires_at = _now_utc() + datetime.timedelta(hours=72)
        token = RebookingToken(
            id=uuid.uuid4(),
            jti=jti,
            clinic_id=appt.clinic_id,
            appointment_id=appt.id,
            patient_user_id=appt.user_id,
            preferred_vet_id=appt.vet_id,
            expires_at=expires_at,
            used_at=None,
        )
        db.add(token)

        signed_token = sign_rebooking_token(
            jti=jti,
            patient_user_id=str(appt.user_id),
            clinic_id=appt.clinic_id,
            appointment_id=appt.id,
            expires_hours=72,
        )
        rebooking_url = _build_rebooking_url(signed_token)
        await db.flush()
        return token, signed_token, rebooking_url


async def cancel_by_patient(
    db: AsyncSession,
    appointment_id: int,
    patient_user_id: uuid.UUID,
) -> Appointment:
    """
    Cancel by patient and free slot in a single transaction.
    """
    async with db.begin():
        appt = await _lock_appointment(db, appointment_id)
        if appt.user_id != patient_user_id:
            raise PatientOwnershipError("Patient does not own this appointment")

        appt.status = "cancelled_by_patient"
        appt.cancelled_at = _now_utc()
        appt.cancelled_by = patient_user_id

        slot = await _lock_slot(db, appt.slot_id)
        slot.status = "available"

        await db.flush()
        return appt
