# DOSYA: main.py (voice_router OLMADAN SON HALİ)

import logging
from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import time
from fastapi.responses import JSONResponse
# Kendi modüllerimiz
from scheduler import initialize_scheduler
from observability import configure_logging
from database import create_tables, engine, Base
from api.routers import router_auth, dashboard, services, clinics, voice as voice_router
from settings import settings

# Logging'i en başta yapılandır
configure_logging()
logger = logging.getLogger(__name__)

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

# CORS (Cross-Origin Resource Sharing) ayarları
origins = [
    "http://localhost",
    "http://localhost:8080",
    "http://localhost:3000",
    settings.PUBLIC_BASE_URL,
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()

    # İstek detaylarını logla
    logger.info(f"İstek başladı: {request.method} {request.url.path}")

    try:
        response = await call_next(request)
        process_time = time.time() - start_time
        # Yanıt detaylarını logla
        logger.info(
            f"İstek tamamlandı: {request.method} {request.url.path} - "
            f"Status: {response.status_code} - Süre: {process_time:.4f}s"
        )
        return response
    except Exception as e:
        process_time = time.time() - start_time
        # HATA DURUMUNU DETAYLI LOGLA
        logger.exception(
            f"İstekte HATA oluştu: {request.method} {request.url.path} - Süre: {process_time:.4f}s - Hata: {e}"
        )
        # 500 hatası için standart bir JSON yanıtı dönebilirsiniz
        return JSONResponse(
            status_code=500,
            content={"detail": "Sunucuda beklenmedik bir hata oluştu."},
        )


# === LOGLAMA MIDDLEWARE'İ SONU ===

# Auth router'ını anasayfada çalışacak şekilde prefix olmadan ekliyoruz.
app.include_router(router_auth.router, prefix="", tags=["Authentication and Pages"])

# API endpoint'lerini /api/v1 prefix'i ile ekliyoruz
app.include_router(dashboard.router, prefix="/api/v1", tags=["Dashboard API"])
app.include_router(services.router, prefix="/api/v1", tags=["Services API"])
app.include_router(clinics.router, prefix="/api/v1", tags=["Clinic API"])
app.include_router(voice_router.router)
# voice_router ile ilgili satır buradan tamamen kaldırıldı.

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)