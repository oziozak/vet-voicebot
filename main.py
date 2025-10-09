# main.py

import logging
from fastapi import FastAPI
from contextlib import asynccontextmanager
from fastapi.responses import HTMLResponse

# Kendi modüllerimiz
import logger_config
from database import create_tables
from scheduler import initialize_scheduler
from api.routers import voice, clinics, dashboard, services # DİKKAT: auth router'ını aşağıda ayrıca ekliyoruz
from services.appointment_service import default_clinic_ctx, fetch_available_slots, find_future_events, ClinicCtx
# auth.py içindeki router'ları da import et
from api.routers.router_auth import router as auth_router


# Kurulum
logger_config.setup_logging()
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    #logger.info("Uygulama başlangıç süreci (lifespan) başlıyor...")
    #await create_tables()
    #logger.info("Veritabanı tabloları kontrol edildi/oluşturuldu.")
    initialize_scheduler()
    yield
    logger.info("Uygulama kapanış süreci (lifespan) tamamlandı.")

# --- FastAPI Kurulumu ---
app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    lifespan=lifespan
)

# --- Router'ları Ana Uygulamaya Dahil Et ---
app.include_router(voice.router)
app.include_router(clinics.router)
app.include_router(auth_router)
app.include_router(dashboard.router)
app.include_router(services.router)

@app.get("/", response_class=HTMLResponse)
def read_root():
    html_content = """
        <html>
            <head><title>Veti Asistan</title><script src="https://cdn.tailwindcss.com"></script></head>
            <body class="bg-gray-100 flex items-center justify-center h-screen">
                <div class="text-center">
                    <h1 class="text-4xl font-bold text-gray-800 mb-4">Veteriner Asistanı API</h1>
                    <p class="text-gray-600 mb-8">Devam etmek için lütfen giriş yapın.</p>
                    <a href="/auth/google/authorize" class="bg-indigo-600 text-white font-bold py-3 px-6 rounded-lg hover:bg-indigo-700 transition duration-300">
                        Google ile Giriş Yap
                    </a>
                </div>
            </body>
        </html>
        """
    return HTMLResponse(content=html_content)