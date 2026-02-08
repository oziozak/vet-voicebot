from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import HTMLResponse, FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import joinedload
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timedelta
import os

from api.dependencies import get_current_superadmin_user
from database import get_async_session, Clinic, User, Appointment
from fastapi_users.password import PasswordHelper


router = APIRouter(prefix="/api/v1/superadmin", tags=["Superadmin"], dependencies=[Depends(get_current_superadmin_user)])


# -------------------
# Dashboard Stats
# -------------------
class DashboardStats(BaseModel):
    total_active_clinics: int
    total_users: int
    total_appointments: int = 0
    total_calls: int = 0


@router.get("/dashboard-stats", response_model=DashboardStats)
async def get_dashboard_stats(db: AsyncSession = Depends(get_async_session)):
    active_count = await db.scalar(select(func.count()).select_from(Clinic).where(Clinic.is_active == True))
    users_count = await db.scalar(
        select(func.count()).select_from(User).where(User.role.in_(["admin", "personel"]))
    )
    
    # Appointment tablosundan toplam randevu sayısını al
    appointments_count = await db.scalar(select(func.count()).select_from(Appointment))
    
    # Bu ayın arama sayısı (örnek veriler - gerçek implementasyon için call log tablosu gerekli)
    calls_count = 0  # TODO: Call log tablosundan bu ayın arama sayısını al
    
    return DashboardStats(
        total_active_clinics=int(active_count or 0), 
        total_users=int(users_count or 0),
        total_appointments=int(appointments_count or 0),
        total_calls=calls_count
    )


# -------------------
# Clinic Management
# -------------------
class ClinicListItem(BaseModel):
    id: int
    name: str
    slug: str
    is_active: bool
    phone_number: Optional[str] = None
    admin_email: Optional[EmailStr] = None
    user_count: int

    class Config:
        orm_mode = True


@router.get("/clinics", response_model=List[ClinicListItem])
async def list_clinics(db: AsyncSession = Depends(get_async_session)):
    clinics_result = await db.execute(select(Clinic))
    clinics = clinics_result.scalars().all()

    items: List[ClinicListItem] = []
    for c in clinics:
        admin_result = await db.execute(
            select(User.email).where(User.clinic_id == c.id, User.role == "admin").limit(1)
        )
        admin_email = admin_result.scalar_one_or_none()

        user_count_result = await db.execute(
            select(func.count()).select_from(User).where(User.clinic_id == c.id)
        )
        user_count = int(user_count_result.scalar_one() or 0)

        items.append(ClinicListItem(
            id=c.id,
            name=c.name,
            slug=c.slug,
            is_active=bool(c.is_active),
            phone_number=c.phone_number,
            admin_email=admin_email,
            user_count=user_count,
        ))

    return items


class CreateClinicRequest(BaseModel):
    name: str
    slug: str
    google_calendar_id: str
    phone_number: str
    admin_email: EmailStr
    admin_password: str
    personel_email: Optional[EmailStr] = None
    personel_password: Optional[str] = None


@router.post("/clinics", response_model=ClinicListItem, status_code=status.HTTP_201_CREATED)
async def create_clinic(req: CreateClinicRequest, db: AsyncSession = Depends(get_async_session)):
    # Create clinic
    clinic = Clinic(
        name=req.name,
        slug=req.slug,
        google_calendar_id=req.google_calendar_id,
        phone_number=req.phone_number,
        is_active=True,
    )
    db.add(clinic)
    await db.commit()
    await db.refresh(clinic)

    # Create admin user for clinic
    password_helper = PasswordHelper()
    admin_user = User(
        email=req.admin_email.lower(),
        hashed_password=password_helper.hash(req.admin_password),
        role="admin",
        clinic_id=clinic.id,
        is_active=True,
        is_verified=True,
    )
    db.add(admin_user)
    
    user_count = 1
    
    # Create personel user if provided
    if req.personel_email and req.personel_password:
        personel_user = User(
            email=req.personel_email.lower(),
            hashed_password=password_helper.hash(req.personel_password),
            role="personel",
            clinic_id=clinic.id,
            is_active=True,
            is_verified=True,
        )
        db.add(personel_user)
        user_count = 2
    
    await db.commit()

    return ClinicListItem(
        id=clinic.id,
        name=clinic.name,
        slug=clinic.slug,
        is_active=clinic.is_active,
        phone_number=clinic.phone_number,
        admin_email=admin_user.email,
        user_count=user_count,
    )


class UpdateClinicStatusRequest(BaseModel):
    is_active: bool


@router.put("/clinics/{clinic_id}/status", status_code=status.HTTP_204_NO_CONTENT)
async def update_clinic_status(clinic_id: int, req: UpdateClinicStatusRequest, db: AsyncSession = Depends(get_async_session)):
    result = await db.execute(select(Clinic).where(Clinic.id == clinic_id))
    clinic = result.unique().scalar_one_or_none()
    if not clinic:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found")
    clinic.is_active = bool(req.is_active)
    db.add(clinic)
    await db.commit()
    return None


# -------------------
# Users Management
# -------------------
class UserListItem(BaseModel):
    id: str
    email: EmailStr
    role: str
    is_active: bool
    is_verified: bool
    clinic_name: Optional[str]
    clinic_id: Optional[int] = None
    full_name: Optional[str] = None
    phone_number: Optional[str] = None


@router.get("/users", response_model=List[UserListItem])
async def list_users(db: AsyncSession = Depends(get_async_session)):
    result = await db.execute(select(User).options(joinedload(User.clinic)))
    users = result.unique().scalars().all()
    items: List[UserListItem] = []
    for u in users:
        items.append(UserListItem(
            id=str(u.id),
            email=u.email,
            role=u.role,
            is_active=u.is_active,
            is_verified=u.is_verified,
            clinic_name=u.clinic.name if u.clinic else None,
            clinic_id=u.clinic_id,
            full_name=u.full_name,
            phone_number=u.phone_number,
        ))
    return items


class ResetPasswordRequest(BaseModel):
    new_password: str


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(user_id: str, req: ResetPasswordRequest, db: AsyncSession = Depends(get_async_session)):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.unique().scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    password_helper = PasswordHelper()
    user.hashed_password = password_helper.hash(req.new_password)
    db.add(user)
    await db.commit()
    return None


# -------------------
# Superadmin Management
# -------------------
class CreateSuperadminRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: Optional[str] = None
    phone_number: Optional[str] = None


@router.post("/superadmins", response_model=UserListItem, status_code=status.HTTP_201_CREATED)
async def create_superadmin(req: CreateSuperadminRequest, db: AsyncSession = Depends(get_async_session)):
    # Check if superadmin already exists
    result = await db.execute(select(User).where(User.email == req.email.lower()))
    existing_user = result.unique().scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu email adresi zaten kullanımda."
        )

    password_helper = PasswordHelper()
    superadmin = User(
        email=req.email.lower(),
        hashed_password=password_helper.hash(req.password),
        full_name=req.full_name,
        phone_number=req.phone_number,
        role="superadmin",
        is_active=True,
        is_verified=True,
        is_superuser=True,
        clinic_id=None,  # Superadmin'ler kliniğe bağlı değil
    )
    
    db.add(superadmin)
    await db.commit()
    await db.refresh(superadmin)

    return UserListItem(
        id=str(superadmin.id),
        email=superadmin.email,
        role=superadmin.role,
        is_active=superadmin.is_active,
        is_verified=superadmin.is_verified,
        clinic_name=None,
    )


@router.delete("/superadmins/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_superadmin(user_id: str, db: AsyncSession = Depends(get_async_session)):
    result = await db.execute(select(User).where(User.id == user_id, User.role == "superadmin"))
    superadmin = result.unique().scalar_one_or_none()
    if not superadmin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Superadmin not found")

    await db.delete(superadmin)
    await db.commit()
    return None




# -------------------
# Analytics Endpoints
# -------------------
class AnalyticsStats(BaseModel):
    total_appointments: int = 0
    total_calls: int = 0
    total_sms: int = 0
    total_cost: float = 0.0


class ClinicStats(BaseModel):
    clinic_id: int
    clinic_name: str
    appointments: int = 0
    calls: int = 0
    sms: int = 0
    total_cost: float = 0.0


@router.get("/analytics/stats", response_model=AnalyticsStats)
async def get_analytics_stats(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    clinic_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_async_session)
):
    """Genel analitik istatistikleri"""
    # TODO: Gerçek appointment ve call verilerini implement et
    return AnalyticsStats(
        total_appointments=0,
        total_calls=0,
        total_sms=0,
        total_cost=0.0
    )


@router.get("/analytics/clinic-stats", response_model=List[ClinicStats])
async def get_clinic_stats(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_async_session)
):
    """Klinik bazlı analitik istatistikleri"""
    # Klinikleri getir
    clinics_result = await db.execute(select(Clinic))
    clinics = clinics_result.scalars().all()
    
    stats = []
    for clinic in clinics:
        # TODO: Gerçek appointment ve call verilerini implement et
        stats.append(ClinicStats(
            clinic_id=clinic.id,
            clinic_name=clinic.name,
            appointments=0,
            calls=0,
            sms=0,
            total_cost=0.0
        ))
    
    return stats


# -------------------
# Logs Endpoints
# -------------------
class LogEntry(BaseModel):
    timestamp: datetime
    level: str
    clinic_name: Optional[str] = None
    message: str
    details: Optional[str] = None


@router.get("/logs", response_model=List[LogEntry])
async def get_system_logs(
    limit: int = Query(100, le=1000),
    level: Optional[str] = Query(None),
    clinic_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_async_session)
):
    """Sistem loglarını getir"""
    # TODO: Gerçek log implementasyonu için logging sistemi kurulmalı
    # Şimdilik örnek loglar döndürüyoruz
    sample_logs = [
        LogEntry(
            timestamp=datetime.now() - timedelta(minutes=5),
            level="INFO",
            clinic_name="İstanbul Klinik",
            message="Yeni randevu oluşturuldu",
            details="Randevu ID: 12345"
        ),
        LogEntry(
            timestamp=datetime.now() - timedelta(minutes=10),
            level="WARNING",
            clinic_name="Ankara Klinik",
            message="Telefon araması başarısız",
            details="Numara: +90555123456"
        ),
        LogEntry(
            timestamp=datetime.now() - timedelta(minutes=15),
            level="ERROR",
            clinic_name="İzmir Klinik",
            message="SMS gönderimi başarısız",
            details="Hata kodu: 500"
        ),
    ]
    
    return sample_logs[:limit]

