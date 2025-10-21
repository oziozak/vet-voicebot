import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

# Kendi modüllerimiz
from scheduler import initialize_scheduler
from observability import configure_logging
from database import create_tables, engine, Base
from api.routers import router_auth, dashboard, services, clinics, superadmin, superadmin_templates

# Logging'i en başta yapılandır
configure_logging()
logger = logging.getLogger(__name__)

# Voice router'ını güvenli şekilde import et
try:
    from api.routers import voice as voice_router
    logger.info("✅ Voice router başarıyla import edildi")
except Exception as e:
    logger.error(f"❌ Voice router import edilemedi: {e}")
    voice_router = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Uygulama başlangıcında çalışacak kod
    logger.info("Uygulama başlangıç süreci (lifespan) başlıyor...")
    # Zamanlayıcıyı başlat
    initialize_scheduler()
    yield
    # Uygulama kapanışında çalışacak kod
    logger.info("Uygulama kapanış süreci (lifespan) tamamlandı.")

app = FastAPI(
    title="Vet Sesli Asistan API",
    description="Veteriner klinikleri için sesli asistan ve randevu yönetim sistemi.",
    version="1.0.0",
    lifespan=lifespan
)

# CORS (Cross-Origin Resource Sharing) ayarları - Basit hal
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Auth router'ını anasayfada çalışacak şekilde prefix olmadan ekliyoruz.
app.include_router(router_auth.router, prefix="", tags=["Authentication and Pages"])

# API endpoint'lerini /api/v1 prefix'i ile ekliyoruz
app.include_router(dashboard.router, prefix="/api/v1", tags=["Dashboard API"])
app.include_router(services.router, prefix="/api/v1", tags=["Services API"])
app.include_router(clinics.router, prefix="/api/v1", tags=["Clinic API"])
# Voice router'ını güvenli şekilde ekle
if voice_router is not None:
    app.include_router(voice_router.router)
    logger.info("✅ Voice router başarıyla eklendi")
else:
    logger.error("❌ Voice router eklenemedi - import hatası")
# Superadmin API - prefix ile ekliyoruz
app.include_router(superadmin.router, prefix="/superadmin")
# Superadmin Template routes - prefix ile ekliyoruz
app.include_router(superadmin_templates.router, prefix="/superadmin")
# voice_router ile ilgili satır buradan tamamen kaldırıldı.

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)