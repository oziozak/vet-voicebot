import datetime
import logging
import re
import uuid
from time import perf_counter
from zoneinfo import ZoneInfo

from langchain.tools import tool
from sqlalchemy import select

import database
from context import clinic_context, user_call_context
from database import Vet, VetAvailabilitySlot, find_or_create_guest_user_by_phone
from services.university_booking_service import SlotUnavailableError, book_appointment
from tools.university_vets import _as_utc, _clinic_day_bounds_utc, _select_vet_by_name

logger = logging.getLogger(__name__)

_TURKISH_MONTHS = {
    "ocak": 1,
    "subat": 2,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayis": 5,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "agustos": 8,
    "ağustos": 8,
    "eylul": 9,
    "eylül": 9,
    "ekim": 10,
    "kasim": 11,
    "kasım": 11,
    "aralik": 12,
    "aralık": 12,
}

_TURKISH_HOURS = {
    "bir": 1,
    "iki": 2,
    "uc": 3,
    "üç": 3,
    "dort": 4,
    "dört": 4,
    "bes": 5,
    "beş": 5,
    "alti": 6,
    "altı": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
    "on": 10,
    "on bir": 11,
    "onbir": 11,
    "on iki": 12,
    "oniki": 12,
    "oglen": 12,
    "öğlen": 12,
    "ogle": 12,
    "ögle": 12,
    "öğle": 12,
    "on uc": 13,
    "on üç": 13,
    "onuc": 13,
    "onüç": 13,
    "on dort": 14,
    "on dört": 14,
    "ondort": 14,
    "ondört": 14,
    "on bes": 15,
    "on beş": 15,
    "onbes": 15,
    "onbeş": 15,
    "on alti": 16,
    "on altı": 16,
    "onalti": 16,
    "onaltı": 16,
    "on yedi": 17,
    "onyedi": 17,
    "on sekiz": 18,
    "onsekiz": 18,
}


def _ensure_clinic():
    clinic = clinic_context.get()
    if clinic is None:
        raise ValueError("Clinic context is missing")
    return clinic


def _parse_appointment_date(value: str | None, timezone_name: str) -> datetime.date | None:
    if not value:
        return None
    raw = value.strip()
    try:
        return datetime.date.fromisoformat(raw[:10])
    except ValueError:
        pass

    lowered = raw.casefold()
    match = re.search(r"(\d{1,2})\s+([a-zA-ZçğıöşüÇĞİÖŞÜ]+)(?:\s+(\d{4}))?", lowered)
    if not match:
        return None

    day = int(match.group(1))
    month = _TURKISH_MONTHS.get(match.group(2))
    if not month:
        return None

    clinic_today = datetime.datetime.now(ZoneInfo(timezone_name)).date()
    year = int(match.group(3)) if match.group(3) else clinic_today.year
    try:
        parsed = datetime.date(year, month, day)
    except ValueError:
        return None
    if not match.group(3) and parsed < clinic_today:
        parsed = datetime.date(year + 1, month, day)
    return parsed


def _parse_appointment_time(value: str | None) -> datetime.time | None:
    if not value:
        return None
    raw = value.strip().casefold().replace(".", ":")
    match = re.search(r"(\d{1,2})(?::(\d{2}))?", raw)
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or "0")
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return datetime.time(hour, minute)

    compact = re.sub(r"\s+", " ", raw)
    for phrase, hour in sorted(_TURKISH_HOURS.items(), key=lambda item: len(item[0]), reverse=True):
        if phrase in compact:
            return datetime.time(hour, 0)
    return None


async def _resolve_slot_by_date_time(
    *,
    db,
    clinic,
    selected: Vet,
    appointment_date: str | None,
    appointment_time: str | None,
) -> VetAvailabilitySlot | None:
    parsed_date = _parse_appointment_date(appointment_date, clinic.timezone)
    parsed_time = _parse_appointment_time(appointment_time)
    if not parsed_date or not parsed_time:
        return None

    start, end = _clinic_day_bounds_utc(parsed_date, clinic.timezone)
    slot_result = await db.execute(
        select(VetAvailabilitySlot)
        .where(
            VetAvailabilitySlot.clinic_id == int(clinic.id),
            VetAvailabilitySlot.vet_id == selected.id,
            VetAvailabilitySlot.status == "available",
            VetAvailabilitySlot.start_at >= datetime.datetime.now(datetime.timezone.utc),
            VetAvailabilitySlot.start_at >= start,
            VetAvailabilitySlot.start_at < end,
        )
        .order_by(VetAvailabilitySlot.start_at.asc())
    )
    slots = slot_result.scalars().all()
    clinic_tz = ZoneInfo(clinic.timezone)
    for slot in slots:
        local_start = _as_utc(slot.start_at).astimezone(clinic_tz)
        if local_start.hour == parsed_time.hour and local_start.minute == parsed_time.minute:
            logger.info(
                "University voice tool create_university_appointment resolved_slot_by_datetime clinic_id=%s vet_id=%s slot_id=%s appointment_date=%s appointment_time=%s",
                clinic.id,
                selected.id,
                slot.id,
                parsed_date.isoformat(),
                parsed_time.strftime("%H:%M"),
            )
            return slot
    return None


@tool
async def create_university_appointment(
    vet_name: str,
    owner_name: str | None = None,
    slot_id: str | None = None,
    appointment_date: str | None = None,
    appointment_time: str | None = None,
    owner_phone: str | None = None,
    service_name: str | None = None,
) -> dict:
    """
    Create an appointment in university flow.

    Use either slot_id or appointment_date (YYYY-MM-DD) + appointment_time (HH:MM).
    owner_phone may be omitted during voice calls; it is read from call context.
    """
    clinic = _ensure_clinic()
    call_context = user_call_context.get() or {}
    owner_phone = owner_phone or call_context.get("caller_phone")
    owner_name = owner_name or call_context.get("owner_name")
    t0 = perf_counter()
    logger.info(
        "University voice tool create_university_appointment start clinic_id=%s vet_name=%s slot_id=%s appointment_date=%s appointment_time=%s has_owner_name=%s has_owner_phone=%s service_present=%s",
        clinic.id,
        vet_name,
        slot_id or "missing",
        appointment_date,
        appointment_time,
        bool(owner_name),
        bool(owner_phone),
        bool(service_name),
    )
    if not owner_phone:
        logger.warning(
            "University voice tool create_university_appointment missing_owner_phone clinic_id=%s duration_ms=%.1f",
            clinic.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "error",
            "message": "Telefon numarasi arama bilgisinden alinamadi. Lutfen tekrar deneyin.",
        }
    if not owner_name:
        logger.info(
            "University voice tool create_university_appointment missing_owner_name clinic_id=%s duration_ms=%.1f",
            clinic.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "error",
            "message": "Ad soyad bilgisi eksik. Lutfen sadece ad soyad isteyin; telefon numarasi zaten sistemde var.",
        }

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

        selected = _select_vet_by_name(vets, vet_name)
        if selected is None:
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

        slot = None
        slot_uuid = None
        if slot_id:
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
        else:
            slot = await _resolve_slot_by_date_time(
                db=db,
                clinic=clinic,
                selected=selected,
                appointment_date=appointment_date,
                appointment_time=appointment_time,
            )
            slot_uuid = slot.id if slot else None

        if not slot:
            logger.info(
                "University voice tool create_university_appointment slot_not_found clinic_id=%s vet_id=%s slot_id=%s appointment_date=%s appointment_time=%s duration_ms=%.1f",
                clinic.id,
                selected.id,
                slot_uuid or "missing",
                appointment_date,
                appointment_time,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Secilen tarih ve saatte uygun slot bulunamadi. Lutfen listelenen saatlerden birini tekrar secin.",
            }

        user = await find_or_create_guest_user_by_phone(
            db=db,
            phone=owner_phone,
            clinic_id=int(clinic.id),
            name=owner_name,
        )
        if db.in_transaction():
            # User lookup can leave an implicit read transaction open. The booking
            # service starts its own row-locking transaction, so close this boundary.
            await db.commit()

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
