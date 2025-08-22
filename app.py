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
import time
import re
import json
import asyncio
from typing import Optional, Dict, Any
from fastapi import FastAPI, Request, Depends, HTTPException, status, APIRouter
from fastapi.responses import Response, HTMLResponse, RedirectResponse, JSONResponse
from fastapi_users.authentication import AuthenticationBackend
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.request_validator import RequestValidator
from sqlalchemy.ext.asyncio import AsyncSession
from urllib.parse import quote_plus

# Kendi modüllerimiz
from agent import LangChainAgent
from schemas import UserRead, UserUpdate
from appointment_service import find_future_events, ClinicCtx, default_clinic_ctx, fetch_available_slots
import logger_config
from database import create_tables, User, get_async_session, find_user_by_phone, get_user_pets, find_clinic_by_slug, find_clinic_by_twilio_number
from auth import auth_backend, fastapi_users, google_oauth_client
from scheduler import initialize_scheduler
from settings import settings

logger_config.setup_logging()
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Klinik API"])
agent = LangChainAgent()
templates = Jinja2Templates(directory="templates")
validator = RequestValidator(settings.TWILIO_AUTH_TOKEN)
ONAY_RE = re.compile(r"\b(evet|onaylıyorum|onay veriyorum|tamamdır)\b", re.I)
SPEECH_CACHE_TTL_SEC = 180
SPEECH_CACHE: dict[str, dict] = {}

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
def _normalize_caller_phone(s: str | None, fallback: str | None = None) -> str | None:
    """Query'den gelen '+' boşluğa dönüşebiliyor; formdaki From'u tercih et.
    Boşlukları kırp, başı '+' değil ve rakamla başlıyorsa '+' ekle."""
    s = (s or "").strip()
    if (not s) and fallback:
        s = (fallback or "").strip()
    if s and s[0].isdigit():  # örn. ' 9055...' gibi durumlar
        s = "+" + s
    return s or None

def build_action_url(path: str, caller_phone: str | None, clinic_id: str|None) -> str:

    if not path.startswith("/"):
        path = "/" + path
    params = []
    if caller_phone: params.append(f"caller_phone={quote_plus(caller_phone)}")
    if clinic_id: params.append(f"clinic_id={quote_plus(clinic_id)}")

    query_string = "&".join(params)
    return f"{path}?{query_string}" if query_string else path

def build_gather_verb(say_text: str | None = None,
                      caller_phone: str | None = None,
                      clinic_id: str|None = None,
                      next_path: str = "/handle-speech",
                      speech_timeout: str = "auto",) -> Gather:
    action_url = build_action_url(next_path, caller_phone, clinic_id)
    g = Gather(
        input="speech",
        #action="/handle-speech",
        action=action_url,
        method="POST",
        speech_timeout="auto",
        language="tr-TR",
        barge_in=True
    )
    if say_text:
        g.say(say_text, language="tr-TR")
    return g

def cache_set_speech(call_sid: str, text: str) -> str|None:
    SPEECH_CACHE[call_sid] = {"text": text, "ts": time.time()}

def cache_get_speech(call_sid: str) -> str|None:
    item = SPEECH_CACHE.get(call_sid)
    if not item:
        return None
    if time.time() - item["ts"] > SPEECH_CACHE_TTL_SEC:
        SPEECH_CACHE.pop(call_sid, None)
        return None
    return item["text"]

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

def _get_clinic_cfg_by_slug(slug: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    settings.CLINIC_CONFIGS içinden slug bulur (opsiyonel).
    Tanımlı değilse None döner.
    """
    cfgs = getattr(settings, "CLINIC_CONFIGS", None)
    if not cfgs or not slug:
        return None
    return cfgs.get(slug)

def _resolve_slug_by_phone(to_number: Optional[str]) -> Optional[str]:
    """
    settings.CLINIC_PHONE_MAP içinden telefon -> slug map (opsiyonel).
    """
    mp = getattr(settings, "CLINIC_PHONE_MAP", None)
    if not mp or not to_number:
        return None
    return mp.get(to_number)

def _clinic_from_cfg(slug: str, cfg: Dict[str, Any]) -> ClinicCtx:
    """
    Bir konfig dict'inden ClinicCtx üretir.
    """
    return ClinicCtx(
        id=slug,
        calendar_id=cfg.get("calendar_id"),
        timezone=cfg.get("timezone", getattr(settings, "CALENDAR_TIMEZONE", "Europe/Istanbul")),
        working_hours_start=int(cfg.get("working_hours_start", settings.WORKING_HOURS_START)),
        working_hours_end=int(cfg.get("working_hours_end", settings.WORKING_HOURS_END)),
        slot_minutes=int(cfg.get("slot_minutes", getattr(settings, "DEFAULT_SLOT_MINUTES", 30))),
    )

async def get_clinic_ctx_from_request(request: Request, db: AsyncSession) -> ClinicCtx:
    """
    Çözüm sırası:
      1) URL path param: {clinic_slug}
      2) Query/Header: ?clinic_id= veya X-Clinic-ID
      3) (Twilio) aranan numara (To) -> slug
      4) Fallback: default_clinic_ctx()
    """
    clinic_model: Optional[ClinicCtx] = None
    # 1) path param
    slug = request.path_params.get("clinic_slug")
    if slug:
        clinic_model = await find_clinic_by_slug(db, slug)

    # 2. Adım: Twilio 'To' numarasından bulmayı dene (Sesli aramalar için)
    if not clinic_model:
        try:
            form_data = await request.form()
            to_number = form_data.get("To")
            if to_number:
                clinic_model = await find_clinic_by_twilio_number(db, to_number)
        except Exception:
            pass  # Form verisi yoksa (örn: GET isteği) devam et

    # 3. Adım: Eğer veritabanından bir klinik bulunduysa, onun bilgilerinden Ctx oluştur
    if clinic_model:
        logger.info(f"Klinik bağlamı veritabanından bulundu: {clinic_model.name}")
        return ClinicCtx(
            id=str(clinic_model.id),  # ID'yi string'e çevirmek daha güvenli
            calendar_id=clinic_model.google_calendar_id,
            timezone=clinic_model.timezone,
            working_hours_start=clinic_model.working_hours_start.hour,
            working_hours_end=clinic_model.working_hours_end.hour,
            slot_minutes=clinic_model.appointment_duration_minutes,
        )

    # 4. Adım: Hiçbir şey bulunamazsa, son çare olarak varsayılanı kullan (settings'ten)
    logger.warning("Klinik bağlamı bulunamadı, varsayılan (default) kullanılıyor.")
    return default_clinic_ctx()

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
    to_number = form_data.get("To")  # aranan numara
    caller_phone_number = form_data.get("From")  # Twilio'dan gelen arayan numara
    call_sid = form_data.get("CallSid")
    clinic = await get_clinic_ctx_from_request(request, db=db)
    logger.info(f"Gelen arama: {caller_phone_number}")

    greeting_message = f"Merhaba, {clinic.id} kliniğine hoş geldiniz . Size nasıl yardımcı olabilirim?"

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
    #vr.append(build_gather_verb(greeting_message))  # action = "/handle-speech"
    vr.append(build_gather_verb(say_text=greeting_message, caller_phone=caller_phone_number, clinic_id=clinic.id))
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
    clinic_id = request.query_params.get("clinic_id")
    form = await request.form()
    if not caller_phone:
        caller_phone = form.get("From")

    call_sid = form.get("CallSid", "unknown")
    log = logging.LoggerAdapter(logger, extra={"call_sid": call_sid, "caller": caller_phone})

    user_text: Optional[str] = form.get("SpeechResult")
    log.info("-> Twilio Transkripti: %r", user_text)

    if user_text and ONAY_RE.search(user_text):
        vr = VoiceResponse()
        vr.say("Onayınız alındı, randevunuzu oluşturuyorum.", language="tr-TR")

        cache_set_speech(call_sid, user_text)  # stage2 kullanacak
        redirect_url = build_action_url("/confirm-stage2", caller_phone, clinic_id)
        join = "&" if "?" in redirect_url else "?"
        redirect_url = f"{redirect_url}{join}call_sid={quote_plus(call_sid)}"
        vr.redirect(redirect_url, method="POST")
        return Response(content=str(vr), media_type="application/xml")

    if user_text:
        cache_set_speech(call_sid, user_text)

    vr = VoiceResponse()
    vr.say("Bir saniye, kontrol ediyorum...", language="tr-TR")

    # stage2'ye geç – state'i taşı
    redirect_url = build_action_url("/handle-speech-stage2", caller_phone, clinic_id)
    # CallSid'i de ekle ki stage2 cache'ten çeksin
    join = "&" if "?" in redirect_url else "?"
    redirect_url = f"{redirect_url}{join}call_sid={quote_plus(call_sid)}"

    vr.redirect(redirect_url, method="POST")
    return Response(content=str(vr), media_type="application/xml")



@app.post("/handle-speech-stage2")
async def handle_speech_stage2(request: Request, db: AsyncSession = Depends(get_async_session)):
    await verify_twilio(request)
    q = request.query_params
    form = await request.form()
    caller_phone = _normalize_caller_phone(q.get("caller_phone"), fallback=form.get("From"))
    clinic = await get_clinic_ctx_from_request(request=request, db=db)  # Bu fonksiyon clinic_id'yi query'den bulacaktır.
    call_sid = q.get("call_sid")  # stage1'de geçtik
    user_text = cache_get_speech(call_sid) if call_sid else None
    logger.info("stage2 user_text: %r", user_text)

    user_context = ""
    try:
        if caller_phone:
            user = await find_user_by_phone(db, caller_phone)
            if user:
                pets = await get_user_pets(db, user.id)
                user_context_obj = {
                    "owner": {
                        "full_name": user.full_name,
                        "email": user.email,
                        "phone": user.phone_number,
                    },
                    "pets": [{"name": p.pet_name, "species": (p.species or "")} for p in pets],
                }
                user_context = json.dumps(user_context_obj, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"user_context hazırlanırken hata: {e}")

    try:
        result = await agent.run(user_input=user_text or "", user_context=user_context, clinic=clinic)
        agent_reply = (result or {}).get("output") or "Devam etmek ister misiniz?"
        logger.info(f"<- Agent cevabı: '{agent_reply}' (Klinik: {clinic.id})")
    except Exception as e:
        logger.error(f"❌ Agent stage2 hata: {e}", exc_info=True)
        agent_reply = "Şu an yanıt veremiyorum, birazdan tekrar deneyelim mi?"

    vr = VoiceResponse()
    vr.append(
        build_gather_verb(
            say_text=agent_reply,
            caller_phone=caller_phone,
            clinic_id=clinic.id,
            next_path="/handle-speech",  # bir tur daha
            speech_timeout="auto",
        )
    )
    return Response(content=str(vr), media_type="application/xml")

@app.post("/confirm-stage2")
async def confirm_stage2(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Arayanın 'Evet onaylıyorum' gibi yanıtlarından sonra tetiklenir.
    - Agent zincirinde create_appointment tool'u çalışır.
    - Gerçek randevu oluşturma işi arka planda yapılır (kullanıcı beklemez).
    - Twilio'ya hızlı bir yanıt (Say + Gather) dönülür.
    """
    await verify_twilio(request)
    form = await request.form()
    clinic = await get_clinic_ctx_from_request(request)
    caller_phone = form.get("From")
    call_sid = form.get("CallSid", "unknown")
    user_text = form.get("SpeechResult", "")

    log = logging.LoggerAdapter(logger, extra={"call_sid": call_sid, "caller": caller_phone})
    log.info("✅ Onay aşaması başlatıldı: %r", user_text)

    # Konuşmayı cache’e koy (gerekirse)
    cache_set_speech(call_sid, user_text)

    # Randevu oluşturmayı arka plana at
    async def background_finalize():
        try:
            result = await agent.run(user_input=user_text, user_context="finalize", clinic=clinic)
            logger.info(f"Finalize sonucu: {result}")
        except Exception as e:
            logger.error(f"❌ Finalize sırasında hata: {e}", exc_info=True)

    asyncio.create_task(background_finalize())

    # Kullanıcıya hızlı bir yanıt dön
    vr = VoiceResponse()
    vr.say("Randevunuzu oluşturuyorum, birazdan SMS ile bilgilendirileceksiniz.", language="tr-TR")
    vr.append(build_gather_verb("Başka bir konuda yardımcı olabilir miyim?"))
    return Response(content=str(vr), media_type="application/xml")

@router.get("/{clinic_slug}/slots", summary="Belirli bir gün için müsait slotları listeler")
async def list_available_slots(request: Request, day: str, db: AsyncSession = Depends(get_async_session)):
    """
    Bir kliniğin belirtilen gündeki tüm müsait randevu saatlerini döndürür.
    Tarih formatı: YYYY-MM-DD
    """
    clinic = await get_clinic_ctx_from_request(request, db=db)
    slots = await fetch_available_slots(clinic, day)
    return {"clinic_id": clinic.id, "day": day, "available_slots": slots}

# ... (Mevcut /api/v1/appointments endpoint'inizi de bu yeni router'a taşıyıp {clinic_slug} ekleyebilirsiniz) ...

# FastAPI uygulamasına yeni router'ı ekle
app.include_router(router)


