import difflib
import logging
import uuid
from time import perf_counter

from langchain.tools import tool
from sqlalchemy import select

import database
from context import clinic_context
from database import Vet, VetAvailabilitySlot, find_or_create_guest_user_by_phone
from services.university_booking_service import SlotUnavailableError, book_appointment

logger = logging.getLogger(__name__)


def _ensure_clinic():
    clinic = clinic_context.get()
    if clinic is None:
        raise ValueError("Clinic context is missing")
    return clinic


@tool
async def create_university_appointment(
    vet_name: str,
    slot_id: str,
    owner_name: str,
    owner_phone: str,
    service_name: str | None = None,
) -> dict:
    """Create an appointment in university flow by vet name and slot id."""
    clinic = _ensure_clinic()
    t0 = perf_counter()
    logger.info(
        "University voice tool create_university_appointment start clinic_id=%s vet_name=%s slot_id=%s has_owner_name=%s has_owner_phone=%s service_present=%s",
        clinic.id,
        vet_name,
        slot_id,
        bool(owner_name),
        bool(owner_phone),
        bool(service_name),
    )
    async with database.SessionLocal() as db:
        vet_result = await db.execute(
            select(Vet).where(Vet.clinic_id == int(clinic.id), Vet.is_active == True)
        )
        vets = vet_result.scalars().all()
        if not vets:
            logger.warning(
                "University voice tool create_university_appointment no_vets clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin.",
            }

        names = [vet.full_name for vet in vets]
        close = difflib.get_close_matches(vet_name, names, n=1, cutoff=0.5)
        if close:
            selected = next(v for v in vets if v.full_name == close[0])
        else:
            lowered = vet_name.lower().strip()
            candidates = [vet for vet in vets if lowered in vet.full_name.lower()]
            if not candidates:
                logger.info(
                    "University voice tool create_university_appointment no_vet_match clinic_id=%s vet_name=%s vet_count=%s duration_ms=%.1f",
                    clinic.id,
                    vet_name,
                    len(vets),
                    (perf_counter() - t0) * 1000,
                )
                return {
                    "status": "error",
                    "message": "Eslesen veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin.",
                }
            selected = candidates[0]

        try:
            slot_uuid = uuid.UUID(str(slot_id))
        except ValueError:
            logger.warning(
                "University voice tool create_university_appointment invalid_slot_id clinic_id=%s slot_id=%s duration_ms=%.1f",
                clinic.id,
                slot_id,
                (perf_counter() - t0) * 1000,
            )
            return {"status": "error", "message": "Gecersiz slot_id"}

        slot_result = await db.execute(
            select(VetAvailabilitySlot).where(
                VetAvailabilitySlot.id == slot_uuid,
                VetAvailabilitySlot.clinic_id == int(clinic.id),
                VetAvailabilitySlot.vet_id == selected.id,
            )
        )
        slot = slot_result.scalar_one_or_none()
        if not slot:
            logger.info(
                "University voice tool create_university_appointment slot_not_found clinic_id=%s vet_id=%s slot_id=%s duration_ms=%.1f",
                clinic.id,
                selected.id,
                slot_uuid,
                (perf_counter() - t0) * 1000,
            )
            return {"status": "error", "message": "Slot bulunamadi"}

        user = await find_or_create_guest_user_by_phone(
            db=db,
            phone=owner_phone,
            clinic_id=int(clinic.id),
            name=owner_name,
        )

        try:
            appointment = await book_appointment(
                db=db,
                clinic_id=int(clinic.id),
                vet_id=selected.id,
                slot_id=slot_uuid,
                user_id=user.id,
                pet_id=None,
                service_name=service_name,
            )
        except SlotUnavailableError:
            logger.info(
                "University voice tool create_university_appointment slot_unavailable clinic_id=%s vet_id=%s slot_id=%s duration_ms=%.1f",
                clinic.id,
                selected.id,
                slot_uuid,
                (perf_counter() - t0) * 1000,
            )
            return {"status": "error", "message": "Slot dolu"}

        logger.info(
            "University voice tool create_university_appointment success clinic_id=%s vet_id=%s slot_id=%s appointment_id=%s duration_ms=%.1f",
            clinic.id,
            selected.id,
            slot_uuid,
            appointment.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "success",
            "appointment_id": appointment.id,
            "vet_name": selected.full_name,
            "slot_id": str(slot_uuid),
        }
