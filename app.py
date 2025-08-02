import logging
from fastapi import FastAPI, Request, Depends, HTTPException, status
from fastapi.responses import Response, HTMLResponse, RedirectResponse, JSONResponse
from fastapi_users.authentication import AuthenticationBackend
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from twilio.twiml.voice_response import VoiceResponse, Gather

# Kendi modüllerimiz
from agent import LangChainAgent
from schemas import UserRead, UserUpdate
from appointment_service import find_future_events
import logger_config
from database import create_tables, User
from auth import auth_backend, fastapi_users, google_oauth_client, SECRET

logger_config.setup_logging()
logger = logging.getLogger(__name__)
agent = LangChainAgent()
templates = Jinja2Templates(directory="templates")

class CustomAuthBackend(AuthenticationBackend):
    async def login(self, strategy, user: User) -> Response:
        # Bu, fastapi-users'ın oturum çerezini oluşturan standart login metodudur.
        # Bize çerezi içeren bir Response nesnesi döndürür.
        response = await super().login(strategy, user)

        # Biz bu standart yanıtı alıp, üzerine yönlendirme bilgisi ekliyoruz.
        # Bu sayede hem çerez ayarlanır hem de kullanıcı yönlendirilir.
        response.status_code = status.HTTP_302_FOUND
        response.headers["Location"] = "/dashboard"
        return response

    async def logout(self, strategy, user: User, request: Request) -> Response:
        await super().logout(strategy, user, request)
        # Çıkış yapıldıktan sonra ana sayfaya yönlendir.
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)

custom_auth_backend = CustomAuthBackend(
    name="jwt",
    transport=auth_backend.transport,
    get_strategy=auth_backend.get_strategy,
)


# Uygulama başlangıcında veritabanı tablolarını oluşturan fonksiyon
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Uygulama başlangıç süreci (lifespan) başlıyor...")
    await create_tables()
    logger.info("Veritabanı tabloları kontrol edildi/oluşturuldu.")
    # --- YENİ EKLENEN DEBUG KODU ---
    print("--- KAYITLI API ROTALARI ---")
    for route in app.routes:
        if hasattr(route, "path"):
            print(f"Path: {route.path}, Name: {route.name}")
    print("--------------------------")
    # --- DEBUG KODUNUN SONU ---

    yield
    logger.info("Uygulama kapanış süreci (lifespan) tamamlandı.")

# --- FastAPI ve Agent Kurulumu ---
app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    lifespan=lifespan
)


# Bu üç satır, /login, /logout, /auth/google/authorize, /users/me gibi
# onlarca hazır adresi (endpoint) uygulamamıza ekler.
# Auth Router'lar artık bizim özel backend'imizi kullanıyor ---
app.include_router(
    fastapi_users.get_auth_router(custom_auth_backend), prefix="/auth/jwt", tags=["auth"]
)

app.include_router(
    fastapi_users.get_oauth_router(google_oauth_client, custom_auth_backend, SECRET),
    prefix="/auth/google",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

# Bu fonksiyon, sadece 'admin' veya 'personel' rolündeki kullanıcıların
# devam etmesine izin veren bir güvenlik katmanı görevi görür.
async def get_current_personel_user(user: User = Depends(fastapi_users.current_user(active=True))):
    allowed_roles = ["admin", "personel"]
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code= status.HTTP_403_FORBIDDEN,
            detail="Bu sayfaya erişim yetkiniz bulunmamaktadır."
        )
    return user

# Örnek korumalı endpoint (sadece giriş yapanlar erişebilir)
@app.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(get_current_personel_user)):
    """
   Sadece 'admin' veya 'personel' rolüne sahip, giriş yapmış aktif
   kullanıcıların erişebileceği bir sayfa.
   """
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})

# --- YÖNETİM PANELİ İÇİN YENİ API ENDPOINT'LERİ ---
@app.get("/api/v1/appointments", response_class=JSONResponse)
async def list_all_future_appointments(user : User = Depends(get_current_personel_user)):
    """
    Yönetim paneli için, sisteme kayıtlı TÜM gelecek randevuları listeler.
    Sadece 'admin' veya 'personel' rolündeki kullanıcılar erişebilir.
    """
    all_events = await find_future_events()
    return {"appointments": all_events}

# --- MEVCUT SESLİ ASİSTAN ROTALARI ---
@app.get("/", response_class=HTMLResponse)
def read_root():
    """API'nin çalışıp çalışmadığını kontrol etmek için basit bir endpoint."""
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


@app.post("/voice")
async def voice_webhook():
    """Arama geldiğinde TwiML ile cevap vererek konuşmayı başlatır."""
    response = VoiceResponse()

    # Twilio'ya konuşmayı dinlemesini, bitince metne çevirip /handle-speech adresine yollamasını söyle
    gather = response.gather(
        input='speech',
        action='/handle-speech',
        method='POST',
        speech_timeout='auto',
        language='tr-TR',
        barge_in=True,
    )

    gather.say("Merhaba, ben Veti. Size nasıl yardımcı olabilirim?", language="tr-TR")
    response.append(gather)

    return Response(content=str(response), media_type="application/xml")


@app.post("/handle-speech")
async def handle_speech(request: Request):
    """Twilio'nun <Gather> ile yakaladığı metni işler ve konuşma döngüsünü devam ettirir."""

    form_data = await request.form()
    user_text = form_data.get('SpeechResult', '')

    logging.info(f"-> Twilio Transkripti: '{user_text}'")

    response = VoiceResponse()

    if user_text:
        # Metni LangChain ajanına gönder
        agent_response_data = await agent.run(user_text)
        agent_text_response = agent_response_data.get('output', 'Üzgünüm, bir sorun oluştu.')

        logging.info(f"<- Ajanın Cevabı: '{agent_text_response}'")

        gather = Gather(
            input='speech',
            action='/handle-speech',
            method='POST',
            speech_timeout='auto',
            language='tr-TR',
            bargeIn=True
        )
        # Ajanın cevabını kullanıcıya sesli olarak oku
        gather.say(agent_text_response, language="tr-TR")
        response.append(gather)
    else:
        # Twilio bir şey duyamadıysa
        # Konuşma döngüsünü devam ettirmek için tekrar dinlemeye başla
        gather = response.gather(
            input='speech',
            action='/handle-speech',
            method='POST',
            speech_timeout='auto',
            language='tr-TR',
            barge_in=True,
        )
        gather.say("Üzgünüm, sizi anlayamadım. Lütfen tekrar dener misiniz?", language="tr-TR")
        response.append(gather)

    return Response(content=str(response), media_type="application/xml")

