import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import fastapi_users
from database import Appointment, Clinic, User, Vet, VetAvailabilitySlot, get_async_session
from schemas import SlotBulkCreateRequest, SlotCreateRequest, SlotDeleteResponse, SlotListResponse, SlotResponse

router = APIRouter(prefix="/api/v1/{clinic_slug}/university/vets/me/slots", tags=["University Slots"])


async def _resolve_university_clinic(db: AsyncSession, clinic_slug: str) -> Clinic:
    clinic_result = await db.execute(
        select(Clinic).where(Clinic.slug == clinic_slug, Clinic.is_active == True)
    )
    clinic = clinic_result.scalar_one_or_none()
    if not clinic or clinic.business_type != "university_vet":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found")
    return clinic


async def _resolve_current_vet(
    *,
    db: AsyncSession,
    clinic: Clinic,
    current_user: User,
) -> Vet:
    if current_user.role not in {"vet", "personel", "admin", "superadmin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Vet role required")
    vet_result = await db.execute(
        select(Vet).where(Vet.clinic_id == clinic.id, Vet.user_id == current_user.id, Vet.is_active == True)
    )
    vet = vet_result.scalar_one_or_none()
    if not vet:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Vet profile not found")
    return vet


def _validate_slot_window(slot: SlotCreateRequest, minimum_minutes: int) -> None:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if slot.start_at.tzinfo is None or slot.end_at.tzinfo is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Timezone is required")
    if slot.start_at < now_utc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Past slots are not allowed")
    if slot.end_at <= slot.start_at:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="end_at must be after start_at")
    duration = slot.end_at - slot.start_at
    if duration < datetime.timedelta(minutes=minimum_minutes):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Minimum slot duration is {minimum_minutes} minutes",
        )


async def _ensure_no_overlap(
    *,
    db: AsyncSession,
    clinic_id: int,
    vet_id: uuid.UUID,
    start_at: datetime.datetime,
    end_at: datetime.datetime,
) -> None:
    overlap_result = await db.execute(
        select(VetAvailabilitySlot.id).where(
            VetAvailabilitySlot.clinic_id == clinic_id,
            VetAvailabilitySlot.vet_id == vet_id,
            VetAvailabilitySlot.status.in_(["available", "booked", "blocked"]),
            VetAvailabilitySlot.start_at < end_at,
            VetAvailabilitySlot.end_at > start_at,
        )
    )
    existing = overlap_result.scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot overlaps existing slot")


def _to_slot_response(slot: VetAvailabilitySlot) -> SlotResponse:
    return SlotResponse(
        id=slot.id,
        vet_id=slot.vet_id,
        start_at=slot.start_at,
        end_at=slot.end_at,
        status=slot.status,
    )


@router.post("", summary="Create single slot for current vet", response_model=SlotResponse, status_code=status.HTTP_201_CREATED)
async def create_university_slot(
    clinic_slug: str,
    payload: SlotCreateRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> SlotResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)
    _validate_slot_window(payload, clinic.appointment_duration_minutes)
    await _ensure_no_overlap(
        db=db,
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=payload.start_at,
        end_at=payload.end_at,
    )

    slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=payload.start_at,
        end_at=payload.end_at,
        status="available",
        created_by=current_user.id,
    )
    db.add(slot)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot overlaps existing slot")
    await db.refresh(slot)
    return _to_slot_response(slot)


@router.post("/bulk", summary="Create multiple slots for current vet", response_model=SlotListResponse, status_code=status.HTTP_201_CREATED)
async def create_university_slots_bulk(
    clinic_slug: str,
    payload: SlotBulkCreateRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> SlotListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)
    created: list[VetAvailabilitySlot] = []

    for slot_payload in payload.slots:
        _validate_slot_window(slot_payload, clinic.appointment_duration_minutes)
        await _ensure_no_overlap(
            db=db,
            clinic_id=clinic.id,
            vet_id=vet.id,
            start_at=slot_payload.start_at,
            end_at=slot_payload.end_at,
        )
        created.append(
            VetAvailabilitySlot(
                clinic_id=clinic.id,
                vet_id=vet.id,
                start_at=slot_payload.start_at,
                end_at=slot_payload.end_at,
                status="available",
                created_by=current_user.id,
            )
        )

    db.add_all(created)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="One or more slots overlap existing slots")

    for slot in created:
        await db.refresh(slot)
    return SlotListResponse(slots=[_to_slot_response(slot) for slot in created])


@router.get("", summary="List own slots", response_model=SlotListResponse)
async def list_university_my_slots(
    clinic_slug: str,
    date_from: datetime.date | None = Query(default=None),
    date_to: datetime.date | None = Query(default=None),
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> SlotListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)

    query = select(VetAvailabilitySlot).where(
        VetAvailabilitySlot.clinic_id == clinic.id,
        VetAvailabilitySlot.vet_id == vet.id,
    )
    if date_from:
        query = query.where(
            VetAvailabilitySlot.start_at
            >= datetime.datetime.combine(date_from, datetime.time.min, tzinfo=datetime.timezone.utc)
        )
    if date_to:
        query = query.where(
            VetAvailabilitySlot.start_at
            < datetime.datetime.combine(
                date_to + datetime.timedelta(days=1),
                datetime.time.min,
                tzinfo=datetime.timezone.utc,
            )
        )

    result = await db.execute(query.order_by(VetAvailabilitySlot.start_at.asc()))
    slots = result.scalars().all()
    return SlotListResponse(slots=[_to_slot_response(slot) for slot in slots])


@router.delete("/{slot_id}", summary="Delete own available slot", response_model=SlotDeleteResponse)
async def delete_university_my_slot(
    clinic_slug: str,
    slot_id: uuid.UUID,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> SlotDeleteResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)
    result = await db.execute(
        select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.id == slot_id,
            VetAvailabilitySlot.clinic_id == clinic.id,
            VetAvailabilitySlot.vet_id == vet.id,
        )
    )
    slot = result.scalar_one_or_none()
    if not slot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    if slot.status != "available":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Booked or blocked slots cannot be deleted",
        )

    linked_appointment_result = await db.execute(
        select(Appointment.id).where(Appointment.slot_id == slot.id).limit(1)
    )
    linked_appointment_id = linked_appointment_result.scalar_one_or_none()
    if linked_appointment_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slots linked to appointment history cannot be deleted",
        )

    try:
        await db.delete(slot)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slots linked to appointment history cannot be deleted",
        ) from None
    return SlotDeleteResponse(deleted=True, slot_id=slot_id)
