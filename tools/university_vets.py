import datetime
import difflib
import logging
import re
import unicodedata
from time import perf_counter
from zoneinfo import ZoneInfo

from langchain.tools import tool
from sqlalchemy import select

import database
from context import clinic_context
from database import Vet, VetAvailabilitySlot

logger = logging.getLogger(__name__)

_VET_NAME_STOPWORDS = {
    "dr",
    "doktor",
    "hoca",
    "hocam",
    "prof",
    "profesor",
    "profesör",
    "doc",
    "docent",
    "doç",
    "doçent",
    "veteriner",
    "vet",
    "hekim",
}
_MAX_VOICE_SLOT_RESULTS = 8
_TR_WEEKDAYS = [
    "Pazartesi",
    "Salı",
    "Çarşamba",
    "Perşembe",
    "Cuma",
    "Cumartesi",
    "Pazar",
]
_TR_MONTHS = [
    "",
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]


def _ensure_clinic():
    clinic = clinic_context.get()
    if clinic is None:
        raise ValueError("Clinic context is missing")
    return clinic


def _normalize_name_for_match(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.casefold().replace("ı", "i")
    tokens = re.findall(r"[a-z0-9]+", normalized)
    return " ".join(token for token in tokens if token not in _VET_NAME_STOPWORDS)


def _name_tokens(value: str) -> list[str]:
    return [token for token in _normalize_name_for_match(value).split() if token]


def _as_utc(dt_value: datetime.datetime) -> datetime.datetime:
    if dt_value.tzinfo is None:
        return dt_value.replace(tzinfo=datetime.timezone.utc)
    return dt_value.astimezone(datetime.timezone.utc)


def _clinic_day_bounds_utc(day: datetime.date, timezone_name: str) -> tuple[datetime.datetime, datetime.datetime]:
    clinic_tz = ZoneInfo(timezone_name)
    start_local = datetime.datetime.combine(day, datetime.time.min, tzinfo=clinic_tz)
    end_local = start_local + datetime.timedelta(days=1)
    return (
        start_local.astimezone(datetime.timezone.utc),
        end_local.astimezone(datetime.timezone.utc),
    )


def _format_voice_date(dt_value: datetime.datetime) -> str:
    return f"{dt_value.day} {_TR_MONTHS[dt_value.month]} {_TR_WEEKDAYS[dt_value.weekday()]}"


def _format_voice_time(dt_value: datetime.datetime) -> str:
    return dt_value.strftime("%H:%M")


def _format_voice_time_range(start_at: datetime.datetime, end_at: datetime.datetime) -> str:
    return f"{_format_voice_time(start_at)} ile {_format_voice_time(end_at)} arası"


def _select_vet_by_name(vets: list[Vet], requested_name: str) -> Vet | None:
    normalized_requested = _normalize_name_for_match(requested_name)
    if not normalized_requested:
        return None
    requested_tokens = normalized_requested.split()

    normalized_by_name = {
        vet.full_name: _normalize_name_for_match(vet.full_name)
        for vet in vets
    }
    tokens_by_name = {
        vet.full_name: _name_tokens(vet.full_name)
        for vet in vets
    }
    for vet in vets:
        normalized = normalized_by_name[vet.full_name]
        vet_tokens = tokens_by_name[vet.full_name]
        if normalized_requested == normalized:
            return vet
        if len(requested_tokens) == 1 and requested_tokens[0] in vet_tokens:
            return vet
        if len(requested_tokens) >= 2 and all(token in vet_tokens for token in requested_tokens):
            return vet

    # For full-name requests, do not let a surname-only overlap pick a different
    # doctor. Require at least the first requested name token to align.
    candidate_names = []
    for vet in vets:
        vet_tokens = tokens_by_name[vet.full_name]
        if not vet_tokens:
            continue
        if len(requested_tokens) == 1:
            candidate_names.append(normalized_by_name[vet.full_name])
        elif requested_tokens[0] == vet_tokens[0]:
            candidate_names.append(normalized_by_name[vet.full_name])

    close = difflib.get_close_matches(normalized_requested, candidate_names, n=1, cutoff=0.72)
    if not close:
        return None
    matched_normalized = close[0]
    return next(vet for vet in vets if normalized_by_name[vet.full_name] == matched_normalized)


@tool
async def list_vets(specialty: str | None = None) -> list[dict]:
    """List active public vets. Optionally filter by specialty."""
    clinic = _ensure_clinic()
    t0 = perf_counter()
    logger.info(
        "University voice tool list_vets start clinic_id=%s specialty_present=%s",
        clinic.id,
        bool(specialty),
    )
    async with database.SessionLocal() as db:
        query = select(Vet).where(
            Vet.clinic_id == int(clinic.id),
            Vet.is_active == True,
            Vet.is_public == True,
        )
        if specialty:
            query = query.where(Vet.specialty.ilike(f"%{specialty}%"))
        query = query.order_by(Vet.full_name.asc())
        result = await db.execute(query)
        vets = result.scalars().all()
    response = [
        {"name": vet.full_name, "title": vet.title, "specialty": vet.specialty}
        for vet in vets
    ]
    logger.info(
        "University voice tool list_vets finish clinic_id=%s count=%s duration_ms=%.1f",
        clinic.id,
        len(response),
        (perf_counter() - t0) * 1000,
    )
    return response


@tool
async def list_vet_slots(vet_name: str, date: str | None = None) -> list[dict]:
    """Find a vet by fuzzy name and list their available slots."""
    clinic = _ensure_clinic()
    t0 = perf_counter()
    logger.info(
        "University voice tool list_vet_slots start clinic_id=%s vet_name=%s date=%s",
        clinic.id,
        vet_name,
        date,
    )
    async with database.SessionLocal() as db:
        vet_result = await db.execute(
            select(Vet).where(
                Vet.clinic_id == int(clinic.id),
                Vet.is_active == True,
                Vet.is_public == True,
            )
        )
        vets = vet_result.scalars().all()
        if not vets:
            logger.warning(
                "University voice tool list_vet_slots no_vets clinic_id=%s duration_ms=%.1f",
                clinic.id,
                (perf_counter() - t0) * 1000,
            )
            return [{"message": "Veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin."}]

        selected = _select_vet_by_name(vets, vet_name)
        if selected is None:
            logger.info(
                "University voice tool list_vet_slots no_match clinic_id=%s vet_name=%s vet_count=%s duration_ms=%.1f",
                clinic.id,
                vet_name,
                len(vets),
                (perf_counter() - t0) * 1000,
            )
            return [{"message": "Eslesen veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin."}]

        query = select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.clinic_id == int(clinic.id),
            VetAvailabilitySlot.vet_id == selected.id,
            VetAvailabilitySlot.status == "available",
            VetAvailabilitySlot.start_at >= datetime.datetime.now(datetime.timezone.utc),
        )
        if date:
            day = datetime.date.fromisoformat(date)
            start, end = _clinic_day_bounds_utc(day, clinic.timezone)
            query = query.where(
                VetAvailabilitySlot.start_at >= start,
                VetAvailabilitySlot.start_at < end,
            )

        slot_result = await db.execute(query.order_by(VetAvailabilitySlot.start_at.asc()))
        slots = slot_result.scalars().all()

    formatted = []
    for slot in slots[:_MAX_VOICE_SLOT_RESULTS]:
        clinic_tz = ZoneInfo(clinic.timezone)
        start_at = _as_utc(slot.start_at).astimezone(clinic_tz)
        end_at = _as_utc(slot.end_at).astimezone(clinic_tz)
        formatted.append(
            {
                "vet_name": selected.full_name,
                "vet_title": selected.title,
                "vet_specialty": selected.specialty,
                "slot_id": str(slot.id),
                "date": start_at.date().isoformat(),
                "time_range": _format_voice_time_range(start_at, end_at),
                "spoken_date": _format_voice_date(start_at),
                "spoken_time_range": _format_voice_time_range(start_at, end_at),
                "spoken_summary": (
                    f"{selected.full_name}, {_format_voice_date(start_at)}, "
                    f"{_format_voice_time_range(start_at, end_at)}"
                ),
            }
        )
    logger.info(
        "University voice tool list_vet_slots finish clinic_id=%s vet_id=%s matched_vet_name=%s slot_count=%s returned_slot_count=%s date=%s duration_ms=%.1f",
        clinic.id,
        selected.id,
        selected.full_name,
        len(slots),
        len(formatted),
        date,
        (perf_counter() - t0) * 1000,
    )
    return formatted
