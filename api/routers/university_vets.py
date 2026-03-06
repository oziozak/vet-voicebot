import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import fastapi_users
from database import Clinic, User, Vet, VetAvailabilitySlot, get_async_session
from schemas import (
    SlotListResponse,
    SlotResponse,
    VetCreateRequest,
    VetDetailResponse,
    VetListResponse,
    VetResponse,
    VetSelfUpdateRequest,
    VetUpdateRequest,
)
from services.storage import get_photo_url

router = APIRouter(prefix="/api/v1/{clinic_slug}/university", tags=["University Vets"])


async def _resolve_university_clinic(db: AsyncSession, clinic_slug: str) -> Clinic:
    clinic_result = await db.execute(
        select(Clinic).where(Clinic.slug == clinic_slug, Clinic.is_active == True)
    )
    clinic = clinic_result.scalar_one_or_none()
    if not clinic or clinic.business_type != "university_vet":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found")
    return clinic


def _serialize_vet(vet: Vet) -> VetResponse:
    return VetResponse(
        id=vet.id,
        full_name=vet.full_name,
        title=vet.title,
        specialty=vet.specialty,
        bio=vet.bio,
        photo_url=get_photo_url(vet.photo_path),
        is_active=vet.is_active,
    )


def _serialize_vet_detail(vet: Vet) -> VetDetailResponse:
    return VetDetailResponse(
        id=vet.id,
        full_name=vet.full_name,
        title=vet.title,
        specialty=vet.specialty,
        bio=vet.bio,
        photo_url=get_photo_url(vet.photo_path),
        is_active=vet.is_active,
        phone=vet.phone,
        email=vet.email,
    )


async def _resolve_current_vet(
    *,
    db: AsyncSession,
    clinic: Clinic,
    current_user: User,
) -> Vet:
    if current_user.role not in {"vet", "personel", "admin", "superadmin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Vet role required")

    vet_result = await db.execute(
        select(Vet).where(
            Vet.clinic_id == clinic.id,
            Vet.user_id == current_user.id,
            Vet.is_active == True,
        )
    )
    vet = vet_result.scalar_one_or_none()
    if not vet:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vet profile not found")
    return vet


@router.get("/vets", summary="List public university vets", response_model=VetListResponse)
async def list_university_vets(
    clinic_slug: str,
    db: AsyncSession = Depends(get_async_session),
) -> VetListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    result = await db.execute(
        select(Vet)
        .where(
            Vet.clinic_id == clinic.id,
            Vet.is_active == True,
            Vet.is_public == True,
        )
        .order_by(Vet.full_name.asc())
    )
    vets = result.scalars().all()
    return VetListResponse(vets=[_serialize_vet(vet) for vet in vets])


@router.get("/vets/me", summary="Get current vet profile", response_model=VetDetailResponse)
async def get_current_university_vet(
    clinic_slug: str,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> VetDetailResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)
    return _serialize_vet_detail(vet)


@router.patch("/vets/me", summary="Update current vet profile", response_model=VetDetailResponse)
async def update_current_university_vet(
    clinic_slug: str,
    payload: VetSelfUpdateRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> VetDetailResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)

    update_data = payload.model_dump(exclude_unset=True)
    for field_name, value in update_data.items():
        setattr(vet, field_name, value)

    await db.commit()
    await db.refresh(vet)
    return _serialize_vet_detail(vet)


@router.get("/vets/{vet_id}", summary="Get vet detail", response_model=VetDetailResponse)
async def get_university_vet_detail(
    clinic_slug: str,
    vet_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_session),
) -> VetDetailResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    result = await db.execute(
        select(Vet).where(Vet.id == vet_id, Vet.clinic_id == clinic.id, Vet.is_active == True)
    )
    vet = result.scalar_one_or_none()
    if not vet:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vet not found")
    return _serialize_vet_detail(vet)


@router.get("/vets/{vet_id}/slots", summary="List available slots for a vet", response_model=SlotListResponse)
async def list_university_vet_slots(
    clinic_slug: str,
    vet_id: uuid.UUID,
    date_from: datetime.date | None = Query(default=None),
    date_to: datetime.date | None = Query(default=None),
    db: AsyncSession = Depends(get_async_session),
) -> SlotListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet_result = await db.execute(
        select(Vet).where(
            Vet.id == vet_id,
            Vet.clinic_id == clinic.id,
            Vet.is_active == True,
            Vet.is_public == True,
        )
    )
    vet = vet_result.scalar_one_or_none()
    if not vet:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vet not found")

    query = select(VetAvailabilitySlot).where(
        VetAvailabilitySlot.clinic_id == clinic.id,
        VetAvailabilitySlot.vet_id == vet_id,
        VetAvailabilitySlot.status == "available",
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
    query = query.order_by(VetAvailabilitySlot.start_at.asc())

    slot_result = await db.execute(query)
    slots = slot_result.scalars().all()
    return SlotListResponse(
        slots=[
            SlotResponse(
                id=slot.id,
                vet_id=slot.vet_id,
                start_at=slot.start_at,
                end_at=slot.end_at,
                status=slot.status,
            )
            for slot in slots
        ]
    )


@router.post("/admin/vets", summary="Create vet record", response_model=VetDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_university_vet(
    clinic_slug: str,
    payload: VetCreateRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> VetDetailResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    if current_user.role not in {"admin", "superadmin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    if current_user.role != "superadmin" and current_user.clinic_id != clinic.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden for clinic")

    if payload.user_id:
        linked_user = await db.execute(select(User).where(User.id == payload.user_id))
        if linked_user.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked user not found")

    vet = Vet(
        clinic_id=clinic.id,
        user_id=payload.user_id,
        full_name=payload.full_name,
        title=payload.title,
        specialty=payload.specialty,
        bio=payload.bio,
        phone=payload.phone,
        email=payload.email,
        photo_path=payload.photo_path,
        is_public=payload.is_public,
        is_active=payload.is_active,
    )
    db.add(vet)
    await db.commit()
    await db.refresh(vet)
    return _serialize_vet_detail(vet)


@router.patch("/admin/vets/{vet_id}", summary="Update vet record", response_model=VetDetailResponse)
async def update_university_vet(
    clinic_slug: str,
    vet_id: uuid.UUID,
    payload: VetUpdateRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> VetDetailResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    if current_user.role not in {"admin", "superadmin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    if current_user.role != "superadmin" and current_user.clinic_id != clinic.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden for clinic")

    vet_result = await db.execute(select(Vet).where(Vet.id == vet_id, Vet.clinic_id == clinic.id))
    vet = vet_result.scalar_one_or_none()
    if not vet:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vet not found")

    if payload.user_id:
        linked_user_result = await db.execute(select(User).where(User.id == payload.user_id))
        if linked_user_result.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked user not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field_name, value in update_data.items():
        setattr(vet, field_name, value)
    await db.commit()
    await db.refresh(vet)

    return _serialize_vet_detail(vet)
