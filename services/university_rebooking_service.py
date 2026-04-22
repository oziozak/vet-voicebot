import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database import Appointment, RebookingToken
from services.token_utils import InvalidTokenError, verify_rebooking_token
from services.university_booking_service import (
    SlotUnavailableError,
    _book_appointment_in_transaction,
)


class UniversityRebookingError(Exception):
    """Base exception for university rebooking flow."""


class RebookingTokenNotFoundError(UniversityRebookingError):
    """Raised when rebooking token row does not exist."""


class RebookingTokenExpiredError(UniversityRebookingError):
    """Raised when token is expired."""


class RebookingTokenUsedError(UniversityRebookingError):
    """Raised when token is already consumed."""


def _as_utc(dt_value: datetime.datetime) -> datetime.datetime:
    if dt_value.tzinfo is None:
        return dt_value.replace(tzinfo=datetime.timezone.utc)
    return dt_value.astimezone(datetime.timezone.utc)


def _now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _validate_locked_rebooking_token(token: RebookingToken, claims: dict) -> None:
    now_utc = _now_utc()
    if token.used_at is not None:
        raise RebookingTokenUsedError("Token already used or replayed")
    if _as_utc(token.expires_at) <= now_utc:
        raise RebookingTokenExpiredError("Token expired")

    clinic_id_claim = claims.get("clinic_id")
    appointment_id_claim = claims.get("appointment_id")
    if clinic_id_claim is None or appointment_id_claim is None:
        raise InvalidTokenError("Token missing required claims")

    if token.clinic_id != int(clinic_id_claim):
        raise InvalidTokenError("Clinic mismatch")
    if token.appointment_id != int(appointment_id_claim):
        raise InvalidTokenError("Appointment mismatch")
    if str(token.patient_user_id) != str(claims.get("sub")):
        raise InvalidTokenError("User mismatch")


async def rebook_with_token(
    db: AsyncSession,
    signed_token: str,
    new_vet_id: uuid.UUID,
    new_slot_id: uuid.UUID,
) -> Appointment:
    """
    Verify signed token first, then atomically consume token and create booking.
    """
    # JWT exp is ignored here; DB expires_at on the locked token row is the
    # authoritative expiry check to keep validation and booking consistent.
    claims = verify_rebooking_token(signed_token, allow_expired=True)
    jti = claims.get("jti")
    if not jti:
        raise InvalidTokenError("Token missing jti")

    async with db.begin():
        token_result = await db.execute(
            select(RebookingToken)
            .where(RebookingToken.jti == jti)
            .with_for_update()
        )
        token = token_result.scalar_one_or_none()
        if not token:
            raise RebookingTokenNotFoundError("Token row not found")

        _validate_locked_rebooking_token(token, claims)

        original_result = await db.execute(
            select(Appointment).where(Appointment.id == token.appointment_id)
        )
        original_appt = original_result.unique().scalar_one_or_none()
        if not original_appt:
            raise RebookingTokenNotFoundError("Original appointment not found")

        try:
            new_appt = await _book_appointment_in_transaction(
                db=db,
                clinic_id=token.clinic_id,
                vet_id=new_vet_id,
                slot_id=new_slot_id,
                user_id=token.patient_user_id,
                pet_id=original_appt.pet_id,
                service_name=original_appt.service_name,
            )
        except IntegrityError as e:
            raise SlotUnavailableError(new_slot_id) from e

        token.used_at = _now_utc()
        await db.flush()
        return new_appt
