import datetime
import difflib
import uuid

from langchain.tools import tool
from sqlalchemy import select

import database
from context import clinic_context
from database import Vet, VetAvailabilitySlot


def _ensure_clinic():
    clinic = clinic_context.get()
    if clinic is None:
        raise ValueError("Clinic context is missing")
    return clinic


@tool
async def list_vets(specialty: str | None = None) -> list[dict]:
    """List active public vets. Optionally filter by specialty."""
    clinic = _ensure_clinic()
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
    return [
        {"name": vet.full_name, "title": vet.title, "specialty": vet.specialty}
        for vet in vets
    ]


@tool
async def list_vet_slots(vet_name: str, date: str | None = None) -> list[dict]:
    """Find a vet by fuzzy name and list their available slots."""
    clinic = _ensure_clinic()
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
            return [{"message": "Veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin."}]

        names = [vet.full_name for vet in vets]
        close = difflib.get_close_matches(vet_name, names, n=1, cutoff=0.5)
        if not close:
            # Fallback to contains match
            lowered = vet_name.lower().strip()
            candidates = [vet for vet in vets if lowered in vet.full_name.lower()]
            if not candidates:
                return [{"message": "Eslesen veteriner bulunamadi. Lutfen farkli bir isim veya uzmanlik deneyin."}]
            selected = candidates[0]
        else:
            selected_name = close[0]
            selected = next(v for v in vets if v.full_name == selected_name)

        query = select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.clinic_id == int(clinic.id),
            VetAvailabilitySlot.vet_id == selected.id,
            VetAvailabilitySlot.status == "available",
        )
        if date:
            day = datetime.date.fromisoformat(date)
            start = datetime.datetime.combine(day, datetime.time.min, tzinfo=datetime.timezone.utc)
            end = start + datetime.timedelta(days=1)
            query = query.where(
                VetAvailabilitySlot.start_at >= start,
                VetAvailabilitySlot.start_at < end,
            )

        slot_result = await db.execute(query.order_by(VetAvailabilitySlot.start_at.asc()))
        slots = slot_result.scalars().all()

    formatted = []
    for slot in slots:
        start_at = slot.start_at
        end_at = slot.end_at
        formatted.append(
            {
                "slot_id": str(slot.id),
                "date": start_at.date().isoformat(),
                "time_range": f"{start_at.strftime('%H:%M')}-{end_at.strftime('%H:%M')}",
            }
        )
    return formatted
