# api/routers/dashboard.py (TAM VE DOĞRU HALİ)

import logging
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import joinedload
from sqlalchemy import delete
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator
import re
import datetime
import pytz

from rate_limiting import limiter, API_LIMIT
from database import (
    get_async_session,
    find_or_create_user,
    find_or_create_pet,
    Appointment,
    remove_idempotent_key,
    Clinic,
    User,
    CallbackRequest,
)
import database
from api.dependencies import get_current_personel_user, get_clinic_ctx_from_request  # Güncellendi
from services import appointment_service as svc
from services import google_calendar_client as calendar_client
from slot_cache import add_slot
from context import clinic_context
from schemas import ClinicCtx  # Eklendi
from validators import (
    ClinicSlugPath, 
    EventIdPath,
    validate_date_format, 
    validate_time_format,
    validate_phone_number,
)
from transaction_utils import DatabaseTransaction, safe_commit


class DashboardAppointment(BaseModel):
    id: str
    date: str
    time: str
    pet_name: str = ""
    owner_name: str
    service: str
    vet: str = "Atanmadı"
    status: str = "Yaklaşan"


class AppointmentCreateRequest(BaseModel):
    """Request model for creating an appointment with validation."""
    date: str = Field(..., description="Appointment date in YYYY-MM-DD format")
    time: str = Field(..., description="Appointment time in HH:MM format")
    pet_name: str = Field(..., min_length=1, max_length=100, description="Pet name")
    owner_name: str = Field(..., min_length=1, max_length=100, description="Owner name")
    owner_email: EmailStr = Field(..., description="Owner email address")
    service: str = Field(..., min_length=1, max_length=200, description="Service name")
    phone_number: Optional[str] = Field(None, max_length=20, description="Phone number")
    
    @field_validator('date')
    @classmethod
    def validate_date(cls, v: str) -> str:
        return validate_date_format(v)
    
    @field_validator('time')
    @classmethod
    def validate_time(cls, v: str) -> str:
        return validate_time_format(v)
    
    @field_validator('phone_number')
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        return validate_phone_number(v)
    
    @field_validator('pet_name', 'owner_name')
    @classmethod
    def validate_names(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        # Basic safety check - no HTML/script tags
        if '<' in v or '>' in v:
            raise ValueError("Name contains invalid characters")
        return v


logger = logging.getLogger(__name__)
router = APIRouter(
    #prefix="/api/v1",
    tags=["Dashboard"],
    dependencies=[Depends(get_current_personel_user)]
)


@router.get("/{clinic_slug}/appointments", response_model=List[DashboardAppointment])
@limiter.limit(API_LIMIT)
async def get_all_appointments_for_dashboard(
        request: Request,
        clinic_slug: ClinicSlugPath,
        db: AsyncSession = Depends(get_async_session),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request)
):
    """
    Yönetim paneli için kliniğe ait gelecekteki tüm randevuları listeler.
    Clinic slug must be lowercase alphanumeric with hyphens only.
    """
    logger.info(f"Dashboard için '{clinic.id}' kliniğinin randevuları listeleniyor.")

    now = datetime.datetime.now(pytz.timezone(clinic.timezone))

    # Gelecekteki randevuları kendi veritabanımızdan çekiyoruz
    from sqlalchemy.orm import joinedload
    stmt = (
        select(Appointment)
        .where(
            Appointment.clinic_id == int(clinic.id),
            Appointment.start_time >= now
        )
        .options(
            joinedload(Appointment.user), # Evcil hayvan sahibini almak için
            joinedload(Appointment.pet)   # Evcil hayvanı almak için
        )
        .order_by(Appointment.start_time)
    )
    result = await db.execute(stmt)
    db_appointments = result.unique().scalars().all()

    # Şimdi db_appointments listesini DashboardAppointment modeline dönüştür
    appointment_list = []
    for appt in db_appointments:
        # User'ı manuel olarak yükle
        user_result = await db.execute(select(User).where(User.id == appt.user_id))
        user = user_result.unique().scalar_one_or_none()
        
        appointment_list.append(
            DashboardAppointment(
                id=appt.google_calendar_event_id, # ID olarak Google'ın ID'sini kullanıyoruz
                date=appt.start_time.strftime("%Y-%m-%d"),
                time=appt.start_time.strftime("%H:%M"),
                pet_name=appt.pet.pet_name if appt.pet else "",
                owner_name=user.full_name if user and user.full_name else "Bilinmiyor",
                service=appt.service_name or "Belirtilmemiş",
                vet="Atanmadı",
                status="Yaklaşan"
            )
        )
    return appointment_list


@router.get("/{clinic_slug}/callbacks")
@limiter.limit(API_LIMIT)
async def list_callbacks(
        request: Request,
        clinic_slug: ClinicSlugPath,
        db: AsyncSession = Depends(get_async_session),
):
    """List pending callback requests for a clinic."""
    clinic = (await db.execute(
        select(Clinic).where(Clinic.slug == clinic_slug, Clinic.is_active == True)
    )).scalar_one_or_none()

    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    result = await db.execute(
        select(CallbackRequest)
        .where(
            CallbackRequest.clinic_id == clinic.id,
            CallbackRequest.status == "pending",
        )
        .order_by(CallbackRequest.created_at.desc())
    )
    callbacks = result.scalars().all()

    return [
        {
            "id": cb.id,
            "caller_phone": cb.caller_phone,
            "caller_name": cb.caller_name,
            "reason": cb.reason,
            "status": cb.status,
            "created_at": cb.created_at.isoformat() if cb.created_at else None,
        }
        for cb in callbacks
    ]


@router.post("/{clinic_slug}/appointments", response_model=DashboardAppointment, status_code=status.HTTP_201_CREATED)
@limiter.limit(API_LIMIT)
async def create_manual_appointment(
        request: Request,
        clinic_slug: ClinicSlugPath,
        request_data: AppointmentCreateRequest,
        db: AsyncSession = Depends(get_async_session),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
        current_user = Depends(get_current_personel_user)
):
    """
    Dashboard'dan gelen form verisiyle manuel olarak yeni bir randevu oluşturur.
    
    All input fields are validated:
    - date: YYYY-MM-DD format
    - time: HH:MM format (24-hour)
    - pet_name, owner_name: 1-100 characters, no special chars
    - phone_number: Valid phone format (optional)
    """
    # clinic = clinic_context.get() # <-- BU SATIRI SİLİN
    logger.info(f"Dashboard üzerinden manuel randevu ekleniyor: {request_data.owner_name} - {request_data.pet_name}")

    try:
        user = await find_or_create_user(
            db,
            email=request_data.owner_email,
            clinic_id=int(clinic.id),  # 🔑 EKLENDI
            name=request_data.owner_name,
            phone=request_data.phone_number  # 🔑 Telefonu da buradan gönder
        )

        # Eğer formdan bir telefon numarası geldiyse ve bu numara kullanıcının
        # mevcut numarasından farklıysa, veritabanında güncelle.
        #if request_data.phone_number and user.phone_number != request_data.phone_number:
            #logger.info(f"Kullanıcı {user.email} için telefon numarası güncelleniyor: {request_data.phone_number}")
            #user.phone_number = request_data.phone_number
            #db.add(user)  # Değişikliği session'a ekle
            #await db.commit()  # Değişikliği veritabanına kaydet
            #await db.refresh(user)  # user objesini en güncel haliyle tazele

        pet = await find_or_create_pet(db, user_id=user.id,
                                       clinic_id=int(clinic.id),
                                       pet_name=request_data.pet_name,
                                       species="")

        details = {
            "appointment_date": request_data.date,
            "appointment_time": request_data.time,
            "pet_name": request_data.pet_name,
            "service": request_data.service,
            "full_name": user.full_name,
            "owner_email": user.email
        }

        # clinic_context'i manuel olarak ayarlıyoruz çünkü arkaplan servisleri ona güveniyor olabilir.
        token = clinic_context.set(clinic)
        try:
            result = await svc.schedule_event(clinic=clinic, user_id=user.id, pet_id=pet.id, details=details)
        finally:
            clinic_context.reset(token)

        if result.get("status") == "success":
            new_event_info = result.get("details", {})
            event_id = result.get("event_id", "unknown")
            
            # Eğer event_id "unknown" ise, bu duplicate key durumudur, veritabanına kayıt ekleme
            if event_id == "unknown":
                logger.info("Duplicate key durumu - veritabanına kayıt eklenmeyecek")
                return DashboardAppointment(
                    id="duplicate",
                    date=new_event_info.get("appointment_date"),
                    time=new_event_info.get("appointment_time"),
                    pet_name=new_event_info.get("pet_name"),
                    owner_name=new_event_info.get("full_name"),
                    service=new_event_info.get("service")
                )
            '''
            # Veritabanına Appointment kaydı ekle
            try:
                # Tarih ve saat bilgilerini datetime objesine çevir
                import datetime
                import pytz
                
                appointment_date = new_event_info.get("appointment_date")
                appointment_time = new_event_info.get("appointment_time")
                
                # Tarih ve saati birleştir
                datetime_str = f"{appointment_date}T{appointment_time}"
                start_dt = datetime.datetime.fromisoformat(datetime_str)
                
                # Kliniğin timezone'ını al
                clinic_timezone = pytz.timezone(clinic.timezone)
                start_dt = clinic_timezone.localize(start_dt)
                
                # Randevu süresini ekle (varsayılan 30 dakika)
                # ClinicCtx objesinde appointment_duration_minutes yok, veritabanından alalım
                async with database.SessionLocal() as clinic_db:
                    from sqlalchemy import select
                    clinic_stmt = select(database.Clinic).where(database.Clinic.id == int(clinic.id))
                    clinic_result = await clinic_db.execute(clinic_stmt)
                    clinic_obj = clinic_result.scalar_one_or_none()
                    duration_minutes = clinic_obj.appointment_duration_minutes if clinic_obj else 30
                end_dt = start_dt + datetime.timedelta(minutes=duration_minutes)
                
                new_db_appointment = Appointment(
                    google_calendar_event_id=event_id,
                    clinic_id=int(clinic.id),
                    user_id=user.id,
                    pet_id=pet.id,
                    service_name=request_data.service,
                    start_time=start_dt,
                    end_time=end_dt,
                    created_by_user_id=current_user.id
                )
                db.add(new_db_appointment)
                await db.commit()
                logger.info(f"Randevu, {new_db_appointment.id} ID ile yerel veritabanına kaydedildi.")
            except Exception as db_error:
                # DB kaydı başarısız olursa logla, ama işlemi durdurma
                logger.error(f"Google randevusu oluşturuldu (ID: {event_id}) ANCAK veritabanına kayıtta hata oluştu: {db_error}")
            '''
            return DashboardAppointment(
                id=event_id,
                date=new_event_info.get("appointment_date"),
                time=new_event_info.get("appointment_time"),
                pet_name=new_event_info.get("pet_name"),
                owner_name=new_event_info.get("full_name"),
                service=new_event_info.get("service")
            )
        elif result.get("status") == "unavailable" or result.get("status") == "suggestion":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Belirtilen saat dolu.")
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail="Randevu oluşturulurken bir sunucu hatası oluştu.")

    except Exception as e:
        logger.error(f"Manuel randevu oluşturma hatası: {e}", exc_info=True)
        # Eğer hata HTTPException ise, onu tekrar fırlat. Değilse, genel bir 500 hatası ver.
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.delete("/{clinic_slug}/appointments/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(API_LIMIT)
async def delete_appointment_from_dashboard(
        request: Request,
        clinic_slug: ClinicSlugPath,
        event_id: EventIdPath,
        db: AsyncSession = Depends(get_async_session),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request)
):
    """
    Verilen event_id'ye göre randevuyu takvimden siler.
    
    Transaction handling:
    1. Find appointment in local database
    2. Delete from Google Calendar
    3. Delete from local database with proper rollback on failure
    
    Path parameters are validated:
    - clinic_slug: lowercase alphanumeric with hyphens
    - event_id: max 255 characters, no path traversal
    """
    logger.info(f"Dashboard üzerinden '{event_id}' ID'li randevu siliniyor.")

    # 1. Önce randevuyu bulup bilgilerini kaydet (rollback için gerekli)
    appointment_stmt = select(Appointment).where(
        Appointment.google_calendar_event_id == event_id,
        Appointment.clinic_id == int(clinic.id)
    )
    appointment_result = await db.execute(appointment_stmt)
    appointment = appointment_result.unique().scalar_one_or_none()
    
    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{event_id} ID'li randevu yerel veritabanında bulunamadı."
        )
    
    # Rollback için appointment bilgilerini sakla
    appointment_info = {
        "user_id": appointment.user_id,
        "pet_id": appointment.pet_id,
        "service_name": appointment.service_name,
        "start_time": appointment.start_time,
    }

    # 2. Google Calendar'dan sil
    google_success = await calendar_client.delete_calendar_event(clinic=clinic, event_id=event_id)
    if not google_success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{event_id} ID'li randevu Google Calendar'da bulunamadı."
        )

    # 3. Yerel veritabanından sil (transaction ile)
    async with DatabaseTransaction(db, f"delete appointment {event_id}") as tx:
        try:
            # Randevuyu sil
            stmt = (
                delete(Appointment)
                .where(
                    Appointment.google_calendar_event_id == event_id,
                    Appointment.clinic_id == int(clinic.id)
                )
            )
            await db.execute(stmt)
            
            # İdempotency key'ini sil
            idempotency_key = f"{clinic.id}:{appointment_info['user_id']}:{appointment_info['pet_id']}:{appointment_info['service_name']}:{appointment_info['start_time'].isoformat()}"
            await remove_idempotent_key(db, idempotency_key)
            
            # Transaction commit edilecek (auto_commit=True)
            logger.info(f"Randevu (Event ID: {event_id}) başarıyla silindi.")
            
        except Exception as e:
            # Database silme başarısız oldu
            # Google'dan zaten silindi, bu bir veri tutarsızlığı durumu
            logger.error(
                f"KRİTİK: Randevu Google'dan silindi ANCAK yerel DB'den silinemedi! "
                f"Event ID: {event_id}, Hata: {e}",
                exc_info=True
            )
            # Rollback transaction
            await tx.rollback()
            # Hatayı logla ama kullanıcıya başarılı dön (Google'dan silindi çünkü)
            # Admin notification sistemi varsa burada bildirim gönder

    # 4. Slot cache'e slot ekle (randevu silindi, slot müsait oldu)
    try:
        slot_time = appointment_info['start_time'].strftime("%H:%M")
        day_iso = appointment_info['start_time'].strftime("%Y-%m-%d")
        add_slot(str(clinic.id), day_iso, slot_time)
        logger.debug(f"Slot cache güncellendi: {day_iso} {slot_time}")
    except Exception as e:
        # Cache hatası kritik değil, logla ve devam et
        logger.warning(f"Slot cache güncellenemedi: {e}")

    return None


@router.get("/{clinic_slug}/callbacks")
@limiter.limit(API_LIMIT)
async def list_callbacks_for_dashboard(
        request: Request,
        clinic_slug: ClinicSlugPath,
        db: AsyncSession = Depends(get_async_session),
):
    """List pending callback requests for the clinic, latest first."""
    clinic = (
        await db.execute(
            select(Clinic).where(
                Clinic.slug == clinic_slug,
                Clinic.is_active == True,
            )
        )
    ).scalar_one_or_none()
    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    callbacks = (
        await db.execute(
            select(CallbackRequest)
            .where(
                CallbackRequest.clinic_id == clinic.id,
                CallbackRequest.status == "pending",
            )
            .order_by(CallbackRequest.created_at.desc())
        )
    ).scalars().all()

    return [
        {
            "id": cb.id,
            "caller_phone": cb.caller_phone,
            "caller_name": cb.caller_name,
            "reason": cb.reason,
            "status": cb.status,
            "created_at": cb.created_at.isoformat() if cb.created_at else None,
        }
        for cb in callbacks
    ]
