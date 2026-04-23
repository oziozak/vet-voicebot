import asyncio
import datetime
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import fastapi_users
from database import (
    Appointment,
    Clinic,
    RebookingToken,
    SessionLocal,
    User,
    Vet,
    VetAvailabilitySlot,
    find_or_create_guest_user_by_phone,
    get_async_session,
)
from notifications import send_sms
from schemas import (
    AppointmentMeItem,
    AppointmentMeListResponse,
    BookingResponse,
    CancelByPatientResponse,
    RebookRequest,
    RebookResponse,
    RebookValidateResponse,
    UniversityBookingRequest,
    UniversityCancelByPatientRequest,
    VetCancelRequest,
    VetCancelResponse,
)
from services import google_calendar_client
from services.token_utils import InvalidTokenError, verify_rebooking_token
from services.university_booking_service import SlotUnavailableError, book_appointment
from services.university_cancellation_service import (
    AppointmentAlreadyCancelledError,
    AppointmentNotFoundError,
    PatientOwnershipError,
    VetOwnershipError,
    cancel_by_patient,
    cancel_by_vet,
)
from services.university_rate_limit import enforce_university_rate_limit
from services.university_rebooking_service import (
    RebookingTokenExpiredError,
    RebookingTokenNotFoundError,
    RebookingTokenUsedError,
    _validate_locked_rebooking_token,
    rebook_with_token,
)
from services.university_sms_templates import (
    booking_confirmation_sms,
    patient_cancellation_to_vet_sms,
    rebooking_confirmation_sms,
    vet_cancellation_with_rebooking_sms,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/{clinic_slug}/university/appointments", tags=["University Appointments"])


async def _resolve_university_clinic(db: AsyncSession, clinic_slug: str) -> Clinic:
    clinic_result = await db.execute(
        select(Clinic).where(Clinic.slug == clinic_slug, Clinic.is_active == True)
    )
    clinic = clinic_result.scalar_one_or_none()
    if not clinic or clinic.business_type != "university_vet":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found")
    return clinic


def _clinic_to_ctx(clinic: Clinic):
    from schemas import ClinicCtx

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
            logger.exception("University background task failed: %s", task_name)

    asyncio.create_task(_runner())


async def _prepare_transaction_boundary(db: AsyncSession) -> None:
    """Clear implicit request-scoped transactions before service-layer db.begin()."""
    if db.in_transaction():
        await db.commit()


async def _send_booking_side_effects(
    *,
    clinic: Clinic,
    appointment_id: int,
    slot_id,
    owner_name: str,
    owner_phone: str,
    vet_name: str,
) -> None:
    sms_text = booking_confirmation_sms(vet_name=vet_name)
    await send_sms(owner_phone, sms_text, fire_and_forget=False)

    async with SessionLocal() as task_db:
        slot_result = await task_db.execute(
            select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
        )
        slot = slot_result.scalar_one_or_none()
        if not slot:
            return

        event = await google_calendar_client.create_calendar_event(
            clinic=_clinic_to_ctx(clinic),
            summary="Randevu",
            description=f"Sahip: {owner_name} - Tel: {owner_phone}",
            start_date=slot.start_at,
            end_date=slot.end_at,
            patient_name=owner_name,
            vet_name=vet_name,
        )
        appt_result = await task_db.execute(select(Appointment).where(Appointment.id == appointment_id))
        appt = appt_result.unique().scalar_one_or_none()
        if appt:
            appt.google_calendar_event_id = event.get("id")
            await task_db.commit()


async def _resolve_patient_phone(db: AsyncSession, user_id) -> str | None:
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.unique().scalar_one_or_none()
    return user.phone_number if user else None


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


@router.post("", summary="Create university booking", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
async def create_university_booking(
    clinic_slug: str,
    payload: UniversityBookingRequest,
    current_user: User | None = Depends(fastapi_users.current_user(optional=True, active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> BookingResponse:
    enforce_university_rate_limit(
        action="booking",
        user_key=payload.owner_phone.strip(),
        limit=5,
    )
    clinic = await _resolve_university_clinic(db, clinic_slug)
    if current_user:
        user = current_user
        updated = False
        if payload.owner_name and user.full_name != payload.owner_name:
            user.full_name = payload.owner_name
            updated = True
        if payload.owner_phone and user.phone_number != payload.owner_phone:
            user.phone_number = payload.owner_phone
            updated = True
        if updated:
            await db.commit()
            await db.refresh(user)
    else:
        user = await find_or_create_guest_user_by_phone(
            db=db,
            phone=payload.owner_phone,
            clinic_id=clinic.id,
            name=payload.owner_name,
        )
    # Route-level reads and user lookup can leave the request-scoped session in
    # an implicit transaction. Clear that before entering the booking service's
    # explicit transaction block.
    await _prepare_transaction_boundary(db)
    try:
        appointment = await book_appointment(
            db=db,
            clinic_id=clinic.id,
            vet_id=payload.vet_id,
            slot_id=payload.slot_id,
            user_id=user.id,
            pet_id=None,
            service_name=payload.service_name,
        )
    except SlotUnavailableError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    vet_result = await db.execute(select(Vet).where(Vet.id == appointment.vet_id))
    vet = vet_result.scalar_one_or_none()
    vet_name = vet.full_name if vet else "Veteriner"

    _safe_task(
        _send_booking_side_effects(
            clinic=clinic,
            appointment_id=appointment.id,
            slot_id=appointment.slot_id,
            owner_name=payload.owner_name,
            owner_phone=payload.owner_phone,
            vet_name=vet_name,
        ),
        task_name=f"booking_side_effects:{appointment.id}",
    )

    return BookingResponse(
        appointment_id=appointment.id,
        vet_name=vet_name,
        start_time=appointment.start_time.replace(tzinfo=datetime.timezone.utc),
        end_time=appointment.end_time.replace(tzinfo=datetime.timezone.utc),
        status=appointment.status or "scheduled",
        google_calendar_link=None,
    )


@router.post(
    "/{appointment_id}/cancel-by-vet",
    summary="Vet cancels appointment",
    response_model=VetCancelResponse,
)
async def cancel_university_appointment_by_vet(
    clinic_slug: str,
    appointment_id: int,
    payload: VetCancelRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> VetCancelResponse:
    enforce_university_rate_limit(
        action="cancel",
        user_key=str(current_user.id),
        limit=3,
    )
    clinic = await _resolve_university_clinic(db, clinic_slug)
    appt_result = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.clinic_id == clinic.id)
    )
    appointment = appt_result.unique().scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    await _prepare_transaction_boundary(db)
    try:
        _token, _signed, rebooking_url = await cancel_by_vet(
            db=db,
            appointment_id=appointment_id,
            vet_user_id=current_user.id,
            reason=payload.reason,
        )
    except AppointmentNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    except (VetOwnershipError, AppointmentAlreadyCancelledError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    patient_phone = await _resolve_patient_phone(db, appointment.user_id)
    event_id = appointment.google_calendar_event_id

    async def _after_cancel():
        if patient_phone:
            await send_sms(
                patient_phone,
                vet_cancellation_with_rebooking_sms(rebooking_url=rebooking_url),
                fire_and_forget=False,
            )
        if event_id:
            await google_calendar_client.cancel_calendar_event_only(_clinic_to_ctx(clinic), event_id)

    _safe_task(_after_cancel(), task_name=f"cancel_by_vet_side_effects:{appointment_id}")
    return VetCancelResponse(
        appointment_id=appointment_id,
        rebooking_url=rebooking_url,
        sms_sent=bool(patient_phone),
        sms_attempted=bool(patient_phone),
        sms_status="queued" if patient_phone else "skipped_no_phone",
    )


@router.post(
    "/{appointment_id}/cancel-by-patient",
    summary="Patient cancels appointment",
    response_model=CancelByPatientResponse,
)
async def cancel_university_appointment_by_patient(
    clinic_slug: str,
    appointment_id: int,
    payload: UniversityCancelByPatientRequest,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> CancelByPatientResponse:
    enforce_university_rate_limit(
        action="cancel",
        user_key=str(current_user.id),
        limit=3,
    )
    clinic = await _resolve_university_clinic(db, clinic_slug)
    appt_result = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.clinic_id == clinic.id)
    )
    appointment = appt_result.unique().scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    await _prepare_transaction_boundary(db)
    try:
        appt = await cancel_by_patient(
            db=db,
            appointment_id=appointment_id,
            patient_user_id=current_user.id,
        )
    except (AppointmentNotFoundError, PatientOwnershipError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    except AppointmentAlreadyCancelledError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    vet_phone = None
    if appt.vet_id:
        vet_result = await db.execute(select(Vet).where(Vet.id == appt.vet_id))
        vet = vet_result.scalar_one_or_none()
        if vet:
            vet_phone = vet.phone
            if not vet_phone and vet.user_id:
                vet_user_result = await db.execute(select(User).where(User.id == vet.user_id))
                vet_user = vet_user_result.unique().scalar_one_or_none()
                vet_phone = vet_user.phone_number if vet_user else None

    async def _after_patient_cancel():
        if vet_phone:
            await send_sms(vet_phone, patient_cancellation_to_vet_sms(), fire_and_forget=False)

    _safe_task(_after_patient_cancel(), task_name=f"cancel_by_patient_side_effects:{appointment_id}")
    return CancelByPatientResponse(
        appointment_id=appointment_id,
        sms_sent=bool(vet_phone),
        sms_attempted=bool(vet_phone),
        sms_status="queued" if vet_phone else "skipped_no_phone",
    )


@router.get("/rebook/validate", summary="Validate rebooking token", response_model=RebookValidateResponse)
async def validate_rebooking_token(
    clinic_slug: str,
    token: str = Query(...),
    db: AsyncSession = Depends(get_async_session),
) -> RebookValidateResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    try:
        # JWT exp is ignored here; DB expires_at is the authoritative expiry check
        # via _validate_locked_rebooking_token on the persisted token row.
        claims = verify_rebooking_token(token, allow_expired=True)
    except InvalidTokenError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid token: {e}")

    if int(claims["clinic_id"]) != clinic.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token clinic mismatch")

    token_row_result = await db.execute(select(RebookingToken).where(RebookingToken.jti == claims["jti"]))
    token_row = token_row_result.scalar_one_or_none()
    if not token_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    try:
        _validate_locked_rebooking_token(token_row, claims)
    except RebookingTokenUsedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except RebookingTokenExpiredError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    original_result = await db.execute(select(Appointment).where(Appointment.id == int(claims["appointment_id"])))
    original = original_result.unique().scalar_one_or_none()
    preferred_vet_name = None
    if token_row.preferred_vet_id:
        vet_result = await db.execute(select(Vet).where(Vet.id == token_row.preferred_vet_id))
        vet = vet_result.scalar_one_or_none()
        preferred_vet_name = vet.full_name if vet else None

    return RebookValidateResponse(
        valid=True,
        clinic_id=int(claims["clinic_id"]),
        appointment_id=int(claims["appointment_id"]),
        patient_user_id=token_row.patient_user_id,
        preferred_vet_id=token_row.preferred_vet_id,
        preferred_vet_name=preferred_vet_name,
        original_start_time=(
            original.start_time.replace(tzinfo=datetime.timezone.utc) if original else None
        ),
        original_end_time=(
            original.end_time.replace(tzinfo=datetime.timezone.utc) if original else None
        ),
        original_service_name=original.service_name if original else None,
    )


@router.post("/rebook", summary="Rebook from SMS token", response_model=RebookResponse, status_code=status.HTTP_201_CREATED)
async def rebook_university_appointment(
    clinic_slug: str,
    payload: RebookRequest,
    db: AsyncSession = Depends(get_async_session),
) -> RebookResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    try:
        # JWT exp is ignored here; DB expires_at is the authoritative expiry check
        # via _validate_locked_rebooking_token on the persisted token row.
        claims = verify_rebooking_token(payload.token, allow_expired=True)
    except InvalidTokenError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid token: {e}")
    if int(claims["clinic_id"]) != clinic.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token clinic mismatch")

    await _prepare_transaction_boundary(db)
    try:
        appointment = await rebook_with_token(
            db=db,
            signed_token=payload.token,
            new_vet_id=payload.vet_id,
            new_slot_id=payload.slot_id,
        )
    except (RebookingTokenNotFoundError, RebookingTokenUsedError, RebookingTokenExpiredError, SlotUnavailableError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except InvalidTokenError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    vet_result = await db.execute(select(Vet).where(Vet.id == appointment.vet_id))
    vet = vet_result.scalar_one_or_none()
    vet_name = vet.full_name if vet else "Veteriner"
    patient_phone = await _resolve_patient_phone(db, appointment.user_id)

    async def _after_rebook():
        if patient_phone:
            await send_sms(patient_phone, rebooking_confirmation_sms(), fire_and_forget=False)
        async with SessionLocal() as task_db:
            slot_result = await task_db.execute(
                select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == appointment.slot_id)
            )
            slot = slot_result.scalar_one_or_none()
            if slot:
                event = await google_calendar_client.create_calendar_event(
                    clinic=_clinic_to_ctx(clinic),
                    summary="Randevu",
                    description=f"Yeniden randevu - Vet: {vet_name}",
                    start_date=slot.start_at,
                    end_date=slot.end_at,
                    patient_name=str(appointment.user_id),
                    vet_name=vet_name,
                )
                appt_result = await task_db.execute(select(Appointment).where(Appointment.id == appointment.id))
                appt = appt_result.unique().scalar_one_or_none()
                if appt:
                    appt.google_calendar_event_id = event.get("id")
                    await task_db.commit()

    _safe_task(_after_rebook(), task_name=f"rebook_side_effects:{appointment.id}")
    return RebookResponse(
        new_appointment_id=appointment.id,
        vet_name=vet_name,
        start_time=appointment.start_time.replace(tzinfo=datetime.timezone.utc),
        end_time=appointment.end_time.replace(tzinfo=datetime.timezone.utc),
    )


@router.get("/vets/me", summary="List vet-owned university appointments", response_model=AppointmentMeListResponse)
async def list_my_vet_university_appointments(
    clinic_slug: str,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> AppointmentMeListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    vet = await _resolve_current_vet(db=db, clinic=clinic, current_user=current_user)

    appt_result = await db.execute(
        select(Appointment)
        .where(Appointment.clinic_id == clinic.id, Appointment.vet_id == vet.id)
        .order_by(Appointment.start_time.desc())
    )
    appointments = appt_result.unique().scalars().all()

    return AppointmentMeListResponse(
        appointments=[
            AppointmentMeItem(
                appointment_id=appt.id,
                vet_id=appt.vet_id,
                vet_name=vet.full_name,
                start_time=appt.start_time.replace(tzinfo=datetime.timezone.utc),
                end_time=appt.end_time.replace(tzinfo=datetime.timezone.utc),
                status=appt.status,
                service_name=appt.service_name,
            )
            for appt in appointments
        ]
    )


@router.get("/me", summary="List my university appointments", response_model=AppointmentMeListResponse)
async def list_my_university_appointments(
    clinic_slug: str,
    current_user: User = Depends(fastapi_users.current_user(active=True)),
    db: AsyncSession = Depends(get_async_session),
) -> AppointmentMeListResponse:
    clinic = await _resolve_university_clinic(db, clinic_slug)
    appt_result = await db.execute(
        select(Appointment)
        .where(Appointment.clinic_id == clinic.id, Appointment.user_id == current_user.id)
        .order_by(Appointment.start_time.desc())
    )
    appointments = appt_result.unique().scalars().all()

    vet_ids = {appt.vet_id for appt in appointments if appt.vet_id is not None}
    vet_name_map = {}
    if vet_ids:
        vet_result = await db.execute(select(Vet).where(Vet.id.in_(vet_ids)))
        vets = vet_result.scalars().all()
        vet_name_map = {vet.id: vet.full_name for vet in vets}

    return AppointmentMeListResponse(
        appointments=[
            AppointmentMeItem(
                appointment_id=appt.id,
                vet_id=appt.vet_id,
                vet_name=vet_name_map.get(appt.vet_id),
                start_time=appt.start_time.replace(tzinfo=datetime.timezone.utc),
                end_time=appt.end_time.replace(tzinfo=datetime.timezone.utc),
                status=appt.status,
                service_name=appt.service_name,
            )
            for appt in appointments
        ]
    )
