"""
app.py — Twilio Voice webhook akışı (refactor edilmiş)

BU SÜRÜM NE YAPIYOR?
--------------------
1) Dinamik action URL ve state korunumu
   - Yeni yardımcılar: `build_action_url()` ve `build_gather()`
   - /voice ve /handle-speech rotalarında Gather oluştururken `action` her turda
     `caller_phone` query'siyle birlikte set edilir. Böylece arayanın numarası
     (ve varsa kullanıcı bağlamı) konuşmanın sonraki turlarında kaybolmaz.

2) Kod tekrarını azaltma
   - `Gather` objesi iki farklı yerde (ilk karşılama ve konuşma döngüsü)
     tekrarlanmıyor; tek bir helper ile üretiliyor.

3) Temizlik
   - Kullanılmayan `from urllib import request` import’u kaldırıldı.

KULLANIM AKIŞI
--------------
- Twilio, /voice webhook’unu çağırır.
  - `From` parametresi alınır ve `caller_phone` olarak saklanır.
  - (Opsiyonel) Veritabanından bu numaraya ait kullanıcı varsa selamlama kişiselleştirilir.
  - `build_gather()` çağrısı ile `action=/handle-speech?caller_phone=...` olacak şekilde TwiML döner.

- Kullanıcının konuşması Twilio tarafından /handle-speech’e iletilir.
  - Query’den `caller_phone` tekrar okunur (state korunur).
  - Konuşma içeriği (SpeechResult) boşsa tekrar gather açılır.
  - Konuşma içeriği doluysa, burada ajan mantığını çalıştırıp yanıt verebilir,
    ardından yine `build_gather()` ile bir sonraki tur için beklemeye geçilir.

ÖNEMLİ NOTLAR
-------------
- Bu dosya, Twilio tarafındaki IVR döngüsünün “state”ini query üzerinden korur.
- Ajan entegrasyonunu (LangChainAgent vs.) `# TODO` ile işaretlenen blokta bağlayın.
- DB’de telefon numarası E.164 formatında tutuluyorsa (önerilir), gelen `From`
  değerini normalize etmeyi düşünebilirsiniz (örn. boşluk/ayraç temizliği).

"""

import logging
import inspect
import json
from typing import Optional
from fastapi import FastAPI, Request, Depends, HTTPException, status
from fastapi.responses import Response, HTMLResponse, RedirectResponse, JSONResponse
from fastapi_users.authentication import AuthenticationBackend
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.request_validator import RequestValidator
from sqlalchemy.ext.asyncio import AsyncSession

# Kendi modüllerimiz
from agent import LangChainAgent
from schemas import UserRead, UserUpdate
from appointment_service import find_future_events
import logger_config
from database import create_tables, User, get_async_session, find_user_by_phone, get_user_pets
from auth import auth_backend, fastapi_users, google_oauth_client
from scheduler import initialize_scheduler
from settings import settings

logger_config.setup_logging()
logger = logging.getLogger(__name__)
agent = LangChainAgent()
templates = Jinja2Templates(directory="templates")
validator = RequestValidator(settings.TWILIO_AUTH_TOKEN)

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


async def verify_twilio(request: Request) -> None:
    if not settings.TWILIO_VERIFY_SIGNATURE:
        return
    signature = request.headers.get("X-Twilio-Signature")
    # Tam URL (Twilio hangi URL’e POST ettiyse o)
    path_and_query = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    url = settings.PUBLIC_BASE_URL.rstrip("/") + path_and_query

    form = dict((await request.form()).items())
    if not validator.validate(url, form, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


# Uygulama başlangıcında veritabanı tablolarını oluşturan fonksiyon
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Uygulama başlangıç süreci (lifespan) başlıyor...")
    await create_tables()
    logger.info("Veritabanı tabloları kontrol edildi/oluşturuldu.")
    initialize_scheduler()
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
    fastapi_users.get_oauth_router(google_oauth_client, custom_auth_backend, settings.SECRET),
    prefix="/auth/google",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)
# ---------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------
def build_gather_verb(say_text: str | None = None) -> Gather:
    g = Gather(
        input="speech",
        action="/handle-speech",
        method="POST",
        speech_timeout="auto",
        language="tr-TR",
        barge_in=True
    )
    if say_text:
        g.say(say_text, language="tr-TR")
    return g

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
async def voice_webhook(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Twilio'nun ilk çaldığı endpoint.
    - Arayan numarasını alır (From).
    - Varsa veritabanından kullanıcı bulup kişiselleştirilmiş selamlama yapar.
    - `caller_phone` state'ini action URL'e ekleyerek Gather döner.
    """
    await verify_twilio(request)
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    caller_phone_number = form_data.get("From")  # Twilio'dan gelen arayan numara
    logger.info(f"Gelen arama: {caller_phone_number}")

    greeting_message = "Merhaba, ben Veti. Size nasıl yardımcı olabilirim?"

    try:
        # get_async_session dependency generator, FastAPI içinde yield eder;
        # burada explicit await/generate yerine request lifecycle’a güveniyoruz.
        user = await find_user_by_phone(db, caller_phone_number) if caller_phone_number else None
        if user and getattr(user, "full_name", None):
            pets = await get_user_pets(db, user.id)
            if not pets:
                greeting_message = f"Merhaba {user.full_name}, hoş geldiniz! Size nasıl yardımcı olabilirim?"
            elif len(pets) == 1:
                greeting_message = f"Merhaba {user.full_name}. {pets[0].pet_name} için nasıl yardımcı olabilirim?"
            elif len(pets) > 1:
                names = ", ".join(p.pet_name for p in pets)
                greeting_message = f"Merhaba {user.full_name}. Evcil dostlarınız {names}. Hangisi için yardımcı olayım?"
    except Exception as e:
        logger.warning(f"Kişiselleştirme sırasında hata: {e}")

    vr = VoiceResponse()
    vr.append(build_gather_verb(greeting_message))  # action = "/handle-speech"
    return Response(content=str(vr), media_type="application/xml")


@app.post("/handle-speech")
async def handle_speech(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Twilio Gather callback endpoint'i.
    - query'den `caller_phone` state'ini korur.
    - SpeechResult boşsa tekrar Gather açar.
    - Doluyken: (TODO) Ajanla işleyip konuşmayı sürdürür, tekrar Gather döner.
    """

    await verify_twilio(request)
    caller_phone = request.query_params.get("caller_phone")
    form = await request.form()
    if not caller_phone:
        caller_phone = form.get("From")

    call_sid = form.get("CallSid", "unknown")
    log = logging.LoggerAdapter(logger, extra={"call_sid": call_sid, "caller": caller_phone})

    user_text: Optional[str] = form.get("SpeechResult")
    log.info("-> Twilio Transkripti: %r", user_text)

    if not user_text:
        vr = VoiceResponse()
        vr.append(build_gather_verb("Üzgünüm, sizi duyamadım. Lütfen tekrar eder misiniz?"))
        return Response(content=str(vr), media_type="application/xml")

    user_context = ""
    try:
        if caller_phone:
            user = await find_user_by_phone(db, caller_phone)
            if user:
                pets = await get_user_pets(db, user.id)
                user_context_obj = {
                    "owner" : {
                        "full_name": user.full_name,
                        "email": user.email,
                        "phone": user.phone_number,
                    },
                    "pets":[{"name": p.pet_name, "species": (p.species or "")} for p in pets],
                }
                user_context = json.dumps(user_context_obj, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"user_context hazırlanırken hata: {e}")
    # 2) (Opsiyonel) Ajan cevabı üret — burada kendi ajan entegrasyonunu bağla
    # ------------------------------------------------------------------
    # ÖRNEK SKELET (projendeki gerçek çağrıyı buraya koy):
    #
    # agent = LangChainAgent()  # Eğer singleton/dependency ise buna göre düzenle
    # agent_reply = await agent.run(user_text, caller_phone=caller_phone)
    #
    # Şimdilik basit echo ile devam ediyoruz:
    try:
        result = await agent.run(user_input=user_text, user_context=user_context)
        agent_reply = (result or {}).get("output") or "Kısa bir bilgi rica edebilir miyim?"
        logger.info(f"<- Agent cevabı: '{agent_reply}'")

    except Exception as e:
        logger.error(f"❌ Agent çalışırken hata: {e}", exc_info=True)
        agent_reply = "Şu an yanıt veremiyorum, birazdan tekrar deneyelim mi?"
    # ------------------------------------------------------------------

    # 3) Ajan yanıtını söyle ve bir tur daha konuşma topla
    vr = VoiceResponse()
    #vr.say(agent_reply, language="tr-TR")
    #vr.append(build_gather_verb())  # tekrar dinle (action="/handle-speech")
    vr.append(build_gather_verb(say_text=agent_reply))  # agent_reply'ı parametre olarak verin, eğer akış kesilirse hata burada
    return Response(content=str(vr), media_type="application/xml")

