import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

# Kendi modüllerimiz
from scheduler import initialize_scheduler
from observability import configure_logging
from database import create_tables, engine, Base
from settings import settings
from rate_limiting import setup_rate_limiting
from exception_handlers import setup_exception_handlers
from api.routers import router_auth, dashboard, services, clinics, superadmin, superadmin_templates

# Logging'i en başta yapılandır
configure_logging()
logger = logging.getLogger(__name__)

# Log environment mode
logger.info(f"Application starting in {settings.APP_ENV} mode")
if settings.DEBUG:
    logger.warning("DEBUG mode is enabled - do not use in production!")

# Voice router'ını güvenli şekilde import et
try:
    from api.routers import voice as voice_router
    logger.info("Voice router başarıyla import edildi")
except Exception as e:
    logger.error(f"Voice router import edilemedi: {e}")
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
    # Cleanup database connections
    await engine.dispose()
    logger.info("Database connections disposed.")

app = FastAPI(
    title="Vet Sesli Asistan API",
    description="Veteriner klinikleri için sesli asistan ve randevu yönetim sistemi.",
    version="1.0.0",
    lifespan=lifespan,
    # Disable docs in production for security
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# CORS (Cross-Origin Resource Sharing) settings from environment
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Clinic-Slug", "X-Request-ID"],
)

# Setup rate limiting to protect against abuse
setup_rate_limiting(app)

# Setup global exception handlers to prevent information leakage
setup_exception_handlers(app)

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

# Health check endpoint for load balancers and monitoring
@app.get("/health", tags=["Health"])
async def health_check():
    """
    Health check endpoint for load balancers and monitoring.
    Returns 200 OK if the application is running.
    """
    return {
        "status": "healthy",
        "environment": settings.APP_ENV,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)