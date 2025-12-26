import logging
import json
import re
from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Dial
from sqlalchemy.ext.asyncio import AsyncSession
from urllib.parse import quote_plus

# Kendi modüllerimiz
from agent import LangChainAgent
from database import (
    get_async_session, 
    find_user_by_phone, 
    get_user_pets, 
    load_emergency_target,
    find_clinic_by_twilio_number,
    Clinic,
    ConversationLog,
)
from app_utils import (
    build_action_url,
    build_gather_verb,
    cache_set_speech,
    cache_get_speech,
    cache_get_value,
    cache_set_value,
    _normalize_caller_phone
)
from context import user_call_context
from settings import settings
from schemas import ClinicCtx
from sqlalchemy import select
from langchain_core.messages import HumanMessage, AIMessage

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Twilio Voice"])

# Agent'ı lazy loading ile yükle
try:
    agent = LangChainAgent()
    logger.info("✅ LangChainAgent başarıyla yüklendi")
except Exception as e:
    logger.error(f"❌ LangChainAgent yüklenemedi: {e}")
    agent = None

ONAY_RE = re.compile(r"\b(evet|onaylıyorum|onay veriyorum|tamamdır)\b", re.I)


@router.get("/voice/test")
async def voice_test():
    """Test endpoint - Twilio webhook'unun çalışıp çalışmadığını kontrol etmek için"""
    vr = VoiceResponse()
    vr.say("Test başarılı! Sesli asistan çalışıyor.", language="tr-TR")
    return Response(content=str(vr), media_type="application/xml")


@router.post("/voice")
async def voice_webhook(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Twilio'dan gelen ilk webhook - Aramayı karşılar
    """
    logger.info("🚀 voice_webhook fonksiyonu başladı")
    
    vr = VoiceResponse()  # Hata durumları için VoiceResponse'u başta tanımla
    
    try:
        logger.info(f"🔧 DEBUG modu: {settings.DEBUG}")
        
        # Form verilerini al
        try:
            form_data = await request.form()
            caller_phone_number = form_data.get("From")
            called_number = form_data.get("To")
            
            logger.info(f"📞 Arayan: {caller_phone_number}")
            logger.info(f"📞 Aranan: {called_number}")
            logger.info(f"📝 Form data keys: {list(form_data.keys())}")
            
            if not called_number:
                logger.error("❌ Called number (To) bulunamadı")
                raise ValueError("Called number (To) bulunamadı")
                
        except Exception as e:
            logger.error(f"❌ Form verileri okunamadı: {e}", exc_info=True)
            vr.say("Üzgünüm, arama bilgilerinizi alamadım. Lütfen tekrar arayın.", language="tr-TR")
            return Response(content=str(vr), media_type="application/xml")
        
        # Kliniği bul
        clinic = None
        try:
            logger.debug(f"🔍 DB ARAMASI İÇİN KULLANILAN NUMARA: '{called_number}' (Tırnak içine dikkat!)")
            logger.info(f"🔍 Klinik aranıyor: {called_number}")
            clinic_model = await find_clinic_by_twilio_number(db, called_number)
            
            if clinic_model:
                clinic = ClinicCtx(
                    id=str(clinic_model.id),
                    name=clinic_model.name,
                    slug=clinic_model.slug,
                    working_hours_start=clinic_model.working_hours_start.hour,
                    working_hours_end=clinic_model.working_hours_end.hour,
                    appointment_duration_minutes=clinic_model.appointment_duration_minutes,
                    timezone=clinic_model.timezone,
                    calendar_id=clinic_model.google_calendar_id
                )
                logger.info(f"✅ Klinik bulundu: {clinic.name} (ID: {clinic.id})")
            else:
                logger.warning(f"⚠️ Klinik bulunamadı: {called_number}")
                # Fallback: Default klinik kullan
                from schemas import default_clinic_ctx
                clinic = default_clinic_ctx()
                logger.info(f"⚠️ FALLBACK: Default klinik kullanılıyor: {clinic.id}")
                
        except Exception as e:
            logger.error(f"❌ Klinik bulma hatası: {e}", exc_info=True)
            # Fallback
            from schemas import default_clinic_ctx
            clinic = default_clinic_ctx()
            logger.warning(f"⚠️ FALLBACK (hata): Default klinik kullanılıyor: {clinic.id}")

        # Karşılama mesajını hazırla
        clinic_name = getattr(clinic, "name", None) or f"Klinik {clinic.id}"
        greeting_message = f"Merhaba, {clinic_name}'e hoş geldiniz. Size nasıl yardımcı olabilirim?"

        # Kullanıcıyı tanı ve mesajı kişiselleştir
        try:
            user = await find_user_by_phone(db=db, phone_number=caller_phone_number, clinic_id=int(clinic.id)) if caller_phone_number else None
            
            if user and getattr(user, "full_name", None):
                pets = await get_user_pets(db=db, user_id=user.id, clinic_id=int(clinic.id))
                
                if not pets:
                    greeting_message = f"Merhaba {user.full_name}, hoş geldiniz! Size nasıl yardımcı olabilirim?"
                elif len(pets) == 1:
                    greeting_message = f"Merhaba {user.full_name}. {pets[0].pet_name} için nasıl yardımcı olabilirim?"
                elif len(pets) > 1:
                    names = ", ".join(p.pet_name for p in pets)
                    greeting_message = f"Merhaba {user.full_name}. Evcil dostlarınız {names}. Hangisi için yardımcı olayım?"
                    
                logger.info(f"👤 Kullanıcı tanındı: {user.full_name} ({pets} hayvan)")
            else:
                logger.info(f"👤 Yeni arayan: {caller_phone_number}")
                
        except Exception as e:
            logger.warning(f"⚠️ Kişiselleştirme sırasında hata: {e}")

        # Gather ile kullanıcıdan konuşma al
        logger.info(f"📢 Karşılama mesajı: {greeting_message}...")
        vr.append(build_gather_verb(
            say_text=greeting_message, 
            caller_phone=caller_phone_number, 
            clinic_id=clinic.id
        ))
        
        return Response(content=str(vr), media_type="application/xml")
    
    except Exception as e:
        logger.error(f"❌ Voice webhook genel hatası: {e}", exc_info=True)
        vr = VoiceResponse()
        vr.say("Üzgünüm, şu anda teknik bir sorun yaşıyorum. Lütfen daha sonra tekrar arayın.", language="tr-TR")
        return Response(content=str(vr), media_type="application/xml")


@router.post("/handle-speech")
async def handle_speech(request: Request):
    """
    Kullanıcının konuşmasını alır ve stage2'ye yönlendirir
    """
    logger.info("📝 handle-speech çağrıldı")
    
    # Form verilerini al
    form_data = await request.form()
    
    caller_phone = request.query_params.get("caller_phone")
    clinic_id = request.query_params.get("clinic_id")
    if not caller_phone:
        caller_phone = form_data.get("From")

    call_sid = form_data.get("CallSid", "unknown")
    user_text: str | None = form_data.get("SpeechResult")

    logger.info(f"🗣️ Kullanıcı: '{user_text}'")

    if user_text:
        cache_set_speech(call_sid, user_text)

    vr = VoiceResponse()
    redirect_url = build_action_url("/handle-speech-stage2", caller_phone, clinic_id)
    joiner = "&" if "?" in redirect_url else "?"
    redirect_url = f"{redirect_url}{joiner}call_sid={quote_plus(call_sid)}"
    vr.redirect(redirect_url, method="POST")
    return Response(content=str(vr), media_type="application/xml")


@router.post("/handle-speech-stage2")
async def handle_speech_stage2(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Agent'ı çalıştırır ve yanıt verir
    """
    logger.info("🤖 handle-speech-stage2 çağrıldı")
    
    # Form verilerini al
    form_data = await request.form()
    
    q = request.query_params
    caller_phone = _normalize_caller_phone(q.get("caller_phone"), fallback=form_data.get("From"))
    
    # Clinic ID'yi query'den al
    clinic_id_str = q.get("clinic_id")
    if not clinic_id_str:
        logger.error("❌ clinic_id query parametresi eksik!")
        vr = VoiceResponse()
        vr.say("Üzgünüm, klinik bilgisi bulunamadı.", language="tr-TR")
        return Response(content=str(vr), media_type="application/xml")
    
    # Clinic bilgilerini DB'den yükle
    try:
        # Eğer clinic_id_str 'default' ise, direkt default clinic'i kullan
        if clinic_id_str == 'default':
            from schemas import default_clinic_ctx
            clinic = default_clinic_ctx()
            logger.info(f"✅ Default clinic kullanılıyor: {clinic.id}")
        else:
            # Numeric clinic_id için DB'den yükle
            result = await db.execute(select(Clinic).filter(Clinic.id == int(clinic_id_str)))
            clinic_model = result.scalar_one_or_none()
            
            if not clinic_model:
                raise ValueError(f"Clinic ID {clinic_id_str} bulunamadı")
            
            clinic = ClinicCtx(
                id=str(clinic_model.id),
                name=clinic_model.name,
                slug=clinic_model.slug,
                phone_number=clinic_model.twilio_phone_number,
                working_hours_start=clinic_model.working_hours_start.hour,
                working_hours_end=clinic_model.working_hours_end.hour,
                appointment_duration_minutes=clinic_model.appointment_duration_minutes,
                timezone=clinic_model.timezone,
                calendar_id=clinic_model.google_calendar_id
            )
            logger.info(f"✅ Clinic yüklendi: {clinic.name}")
    except Exception as e:
        logger.error(f"❌ Clinic yüklenirken hata: {e}")
        from schemas import default_clinic_ctx
        clinic = default_clinic_ctx()
    
    call_sid = q.get("call_sid")
    user_text = cache_get_speech(call_sid) if call_sid else None
    logger.info(f"📝 Kullanıcı metni: '{user_text}'")

    # User context hazırla
    user_context_str = ""
    user = None
    try:
        # Default clinic için clinic_id'yi None olarak geç
        clinic_id_for_user = None if clinic.id == 'default' else int(clinic.id)
        user = await find_user_by_phone(db, caller_phone, clinic_id=clinic_id_for_user) if caller_phone else None
        pets = await get_user_pets(db, user.id, clinic_id_for_user) if user else []

        user_context_data = {
            "owner": {
                "phone": caller_phone,
                "full_name": user.full_name if user else None,
                "email": user.email if user else None,
            },
            "pets": [{"name": p.pet_name, "species": p.species} for p in pets],
            "is_known_customer": user is not None
        }
        user_context_str = json.dumps(user_context_data, ensure_ascii=False)
        logger.info(f"👤 User context: {user_context_str}")
    except Exception as e:
        logger.warning(f"user_context hazırlanırken hata: {e}")

    # Agent'ı çağırmadan önce arayanın telefon numarasını bağlama "yazıyoruz"
    user_context_token = user_call_context.set({
        "caller_phone": caller_phone,
        "call_sid": call_sid
    })

    vr = VoiceResponse()
    try:
        if agent is None:
            raise Exception("LangChainAgent yüklenemedi")

        # Step A: Load per-session chat history from Redis and convert to LangChain messages
        raw_history = cache_get_value(call_sid, "chat_history") if call_sid else None
        history_items = raw_history if isinstance(raw_history, list) else []
        chat_history = []
        for item in history_items:
            if not isinstance(item, dict):
                continue
            role = (item.get("role") or "").lower()
            content = item.get("content") or ""
            if not content:
                continue
            if role in ("human", "user"):
                chat_history.append(HumanMessage(content=content))
            elif role in ("ai", "assistant"):
                chat_history.append(AIMessage(content=content))

        # Step B: Load last 3 conversation summaries as long-term memory
        long_term_memory = ""
        if user is not None:
            clinic_id_for_logs = 1 if clinic.id == "default" else int(clinic.id)
            stmt = (
                select(ConversationLog)
                .where(
                    ConversationLog.user_id == user.id,
                    ConversationLog.clinic_id == clinic_id_for_logs,
                )
                .order_by(ConversationLog.created_at.desc())
                .limit(3)
            )
            res = await db.execute(stmt)
            logs = res.unique().scalars().all()
            if logs:
                parts = []
                for log in logs:
                    if log.summary:
                        parts.append(f"- {log.summary}")
                long_term_memory = "\n".join(parts)
        
        logger.info("🤖 Agent çalıştırılıyor...")
        result = await agent.run(
            user_input=user_text or "",
            clinic=clinic,
            chat_history=chat_history,
            long_term_memory=long_term_memory,
            user_context=user_context_str,
        )
        agent_reply = (result or {}).get("output") or "Devam etmek ister misiniz?"
        agent_status = result.get("status")
        logger.info(f"🤖 Agent yanıtı: '{agent_reply[:100]}...' (status: {agent_status})")

        # Step D: Append and persist chat history back to Redis
        if call_sid:
            new_history = list(history_items)
            if user_text:
                new_history.append({"role": "human", "content": user_text})
            if agent_reply:
                new_history.append({"role": "ai", "content": agent_reply})
            # Keep last 20 messages
            if len(new_history) > 20:
                new_history = new_history[-20:]
            cache_set_value(call_sid, "chat_history", new_history)

        if agent_status == "emergency":
            phone, sip = await load_emergency_target(db, clinic)
            if sip:
                vr.say(agent_reply, language="tr-TR")
                dial = Dial()
                dial.sip(sip)
                vr.append(dial)
                logger.info(f"📞 Arama SIP'e yönlendiriliyor: {sip}")
            elif phone:
                vr.say(agent_reply, language="tr-TR")
                vr.dial(phone)
                logger.info(f"📞 Arama PSTN'e yönlendiriliyor: {phone}")
            else:
                logger.error(f"❌ Acil numara/sip bulunamadı (clinic={clinic.id})")
                vr.say(
                    "Acil durumunuzu anladım ancak sistemde kayıtlı acil hat yok. Lütfen kliniğin acil hattını doğrudan arayınız.",
                    language="tr-TR")
                vr.hangup()

        else:  # Normal akış
            vr.append(build_gather_verb(say_text=agent_reply, caller_phone=caller_phone, clinic_id=clinic.id))

    except Exception as e:
        logger.error(f"❌ Agent stage2 hata: {e}", exc_info=True)
        agent_reply = "Şu an yanıt veremiyorum, birazdan tekrar deneyelim mi?"
        vr.append(build_gather_verb(say_text=agent_reply, caller_phone=caller_phone, clinic_id=clinic_id_str))

    finally:
        # Bağlamı temizle
        user_call_context.reset(user_context_token)

    return Response(content=str(vr), media_type="application/xml")