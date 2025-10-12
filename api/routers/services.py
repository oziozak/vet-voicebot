from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Optional

from database import get_async_session, Service
from api.dependencies import get_current_personel_user

# Pydantic şemaları (verinin nasıl görüneceğini ve doğrulanacağını tanımlar)
from pydantic import BaseModel


# --- Pydantic Modelleri ---

# Temel hizmet alanları (hem oluşturma hem de okuma için ortak)
class ServiceBase(BaseModel):
    service_name: str
    price_for_cats: Optional[str] = None
    price_for_dogs: Optional[str] = None
    price_for_birds: Optional[str] = None
    price_for_reptilians: Optional[str] = None
    price_for_rodents: Optional[str] = None
    price_for_exotic_animals: Optional[str] = None


# Yeni bir hizmet oluştururken kullanılacak model
class ServiceCreate(ServiceBase):
    pass


# Bir hizmeti güncellerken kullanılacak model (tüm alanlar opsiyonel)
class ServiceUpdate(BaseModel):
    service_name: Optional[str] = None
    price_for_cats: Optional[str] = None
    price_for_dogs: Optional[str] = None
    price_for_birds: Optional[str] = None
    price_for_reptilians: Optional[str] = None
    price_for_rodents: Optional[str] = None
    price_for_exotic_animals: Optional[str] = None


# API'dan veri okurken (döndürürken) kullanılacak model
class ServiceRead(ServiceBase):
    id: int

    class Config:
        orm_mode = True  # SQLAlchemy modelinden Pydantic modeline otomatik dönüşüm sağlar


# --- API Router ---

router = APIRouter(
    #prefix="/api/v1",
    tags=["Services"],
    dependencies=[Depends(get_current_personel_user)]  # Bu endpoint'leri koru
)


@router.get("/services", response_model=List[ServiceRead])
async def get_all_services(db: AsyncSession = Depends(get_async_session)):
    """Veritabanındaki tüm hizmetleri ve fiyatlarını listeler."""
    result = await db.execute(select(Service).order_by(Service.id))
    services = result.scalars().all()
    return services


@router.post("/services", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
async def create_service(service_data: ServiceCreate, db: AsyncSession = Depends(get_async_session)):
    """Yeni bir hizmet oluşturur."""
    # Aynı isimde bir hizmetin zaten var olup olmadığını kontrol et
    result = await db.execute(select(Service).filter(Service.service_name == service_data.service_name))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu hizmet adı zaten mevcut."
        )

    new_service = Service(**service_data.dict())
    db.add(new_service)
    await db.commit()
    await db.refresh(new_service)
    return new_service


@router.put("/services/{service_id}", response_model=ServiceRead)
async def update_service(service_id: int, service_data: ServiceUpdate, db: AsyncSession = Depends(get_async_session)):
    """ID'si verilen bir hizmeti günceller."""
    result = await db.execute(select(Service).filter(Service.id == service_id))
    service_to_update = result.scalar_one_or_none()

    if not service_to_update:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{service_id} ID'li hizmet bulunamadı."
        )

    # Gelen verideki dolu alanları güncelle
    update_data = service_data.dict(exclude_unset=True)
    for key, value in update_data.items():
        setattr(service_to_update, key, value)

    await db.commit()
    await db.refresh(service_to_update)
    return service_to_update


@router.delete("/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service(service_id: int, db: AsyncSession = Depends(get_async_session)):
    """ID'si verilen bir hizmeti siler."""
    result = await db.execute(select(Service).filter(Service.id == service_id))
    service_to_delete = result.scalar_one_or_none()

    if not service_to_delete:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{service_id} ID'li hizmet bulunamadı."
        )

    await db.delete(service_to_delete)
    await db.commit()
    return None  # 204 status kodu ile body gönderilmez