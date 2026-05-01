import asyncio
import datetime
import logging
import re
import uuid
from time import perf_counter
from zoneinfo import ZoneInfo

from langchain.tools import tool
from sqlalchemy import or_, select
from sqlalchemy.orm import lazyload

import database
from context import clinic_context, user_call_context
from database import (
    Appointment,
    Clinic,
    User,
    Vet,
    VetAvailabilitySlot,
    find_or_create_guest_user_by_phone,
    find_user_by_phone,
)
from notifications import send_sms
from schemas import ClinicCtx
from services import google_calendar_client
from services.university_booking_service import (
    SlotUnavailableError,
    _book_appointment_in_transaction,
    book_appointment,
)
from services.university_sms_templates import (
    booking_confirmation_sms,
    patient_cancellation_to_vet_sms,
    rebooking_confirmation_sms,
)
from tools.university_vets import (
    _as_utc,
    _clinic_day_bounds_utc,
    _format_voice_date,
    _format_voice_time_range,
    _select_vet_by_name,
)

logger = logging.getLogger(__name__)

DEFAULT_UNIVERSITY_VOICE_SERVICE_NAME = "Muayene"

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


def _clinic_to_ctx(clinic: Clinic) -> ClinicCtx:
    return ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=clinic.working_hours_start.hour,
        working_hours_end=clinic.working_hours_end.hour,
        appointment_duration_minutes=clinic.appointment_duration_minutes,
        slot_minutes=clinic.appointment_duration_minutes,
        phone_number=clinic.phone_number,
        email=clinic.email,
        business_type=clinic.business_type,
    )


def _safe_task(coro, task_name: str) -> None:
    async def _runner():
        try:
            await coro
        except Exception:
            logger.exception("University voice background task failed: %s", task_name)

    asyncio.create_task(_runner())


async def _send_voice_booking_side_effects(
    *,
    clinic_id: int,
    appointment_id: int,
    slot_id: uuid.UUID,
    owner_name: str,
    owner_phone: str,
    vet_name: str,
) -> None:
    logger.info(
        "University voice booking side_effects start clinic_id=%s appointment_id=%s slot_id=%s",
        clinic_id,
        appointment_id,
        slot_id,
    )

    async with database.SessionLocal() as task_db:
        clinic_result = await task_db.execute(select(Clinic).where(Clinic.id == clinic_id))
        clinic = clinic_result.scalar_one_or_none()
        slot_result = await task_db.execute(
            select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
        )
        slot = slot_result.scalar_one_or_none()
        if not clinic or not slot:
            logger.warning(
                "University voice booking side_effects missing_record clinic_id=%s appointment_id=%s slot_id=%s clinic_found=%s slot_found=%s",
                clinic_id,
                appointment_id,
                slot_id,
                bool(clinic),
                bool(slot),
            )
            return

        try:
            event = await google_calendar_client.create_calendar_event(
                clinic=_clinic_to_ctx(clinic),
                summary="Randevu",
                description=f"Sahip: {owner_name} - Tel: {owner_phone}",
                start_date=slot.start_at,
                end_date=slot.end_at,
                patient_name=owner_name,
                vet_name=vet_name,
            )
            event_id = event.get("id")
            appt_result = await task_db.execute(
                select(Appointment).where(Appointment.id == appointment_id)
            )
            appointment = appt_result.unique().scalar_one_or_none()
            if appointment and event_id:
                appointment.google_calendar_event_id = event_id
                await task_db.commit()
                logger.info(
                    "University voice booking calendar_event_created clinic_id=%s appointment_id=%s event_id=%s",
                    clinic_id,
                    appointment_id,
                    event_id,
                )
            elif not event_id:
                logger.warning(
                    "University voice booking calendar_event_missing_id clinic_id=%s appointment_id=%s",
                    clinic_id,
                    appointment_id,
                )
            else:
                logger.warning(
                    "University voice booking appointment_missing_after_calendar clinic_id=%s appointment_id=%s event_id=%s",
                    clinic_id,
                    appointment_id,
                    event_id,
                )
        except Exception:
            logger.exception(
                "University voice booking calendar_sync_failed clinic_id=%s appointment_id=%s slot_id=%s",
                clinic_id,
                appointment_id,
                slot_id,
            )

    try:
        sms_text = booking_confirmation_sms(vet_name=vet_name)
        sms_result = await send_sms(
            owner_phone,
            sms_text,
            fire_and_forget=False,
            event_type="university_voice_booking_confirmation",
        )
        sms_ok = sms_result is True or (
            isinstance(sms_result, dict) and bool(sms_result.get("success"))
        )
        if sms_ok:
            logger.info(
                "University voice booking sms_sent clinic_id=%s appointment_id=%s",
                clinic_id,
                appointment_id,
            )
        else:
            logger.warning(
                "University voice booking sms_not_sent clinic_id=%s appointment_id=%s queued_for_retry=%s http_status=%s error=%s",
                clinic_id,
                appointment_id,
                sms_result.get("queued_for_retry") if isinstance(sms_result, dict) else None,
                sms_result.get("http_status") if isinstance(sms_result, dict) else None,
                sms_result.get("error_message") if isinstance(sms_result, dict) else sms_result,
            )
    except Exception:
        logger.exception(
            "University voice booking sms_failed clinic_id=%s appointment_id=%s",
            clinic_id,
            appointment_id,
        )


async def _send_voice_change_side_effects(
    *,
    clinic_id: int,
    old_appointment_id: int,
    old_calendar_event_id: str | None,
    new_appointment_id: int,
    new_slot_id: uuid.UUID,
    owner_name: str,
    owner_phone: str,
    vet_name: str,
) -> None:
    logger.info(
        "University voice change side_effects start clinic_id=%s old_appointment_id=%s new_appointment_id=%s new_slot_id=%s has_old_calendar_event=%s",
        clinic_id,
        old_appointment_id,
        new_appointment_id,
        new_slot_id,
        bool(old_calendar_event_id),
    )

    async with database.SessionLocal() as task_db:
        clinic_result = await task_db.execute(select(Clinic).where(Clinic.id == clinic_id))
        clinic = clinic_result.scalar_one_or_none()
        slot_result = await task_db.execute(
            select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == new_slot_id)
        )
        new_slot = slot_result.scalar_one_or_none()
        if not clinic or not new_slot:
            logger.warning(
                "University voice change side_effects missing_record clinic_id=%s old_appointment_id=%s new_appointment_id=%s clinic_found=%s slot_found=%s",
                clinic_id,
                old_appointment_id,
                new_appointment_id,
                bool(clinic),
                bool(new_slot),
            )
            return

        try:
            if old_calendar_event_id:
                deleted = await google_calendar_client.cancel_calendar_event_only(
                    _clinic_to_ctx(clinic),
                    old_calendar_event_id,
                )
                logger.info(
                    "University voice change old_calendar_event_cancelled clinic_id=%s old_appointment_id=%s event_id=%s deleted=%s",
                    clinic_id,
                    old_appointment_id,
                    old_calendar_event_id,
                    deleted,
                )

            event = await google_calendar_client.create_calendar_event(
                clinic=_clinic_to_ctx(clinic),
                summary="Randevu",
                description=f"Randevu değişikliği - Sahip: {owner_name} - Tel: {owner_phone}",
                start_date=new_slot.start_at,
                end_date=new_slot.end_at,
                patient_name=owner_name,
                vet_name=vet_name,
            )
            event_id = event.get("id")
            appt_result = await task_db.execute(
                select(Appointment).where(Appointment.id == new_appointment_id)
            )
            new_appointment = appt_result.unique().scalar_one_or_none()
            if new_appointment and event_id:
                new_appointment.google_calendar_event_id = event_id
                await task_db.commit()
                logger.info(
                    "University voice change calendar_event_created clinic_id=%s old_appointment_id=%s new_appointment_id=%s event_id=%s",
                    clinic_id,
                    old_appointment_id,
                    new_appointment_id,
                    event_id,
                )
        except Exception:
            logger.exception(
                "University voice change calendar_sync_failed clinic_id=%s old_appointment_id=%s new_appointment_id=%s",
                clinic_id,
                old_appointment_id,
                new_appointment_id,
            )

    try:
        sms_result = await send_sms(
            owner_phone,
            rebooking_confirmation_sms(),
            fire_and_forget=False,
            event_type="university_voice_rebooking_confirmation",
        )
        sms_ok = sms_result is True or (
            isinstance(sms_result, dict) and bool(sms_result.get("success"))
        )
        if sms_ok:
            logger.info(
                "University voice change sms_sent clinic_id=%s new_appointment_id=%s",
                clinic_id,
                new_appointment_id,
            )
        else:
            logger.warning(
                "University voice change sms_not_sent clinic_id=%s new_appointment_id=%s queued_for_retry=%s http_status=%s error=%s",
                clinic_id,
                new_appointment_id,
                sms_result.get("queued_for_retry") if isinstance(sms_result, dict) else None,
                sms_result.get("http_status") if isinstance(sms_result, dict) else None,
                sms_result.get("error_message") if isinstance(sms_result, dict) else sms_result,
            )
    except Exception:
        logger.exception(
            "University voice change sms_failed clinic_id=%s new_appointment_id=%s",
            clinic_id,
            new_appointment_id,
        )


async def _send_voice_cancellation_side_effects(
    *,
    clinic_id: int,
    appointment_id: int,
    old_calendar_event_id: str | None,
    vet_phone: str | None,
) -> None:
    logger.info(
        "University voice cancellation side_effects start clinic_id=%s appointment_id=%s has_calendar_event=%s has_vet_phone=%s",
        clinic_id,
        appointment_id,
        bool(old_calendar_event_id),
        bool(vet_phone),
    )

    if old_calendar_event_id:
        async with database.SessionLocal() as task_db:
            clinic_result = await task_db.execute(select(Clinic).where(Clinic.id == clinic_id))
            clinic = clinic_result.scalar_one_or_none()
            if not clinic:
                logger.warning(
                    "University voice cancellation side_effects clinic_missing clinic_id=%s appointment_id=%s event_id=%s",
                    clinic_id,
                    appointment_id,
                    old_calendar_event_id,
                )
            else:
                try:
                    deleted = await google_calendar_client.cancel_calendar_event_only(
                        _clinic_to_ctx(clinic),
                        old_calendar_event_id,
                    )
                    logger.info(
                        "University voice cancellation calendar_event_cancelled clinic_id=%s appointment_id=%s event_id=%s deleted=%s",
                        clinic_id,
                        appointment_id,
                        old_calendar_event_id,
                        deleted,
                    )
                except Exception:
                    logger.exception(
                        "University voice cancellation calendar_sync_failed clinic_id=%s appointment_id=%s event_id=%s",
                        clinic_id,
                        appointment_id,
                        old_calendar_event_id,
                    )

    if vet_phone:
        try:
            sms_result = await send_sms(
                vet_phone,
                patient_cancellation_to_vet_sms(),
                fire_and_forget=False,
                event_type="university_voice_patient_cancellation_to_vet",
            )
            sms_ok = sms_result is True or (
                isinstance(sms_result, dict) and bool(sms_result.get("success"))
            )
            if sms_ok:
                logger.info(
                    "University voice cancellation vet_sms_sent clinic_id=%s appointment_id=%s",
                    clinic_id,
                    appointment_id,
                )
            else:
                logger.warning(
                    "University voice cancellation vet_sms_not_sent clinic_id=%s appointment_id=%s queued_for_retry=%s http_status=%s error=%s",
                    clinic_id,
                    appointment_id,
                    sms_result.get("queued_for_retry") if isinstance(sms_result, dict) else None,
                    sms_result.get("http_status") if isinstance(sms_result, dict) else None,
                    sms_result.get("error_message") if isinstance(sms_result, dict) else sms_result,
                )
        except Exception:
            logger.exception(
                "University voice cancellation vet_sms_failed clinic_id=%s appointment_id=%s",
                clinic_id,
                appointment_id,
            )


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
                "University voice tool resolved_slot_by_datetime clinic_id=%s vet_id=%s slot_id=%s appointment_date=%s appointment_time=%s",
                clinic.id,
                selected.id,
                slot.id,
                parsed_date.isoformat(),
                parsed_time.strftime("%H:%M"),
            )
            return slot
    return None


def _appointment_local_start(appointment: Appointment, timezone_name: str) -> datetime.datetime:
    return _as_utc(appointment.start_time).astimezone(ZoneInfo(timezone_name))


def _appointment_local_end(appointment: Appointment, timezone_name: str) -> datetime.datetime:
    return _as_utc(appointment.end_time).astimezone(ZoneInfo(timezone_name))


def _filter_original_appointments(
    appointments: list[Appointment],
    *,
    original_appointment_date: str | None,
    original_appointment_time: str | None,
    timezone_name: str,
) -> list[Appointment]:
    parsed_date = _parse_appointment_date(original_appointment_date, timezone_name)
    parsed_time = _parse_appointment_time(original_appointment_time)
    if not parsed_date and not parsed_time:
        return appointments

    matches: list[Appointment] = []
    for appointment in appointments:
        local_start = _appointment_local_start(appointment, timezone_name)
        if parsed_date and local_start.date() != parsed_date:
            continue
        if parsed_time and (
            local_start.hour != parsed_time.hour or local_start.minute != parsed_time.minute
        ):
            continue
        matches.append(appointment)
    return matches


@tool
async def list_university_appointments(owner_phone: str | None = None) -> dict:
    """
    List the caller's active future university appointments.

    Use this when the caller asks about existing appointments or when a change
    request is ambiguous because the caller may have multiple appointments.
    """
    clinic = _ensure_clinic()
    call_context = user_call_context.get() or {}
    owner_phone = owner_phone or call_context.get("caller_phone")
    t0 = perf_counter()
    logger.info(
        "University voice tool list_university_appointments start clinic_id=%s has_owner_phone=%s",
        clinic.id,
        bool(owner_phone),
    )
    if not owner_phone:
        logger.warning(
            "University voice tool list_university_appointments missing_owner_phone clinic_id=%s duration_ms=%.1f",
            clinic.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "error",
            "message": "Telefon numarasi arama bilgisinden alinamadi. Lutfen tekrar deneyin.",
            "appointments": [],
        }

    async with database.SessionLocal() as db:
        user = await find_user_by_phone(db, owner_phone, int(clinic.id))
        if not user:
            logger.info(
                "University voice tool list_university_appointments user_not_found clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "success",
                "message": "Bu telefon numarasina ait aktif randevu bulunamadi.",
                "appointments": [],
            }

        now_utc_naive = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        appt_result = await db.execute(
            select(Appointment)
            .where(
                Appointment.clinic_id == int(clinic.id),
                Appointment.user_id == user.id,
                Appointment.start_time >= now_utc_naive,
                or_(Appointment.status == "scheduled", Appointment.status.is_(None)),
            )
            .order_by(Appointment.start_time.asc())
        )
        appointments = appt_result.unique().scalars().all()

        vet_ids = {appointment.vet_id for appointment in appointments if appointment.vet_id}
        vet_name_map = {}
        if vet_ids:
            vet_result = await db.execute(select(Vet).where(Vet.id.in_(vet_ids)))
            vets = vet_result.scalars().all()
            vet_name_map = {vet.id: vet.full_name for vet in vets}

    formatted = []
    for appointment in appointments:
        local_start = _appointment_local_start(appointment, clinic.timezone)
        local_end = _appointment_local_end(appointment, clinic.timezone)
        formatted.append(
            {
                "appointment_id": appointment.id,
                "vet_id": str(appointment.vet_id) if appointment.vet_id else None,
                "vet_name": vet_name_map.get(appointment.vet_id),
                "date": local_start.date().isoformat(),
                "time_range": _format_voice_time_range(local_start, local_end),
                "start_time": local_start.strftime("%H:%M"),
                "end_time": local_end.strftime("%H:%M"),
                "spoken_date": _format_voice_date(local_start),
                "spoken_time_range": _format_voice_time_range(local_start, local_end),
                "spoken_summary": (
                    f"{vet_name_map.get(appointment.vet_id) or 'Veteriner'}, "
                    f"{_format_voice_date(local_start)}, "
                    f"{_format_voice_time_range(local_start, local_end)}"
                ),
                "status": appointment.status or "scheduled",
                "service_name": appointment.service_name,
            }
        )

    logger.info(
        "University voice tool list_university_appointments finish clinic_id=%s user_id=%s count=%s duration_ms=%.1f",
        clinic.id,
        user.id,
        len(formatted),
        (perf_counter() - t0) * 1000,
    )
    return {"status": "success", "appointments": formatted}


@tool
async def cancel_university_appointment(
    original_appointment_id: int | None = None,
    original_appointment_date: str | None = None,
    original_appointment_time: str | None = None,
    vet_name: str | None = None,
    owner_phone: str | None = None,
) -> dict:
    """
    Cancel one active future university appointment for the caller.

    If the caller has multiple active appointments, use list_university_appointments
    first and pass original_appointment_id only from that tool result. If no id is
    available, pass the original date/time stated by the caller.
    """
    clinic = _ensure_clinic()
    call_context = user_call_context.get() or {}
    owner_phone = owner_phone or call_context.get("caller_phone")
    t0 = perf_counter()
    logger.info(
        "University voice tool cancel_university_appointment start clinic_id=%s original_appointment_id=%s original_appointment_date=%s original_appointment_time=%s vet_name=%s has_owner_phone=%s",
        clinic.id,
        original_appointment_id,
        original_appointment_date,
        original_appointment_time,
        vet_name,
        bool(owner_phone),
    )
    if not owner_phone:
        logger.warning(
            "University voice tool cancel_university_appointment missing_owner_phone clinic_id=%s duration_ms=%.1f",
            clinic.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "error",
            "message": "Telefon numarasi arama bilgisinden alinamadi. Lutfen tekrar deneyin.",
        }

    async with database.SessionLocal() as db:
        user = await find_user_by_phone(db, owner_phone, int(clinic.id))
        if not user:
            logger.info(
                "University voice tool cancel_university_appointment user_not_found clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Bu telefon numarasina ait aktif randevu bulunamadi.",
            }

        selected_vet_id = None
        selected_vet_name = None
        if vet_name:
            vet_result = await db.execute(
                select(Vet).where(Vet.clinic_id == int(clinic.id), Vet.is_active == True)
            )
            vets = vet_result.scalars().all()
            selected = _select_vet_by_name(vets, vet_name)
            if selected is None:
                logger.info(
                    "University voice tool cancel_university_appointment no_vet_match clinic_id=%s vet_name=%s vet_count=%s duration_ms=%.1f",
                    clinic.id,
                    vet_name,
                    len(vets),
                    (perf_counter() - t0) * 1000,
                )
                return {
                    "status": "error",
                    "message": "Eslesen veteriner bulunamadi. Lutfen iptal etmek istediginiz randevunun tarih ve saatini soyleyin.",
                }
            selected_vet_id = selected.id
            selected_vet_name = selected.full_name

        if db.in_transaction():
            await db.commit()

        now_utc_naive = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        try:
            async with db.begin():
                appt_result = await db.execute(
                    select(Appointment)
                    .options(lazyload("*"))
                    .where(
                        Appointment.clinic_id == int(clinic.id),
                        Appointment.user_id == user.id,
                        Appointment.start_time >= now_utc_naive,
                        or_(Appointment.status == "scheduled", Appointment.status.is_(None)),
                    )
                    .order_by(Appointment.start_time.asc())
                    .with_for_update()
                )
                candidates = appt_result.unique().scalars().all()
                if original_appointment_id is not None:
                    candidates = [
                        appointment
                        for appointment in candidates
                        if appointment.id == original_appointment_id
                    ]
                if selected_vet_id is not None:
                    candidates = [
                        appointment
                        for appointment in candidates
                        if appointment.vet_id == selected_vet_id
                    ]
                candidates = _filter_original_appointments(
                    candidates,
                    original_appointment_date=original_appointment_date,
                    original_appointment_time=original_appointment_time,
                    timezone_name=clinic.timezone,
                )
                if not candidates:
                    logger.info(
                        "University voice tool cancel_university_appointment not_found clinic_id=%s user_id=%s duration_ms=%.1f",
                        clinic.id,
                        user.id,
                        (perf_counter() - t0) * 1000,
                    )
                    return {
                        "status": "error",
                        "message": "Iptal edilecek aktif randevu bulunamadi.",
                    }
                if len(candidates) > 1:
                    vet_ids = {appointment.vet_id for appointment in candidates if appointment.vet_id}
                    vet_name_map = {}
                    if vet_ids:
                        vet_result = await db.execute(select(Vet).where(Vet.id.in_(vet_ids)))
                        vets = vet_result.scalars().all()
                        vet_name_map = {vet.id: vet.full_name for vet in vets}
                    formatted_candidates = []
                    for appointment in candidates[:5]:
                        local_start = _appointment_local_start(appointment, clinic.timezone)
                        local_end = _appointment_local_end(appointment, clinic.timezone)
                        appointment_vet_name = vet_name_map.get(appointment.vet_id) or "Veteriner"
                        formatted_candidates.append(
                            {
                                "appointment_id": appointment.id,
                                "vet_name": appointment_vet_name,
                                "spoken_date": _format_voice_date(local_start),
                                "spoken_time_range": _format_voice_time_range(local_start, local_end),
                                "spoken_summary": (
                                    f"{appointment_vet_name}, "
                                    f"{_format_voice_date(local_start)}, "
                                    f"{_format_voice_time_range(local_start, local_end)}"
                                ),
                            }
                        )
                    logger.info(
                        "University voice tool cancel_university_appointment ambiguous clinic_id=%s user_id=%s candidate_count=%s duration_ms=%.1f",
                        clinic.id,
                        user.id,
                        len(candidates),
                        (perf_counter() - t0) * 1000,
                    )
                    return {
                        "status": "error",
                        "message": "Birden fazla aktif randevu bulundu. Lutfen iptal etmek istediginiz randevunun tarih ve saatini soyleyin.",
                        "appointments": formatted_candidates,
                    }

                appointment = candidates[0]
                old_calendar_event_id = appointment.google_calendar_event_id
                old_slot_id = appointment.slot_id
                local_start = _appointment_local_start(appointment, clinic.timezone)
                local_end = _appointment_local_end(appointment, clinic.timezone)

                vet_full_name = selected_vet_name
                vet_phone = None
                if appointment.vet_id:
                    vet_result = await db.execute(select(Vet).where(Vet.id == appointment.vet_id))
                    vet = vet_result.scalar_one_or_none()
                    if vet:
                        vet_full_name = vet.full_name
                        vet_phone = vet.phone
                        if not vet_phone and vet.user_id:
                            vet_user_result = await db.execute(select(User).where(User.id == vet.user_id))
                            vet_user = vet_user_result.unique().scalar_one_or_none()
                            vet_phone = vet_user.phone_number if vet_user else None

                if old_slot_id:
                    old_slot_result = await db.execute(
                        select(VetAvailabilitySlot)
                        .where(VetAvailabilitySlot.id == old_slot_id)
                        .with_for_update()
                    )
                    old_slot = old_slot_result.scalar_one_or_none()
                    if old_slot:
                        old_slot.status = "available"

                appointment.status = "cancelled_by_patient"
                appointment.cancelled_at = datetime.datetime.now(datetime.timezone.utc)
                appointment.cancelled_by = user.id
                appointment.cancellation_reason = "voice appointment cancellation"
                await db.flush()
        except Exception:
            logger.exception(
                "University voice tool cancel_university_appointment failed clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            raise

        logger.info(
            "University voice tool cancel_university_appointment success clinic_id=%s appointment_id=%s slot_id=%s duration_ms=%.1f",
            clinic.id,
            appointment.id,
            old_slot_id,
            (perf_counter() - t0) * 1000,
        )
        _safe_task(
            _send_voice_cancellation_side_effects(
                clinic_id=int(clinic.id),
                appointment_id=appointment.id,
                old_calendar_event_id=old_calendar_event_id,
                vet_phone=vet_phone,
            ),
            task_name=f"voice_cancellation_side_effects:{appointment.id}",
        )
        return {
            "status": "success",
            "appointment_id": appointment.id,
            "vet_name": vet_full_name,
            "spoken_date": _format_voice_date(local_start),
            "spoken_time_range": _format_voice_time_range(local_start, local_end),
            "spoken_summary": (
                f"{vet_full_name or 'Veteriner'}, "
                f"{_format_voice_date(local_start)}, "
                f"{_format_voice_time_range(local_start, local_end)}"
            ),
        }


@tool
async def change_university_appointment(
    vet_name: str,
    appointment_date: str,
    appointment_time: str,
    original_appointment_id: int | None = None,
    original_appointment_date: str | None = None,
    original_appointment_time: str | None = None,
    owner_phone: str | None = None,
) -> dict:
    """
    Change an existing university appointment for the caller.

    Use this only when the caller asks to move/change/reschedule an already
    booked appointment. It cancels the old appointment and books the new slot.
    """
    clinic = _ensure_clinic()
    call_context = user_call_context.get() or {}
    owner_phone = owner_phone or call_context.get("caller_phone")
    t0 = perf_counter()
    logger.info(
        "University voice tool change_university_appointment start clinic_id=%s vet_name=%s appointment_date=%s appointment_time=%s original_appointment_id=%s original_appointment_date=%s original_appointment_time=%s has_owner_phone=%s",
        clinic.id,
        vet_name,
        appointment_date,
        appointment_time,
        original_appointment_id,
        original_appointment_date,
        original_appointment_time,
        bool(owner_phone),
    )
    if not owner_phone:
        logger.warning(
            "University voice tool change_university_appointment missing_owner_phone clinic_id=%s duration_ms=%.1f",
            clinic.id,
            (perf_counter() - t0) * 1000,
        )
        return {
            "status": "error",
            "message": "Telefon numarasi arama bilgisinden alinamadi. Lutfen tekrar deneyin.",
        }

    async with database.SessionLocal() as db:
        user = await find_user_by_phone(db, owner_phone, int(clinic.id))
        if not user:
            logger.info(
                "University voice tool change_university_appointment user_not_found clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Bu telefon numarasina ait aktif randevu bulunamadi.",
            }

        vet_result = await db.execute(
            select(Vet).where(Vet.clinic_id == int(clinic.id), Vet.is_active == True)
        )
        vets = vet_result.scalars().all()
        selected = _select_vet_by_name(vets, vet_name)
        if selected is None:
            logger.info(
                "University voice tool change_university_appointment no_vet_match clinic_id=%s vet_name=%s vet_count=%s duration_ms=%.1f",
                clinic.id,
                vet_name,
                len(vets),
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Eslesen veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin.",
            }

        new_slot = await _resolve_slot_by_date_time(
            db=db,
            clinic=clinic,
            selected=selected,
            appointment_date=appointment_date,
            appointment_time=appointment_time,
        )
        if not new_slot:
            logger.info(
                "University voice tool change_university_appointment new_slot_not_found clinic_id=%s vet_id=%s appointment_date=%s appointment_time=%s duration_ms=%.1f",
                clinic.id,
                selected.id,
                appointment_date,
                appointment_time,
                (perf_counter() - t0) * 1000,
            )
            return {
                "status": "error",
                "message": "Secilen yeni tarih ve saatte uygun slot bulunamadi. Lutfen listelenen saatlerden birini tekrar secin.",
            }

        if db.in_transaction():
            await db.commit()

        now_utc_naive = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        try:
            async with db.begin():
                appt_result = await db.execute(
                    select(Appointment)
                    .options(lazyload("*"))
                    .where(
                        Appointment.clinic_id == int(clinic.id),
                        Appointment.user_id == user.id,
                        Appointment.start_time >= now_utc_naive,
                        or_(Appointment.status == "scheduled", Appointment.status.is_(None)),
                    )
                    .order_by(Appointment.start_time.asc())
                    .with_for_update()
                )
                candidates = appt_result.unique().scalars().all()
                if original_appointment_id is not None:
                    candidates = [
                        appointment
                        for appointment in candidates
                        if appointment.id == original_appointment_id
                    ]
                candidates = _filter_original_appointments(
                    candidates,
                    original_appointment_date=original_appointment_date,
                    original_appointment_time=original_appointment_time,
                    timezone_name=clinic.timezone,
                )
                if not candidates:
                    return {
                        "status": "error",
                        "message": "Degistirilecek aktif randevu bulunamadi.",
                    }
                if len(candidates) > 1:
                    logger.info(
                        "University voice tool change_university_appointment ambiguous_original clinic_id=%s user_id=%s new_vet_id=%s candidate_count=%s duration_ms=%.1f",
                        clinic.id,
                        user.id,
                        selected.id,
                        len(candidates),
                        (perf_counter() - t0) * 1000,
                    )
                    return {
                        "status": "error",
                        "message": "Birden fazla aktif randevu bulundu. Lutfen degistirmek istediginiz mevcut randevunun tarih ve saatini soyleyin.",
                    }

                original = candidates[0]
                if original.slot_id == new_slot.id:
                    return {
                        "status": "error",
                        "message": "Randevunuz zaten bu tarih ve saatte gorunuyor.",
                    }

                old_slot_result = await db.execute(
                    select(VetAvailabilitySlot)
                    .where(VetAvailabilitySlot.id == original.slot_id)
                    .with_for_update()
                )
                old_slot = old_slot_result.scalar_one_or_none()

                new_appointment = await _book_appointment_in_transaction(
                    db=db,
                    clinic_id=int(clinic.id),
                    vet_id=selected.id,
                    slot_id=new_slot.id,
                    user_id=user.id,
                    pet_id=original.pet_id,
                    service_name=original.service_name or DEFAULT_UNIVERSITY_VOICE_SERVICE_NAME,
                )

                original.status = "cancelled_by_patient"
                original.cancelled_at = datetime.datetime.now(datetime.timezone.utc)
                original.cancelled_by = user.id
                original.cancellation_reason = "voice appointment change"
                if old_slot:
                    old_slot.status = "available"

                await db.flush()
        except SlotUnavailableError:
            logger.info(
                "University voice tool change_university_appointment new_slot_unavailable clinic_id=%s vet_id=%s slot_id=%s duration_ms=%.1f",
                clinic.id,
                selected.id,
                new_slot.id,
                (perf_counter() - t0) * 1000,
            )
            return {"status": "error", "message": "Secilen yeni saat dolu"}

        logger.info(
            "University voice tool change_university_appointment success clinic_id=%s vet_id=%s old_appointment_id=%s old_slot_id=%s new_appointment_id=%s new_slot_id=%s duration_ms=%.1f",
            clinic.id,
            selected.id,
            original.id,
            original.slot_id,
            new_appointment.id,
            new_slot.id,
            (perf_counter() - t0) * 1000,
        )
        _safe_task(
            _send_voice_change_side_effects(
                clinic_id=int(clinic.id),
                old_appointment_id=original.id,
                old_calendar_event_id=original.google_calendar_event_id,
                new_appointment_id=new_appointment.id,
                new_slot_id=new_slot.id,
                owner_name=user.full_name or "Hasta",
                owner_phone=owner_phone,
                vet_name=selected.full_name,
            ),
            task_name=f"voice_change_side_effects:{original.id}:{new_appointment.id}",
        )
        return {
            "status": "success",
            "old_appointment_id": original.id,
            "new_appointment_id": new_appointment.id,
            "vet_name": selected.full_name,
            "slot_id": str(new_slot.id),
        }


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
    requested_service_name = service_name
    service_name = service_name.strip() if isinstance(service_name, str) else service_name
    service_name = service_name or DEFAULT_UNIVERSITY_VOICE_SERVICE_NAME
    t0 = perf_counter()
    logger.info(
        "University voice tool create_university_appointment start clinic_id=%s vet_name=%s slot_id=%s appointment_date=%s appointment_time=%s has_owner_name=%s has_owner_phone=%s service_present=%s effective_service_name=%s",
        clinic.id,
        vet_name,
        slot_id or "missing",
        appointment_date,
        appointment_time,
        bool(owner_name),
        bool(owner_phone),
        bool(requested_service_name),
        service_name,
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
            "University voice tool create_university_appointment success clinic_id=%s vet_id=%s slot_id=%s appointment_id=%s service_name=%s duration_ms=%.1f",
            clinic.id,
            selected.id,
            slot_uuid,
            appointment.id,
            service_name,
            (perf_counter() - t0) * 1000,
        )
        _safe_task(
            _send_voice_booking_side_effects(
                clinic_id=int(clinic.id),
                appointment_id=appointment.id,
                slot_id=slot_uuid,
                owner_name=owner_name,
                owner_phone=owner_phone,
                vet_name=selected.full_name,
            ),
            task_name=f"voice_booking_side_effects:{appointment.id}",
        )
        logger.info(
            "University voice booking side_effects scheduled clinic_id=%s appointment_id=%s slot_id=%s",
            clinic.id,
            appointment.id,
            slot_uuid,
        )
        return {
            "status": "success",
            "appointment_id": appointment.id,
            "vet_name": selected.full_name,
            "slot_id": str(slot_uuid),
        }
