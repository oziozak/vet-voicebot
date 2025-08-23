import logging
import json
import re
import asyncio
from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Dial
from sqlalchemy.ext.asyncio import AsyncSession
from urllib.parse import quote_plus

# Kendi modüllerimiz
from agent import LangChainAgent
from database import get_async_session, find_user_by_phone, get_user_pets, load_emergency_target
from app_utils import (  # app.py'deki yardımcıları taşıyacağımız varsayımsal dosya
    build_action_url,
    build_gather_verb,
    cache_set_speech,
    cache_get_speech,
    _normalize_caller_phone,
    verify_twilio
)
from api.dependencies import get_clinic_ctx_from_request

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Twilio Voice"])
agent = LangChainAgent()

ONAY_RE = re.compile(r"\b(evet|onaylıyorum|onay veriyorum|tamamdır)\b", re.I)


@router.post("/voice")
async def voice_webhook(request: Request, db: AsyncSession = Depends(get_async_session)):
    await verify_twilio(request)
    form_data = await request.form()
    caller_phone_number = form_data.get("From")
    clinic = await get_clinic_ctx_from_request(request, db=db)
    logger.info(f"Gelen arama: {caller_phone_number} -> Klinik: {clinic.id}")

    greeting_message = f"Merhaba, {clinic.id} kliniğine hoş geldiniz. Size nasıl yardımcı olabilirim?"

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

    user = await find_user_by_phone(db, caller_phone_number) if caller_phone_number else None
    if user and user.full_name:
        greeting_message = f"Merhaba {user.full_name}, hoş geldiniz! Size nasıl yardımcı olabilirim?"

    vr = VoiceResponse()
    vr.append(build_gather_verb(say_text=greeting_message, caller_phone=caller_phone_number, clinic_id=clinic.id))
    return Response(content=str(vr), media_type="application/xml")


@router.post("/handle-speech")
async def handle_speech(request: Request):
    await verify_twilio(request)
    caller_phone = request.query_params.get("caller_phone")
    clinic_id = request.query_params.get("clinic_id")
    form = await request.form()
    if not caller_phone:
        caller_phone = form.get("From")

    call_sid = form.get("CallSid", "unknown")
    user_text: str | None = form.get("SpeechResult")

    if user_text:
        cache_set_speech(call_sid, user_text)

    vr = VoiceResponse()
    vr.say("Bir saniye, kontrol ediyorum...", language="tr-TR")
    redirect_url = build_action_url("/handle-speech-stage2", caller_phone, clinic_id)
    joiner = "&" if "?" in redirect_url else "?"
    redirect_url = f"{redirect_url}{joiner}call_sid={quote_plus(call_sid)}"
    vr.redirect(redirect_url, method="POST")
    return Response(content=str(vr), media_type="application/xml")


@router.post("/handle-speech-stage2")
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
        agent_status = result.get("status")
        logger.info(f"<- Agent cevabı: '{agent_reply}' (Klinik: {clinic.id})")
    except Exception as e:
        logger.error(f"❌ Agent stage2 hata: {e}", exc_info=True)
        agent_reply = "Şu an yanıt veremiyorum, birazdan tekrar deneyelim mi?"
        agent_status = "error"

    vr = VoiceResponse()

    if agent_status == "emergency":
        phone, sip = await load_emergency_target(db, clinic)

        if sip:
            vr.say(agent_reply, language="tr-TR")
            dial = Dial()
            dial.sip(sip)  # <Sip>sip:...</Sip>
            vr.append(dial)
            logger.info(f"📞 Arama SIP'e yönlendiriliyor: {sip}")
        elif phone:
            vr.say(agent_reply, language="tr-TR")
            vr.dial(phone)  # <Dial>+90...</Dial>
            logger.info(f"📞 Arama PSTN'e yönlendiriliyor: {phone}")
        else:
            logger.error(f"❌ Acil numara/sip bulunamadı (clinic={clinic.id})")
            vr.say(
                "Acil durumunuzu anladım ancak sistemde kayıtlı acil hat yok. "
                "Lütfen kliniğin acil hattını doğrudan arayınız.", language="tr-TR"
            )
            vr.hangup()

        return Response(content=str(vr), media_type="application/xml")  # ✅ early return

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

@router.post("/confirm-stage2")
async def confirm_stage2(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Arayanın 'Evet onaylıyorum' gibi yanıtlarından sonra tetiklenir.
    - Agent zincirinde create_appointment tool'u çalışır.
    - Gerçek randevu oluşturma işi arka planda yapılır (kullanıcı beklemez).
    - Twilio'ya hızlı bir yanıt (Say + Gather) dönülür.
    """
    await verify_twilio(request)
    form = await request.form()
    clinic = await get_clinic_ctx_from_request(request, db=db)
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



# Not: app.py içindeki diğer yardımcı fonksiyonları (build_gather_verb vb.)
# app_utils.py gibi yeni bir dosyaya taşıyıp buradan import etmen en iyisi olur.