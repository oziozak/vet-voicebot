from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from typing import List, Optional
from api.dependencies import get_clinic_ctx_from_request
from schemas import ClinicCtx
from database import get_async_session, Service, ClinicServicePrice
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


@router.get("/{clinic_slug}/services", response_model=List[ServiceRead])
async def get_all_services(
        clinic_slug: str,
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
        db: AsyncSession = Depends(get_async_session)):
    """Veritabanındaki tüm hizmetleri ve fiyatlarını listeler."""
    result = await db.execute(
        select(ClinicServicePrice)
        .options(selectinload(ClinicServicePrice.service))
        .join(Service)
        .filter(ClinicServicePrice.clinic_id == int(clinic.id))
        .order_by(Service.service_name)
    )
    clinic_prices = result.unique().scalars().all()

    # Service bilgilerini de döndür
    services_data = []
    for price in clinic_prices:
        service = price.service
        services_data.append(ServiceRead(
            id=service.id,
            service_name=service.service_name,
            price_for_cats=price.price_for_cats,
            price_for_dogs=price.price_for_dogs,
            price_for_birds=price.price_for_birds,
            price_for_reptilians=price.price_for_reptilians,
            price_for_rodents=price.price_for_rodents,
            price_for_exotic_animals=price.price_for_exotic_animals
        ))

    return services_data


@router.post("/{clinic_slug}/services", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
async def create_service(
        clinic_slug: str,
    service_data: ServiceCreate,
    clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
    db: AsyncSession = Depends(get_async_session)):

    """Yeni bir hizmet oluşturur."""
    # Önce hizmetin katalogda olup olmadığını kontrol et
    result = await db.execute(select(Service).filter(Service.service_name == service_data.service_name))
    service = result.scalar_one_or_none()

    if not service:
        # Katalogda yoksa önce kataloga ekle
        service = Service(service_name=service_data.service_name)
        db.add(service)
        await db.commit()
        await db.refresh(service)

    # Bu klinik için fiyat kaydı var mı kontrol et
    result = await db.execute(
        select(ClinicServicePrice).filter(
            ClinicServicePrice.clinic_id == int(clinic.id),
            ClinicServicePrice.service_id == service.id
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu hizmet için kliniğinizde zaten fiyat kaydı var."
        )

    # Yeni fiyat kaydı oluştur
    new_price = ClinicServicePrice(
        clinic_id=int(clinic.id),
        service_id=service.id,
        price_for_cats=service_data.price_for_cats,
        price_for_dogs=service_data.price_for_dogs,
        price_for_birds=service_data.price_for_birds,
        price_for_reptilians=service_data.price_for_reptilians,
        price_for_rodents=service_data.price_for_rodents,
        price_for_exotic_animals=service_data.price_for_exotic_animals
    )
    db.add(new_price)
    await db.commit()
    await db.refresh(new_price)

    return ServiceRead(
        id=service.id,
        service_name=service.service_name,
        price_for_cats=new_price.price_for_cats,
        price_for_dogs=new_price.price_for_dogs,
        price_for_birds=new_price.price_for_birds,
        price_for_reptilians=new_price.price_for_reptilians,
        price_for_rodents=new_price.price_for_rodents,
        price_for_exotic_animals=new_price.price_for_exotic_animals
    )


@router.put("/{clinic_slug}/services/{service_id}", response_model=ServiceRead)
async def update_service(clinic_slug: str, service_id: int, service_data: ServiceUpdate, db: AsyncSession = Depends(get_async_session)):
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


@router.delete("/{clinic_slug}/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service(clinic_slug: str, service_id: int, db: AsyncSession = Depends(get_async_session)):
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