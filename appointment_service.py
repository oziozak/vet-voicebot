import asyncio
import datetime
import pytz
import json

from settings import settings
from openai import AsyncOpenAI
from typing_extensions import Optional
from googleapiclient.errors import HttpError
import logging
from google.oauth2 import service_account
from googleapiclient.discovery import build
from utils import format_datetime_for_speech, is_valid_email
import uuid
from dotenv import load_dotenv
from database import ensure_idempotent, SessionLocal, find_user_by_email_for_sms
from notifications import send_sms
from slot_cache import get_cached_slots, set_cached_slots, drop_slot
import re
from tenacity import retry, stop_after_attempt, wait_random_exponential, retry_if_exception_type, before_sleep_log



load_dotenv()
logger = logging.getLogger(__name__)


logger.info(f"📄 Using service account file: {settings.GOOGLE_APPLICATION_CREDENTIALS}")

credentials = service_account.Credentials.from_service_account_file(
    settings.GOOGLE_APPLICATION_CREDENTIALS,
    scopes=settings.SCOPES
)

retry_google = retry(
stop=stop_after_attempt(settings.RETRY_MAX_ATTEMPTS),
    wait=wait_random_exponential(multiplier=settings.RETRY_MIN, max=settings.RETRY_MAX),
    retry=retry_if_exception_type(HttpError),
    reraise=True,
    before_sleep=before_sleep_log(logger, logging.WARNING),
)

calendar_service = build("calendar", "v3", credentials=credentials)

def _http_status(err:(Exception))-> int|None:
    return getattr(getattr(err, "resp", None), "status", None)

_EMAIL_RE = re.compile(r"\(([^()@\s]+@[^()\s]+)\)")

async def _sms_to_owner(owner_email: Optional[str], body: str) -> None:
    """Owner e-mail → DB’den telefon bul ve SMS yolla."""
    if not settings.SEND_TRANSACTIONAL_SMS or not owner_email:
        return
    async with SessionLocal() as db:
        user = await find_user_by_email_for_sms(db, owner_email)
        if user and getattr(user, "phone_number", None):
            await send_sms(to_number=user.phone_number, body=body, fire_and_forget=True)

def _email_from_event(event: dict) -> Optional[str]:
    """Etkinlik açıklamasından (Sahip: İsim (mail)) e-postayı çek."""
    desc = (event or {}).get("description") or ""
    m = _EMAIL_RE.search(desc)
    return m.group(1) if m else None

async def create_calendar_event(summary: str, description: str, start_date: datetime.datetime,
                          end_date: datetime.datetime, attendees: list = None):
    """
       Creates a Google Calendar event.

       :param summary: Title of the event
       :param description: Event description
       :param start_date: Event start as datetime
       :param end_date: Event end as datetime
       :param attendees: List of dicts, e.g. [{'email': 'owner@example.com'}]
       :return: Created event object
       """

    event = {
        'summary': summary,
        'description': description,
        'start': {
            'dateTime': start_date.isoformat(),
            'timeZone': settings.CALENDAR_TIMEZONE,
        },
        'end': {
            'dateTime': end_date.isoformat(),
            'timeZone': settings.CALENDAR_TIMEZONE,
        },

        'reminders': {
            'useDefault': False,
            'overrides': [
                {'method': 'email', 'minutes': 24 * 60},
                {'method': 'popup', 'minutes': 30},
            ],
        },
    }

    # --- GELECEKTE AKTİF EDİLECEK BÖLÜM ---
    # Domain-Wide Delegation yetkisi alındığında bu blok aktif edilecek.
    # Bu sayede kullanıcılar etkinliğe resmi olarak davet edilir.
    #if attendees:
        #event['attendees'] = attendees

    created_event = await _insert_event_async(event)

    logger.info(f"✅ Event created: {created_event.get('htmlLink')}")
    return created_event

async def extract_data_from_text(user_text: str):
    """
    Uses GPT to parse free-form user text into structured appointment details:
    'appointment_date' (YYYY-MM-DD), 'appointment_time' (HH:MM),
    optional 'duration_minutes', 'service', and 'owner_email'.
    Returns a dict (or empty if parsing fails).
    """

    today_str = datetime.date.today().isoformat()
    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

    system_prompt = f"""
    Sen, veteriner kliniği asistanı konuşmalarını analiz eden bir yapay zekasın.
    Kullanıcının Türkçe metnini analiz ederek, isteğinin 'niyetini' ve ilgili 'detayları' içeren bir JSON objesi döndür.
    Bugünün tarihi: {today_str}.

    JSON Şeması:
    {{
      "intent": "Kullanıcının niyeti (yukarıdaki listeden biri)",
      "details": {{
        "full_name": "Kullanıcının adı (varsa)",
        "pet_name": "Hayvanın adı (varsa)",
        "species": "Hayvanın türü (kedi, köpek vb. varsa)",
        "service": "İstenen hizmet (muayene, kontrol, aşı vb.)",
        "appointment_date": "YYYY-AA-GG formatında randevu tarihi (göreceli ifadeleri çevir)",
        "appointment_time": "HH:MM formatında 24 saatlik randevu saati (göreceli ifadeleri çevir)",
        "owner_email": "Sahibin e-posta adresi (varsa, 'et' ve 'nokta' gibi kelimeleri çevir)"
        }}
    }}

    Kurallar:
     - Eğer metinde bir niyet veya detay yoksa, ilgili alanı boş string "" olarak ata.
    - Fiyat sorma niyetini ('price_query') doğru tespit et. Örn: "kedi muayenesi ne kadar?" -> "intent": "price_query".
    - Veda etme niyetini ('exit') doğru tespit et. Örn: "görüşürüz" -> "intent": "exit".
    - Diğer tüm kurallar (tarih, saat, e-posta çevirimi) geçerlidir.
    """


    response = await client.chat.completions.create(
        model=settings.OPENAI_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text}
        ],
        response_format={"type": "json_object"}
    )

    try:
        content = response.choices[0].message.content
        logger.debug(f"DEBUG: GPT JSON Response: {content}")  # GPT'nin ne döndürdüğünü görelim
        extracted = json.loads(content)
        return extracted
    except json.JSONDecodeError:
        logger.error("❌ JSON parsing failed: %s", response.choices[0].message.content)
        return None

async def schedule_event(user_id: uuid.UUID, pet_id: int, details: dict) -> dict:
    """
    SADECE takvimle ilgili işlemleri yapar. Kullanıcı ve hayvan bilgilerinin
    önceden oluşturulduğunu varsayar.
    """


    logger.info("ℹ️ Takvimde müsaitlik durumu kontrol ediliyor...")
    try:
        owner_email = details.get('owner_email')
        full_name = details.get('full_name')
        service = details.get('service')
        pet_name = details.get('pet_name')

        appointment_date = details["appointment_date"]
        appointment_time = details["appointment_time"]
        duration_minutes = details.get("duration_minutes", settings.DEFAULT_APPOINTMENT_DURATION_MINUTES)

        svc_raw = (details.get("service") or "Randevu").strip()
        summary_service_part = (
            "Veteriner Randevusu"
            if svc_raw.lower() in ("randevu", "randevusu")
            else f"{svc_raw.capitalize()} Randevusu"
        )
        pet_label = (details.get("pet_name") or "Evcil Dostunuz").strip().capitalize()

        summary = f"{pet_label} - {summary_service_part}"
        description = f"Sahip: {full_name or 'Belirtilmedi'} ({owner_email})\nHayvan: {pet_label}"


        start = datetime.datetime.fromisoformat(f"{appointment_date}T{appointment_time}")
        end = start + datetime.timedelta(minutes=duration_minutes)

        if settings.IDEMPOTENCY_ENABLED:
            key = f"{user_id}:{pet_id}:{start.isoformat()}"
            async with SessionLocal() as db:
                is_new = await ensure_idempotent(db, key)
            if not is_new:
                logger.info("⏭️ Duplicate create suppressed (key=%s)", key)
                return {"status": "success", "details": details}

        if await check_availability(start, end):
            event = await create_calendar_event(summary, description, start, end, attendees=[{'email': owner_email}])
            day_str = start.strftime("%Y-%m-%d")
            time_str = start.strftime("%H:%M")
            drop_slot(day_str, time_str)
            human = format_datetime_for_speech(f"{appointment_date}T{appointment_time}")
            service_label = (service or "randevu").strip().capitalize()
            owner = full_name or "Değerli müşterimiz"
            sms_body = f"Merhaba {owner}, {pet_name} için {human} tarihli {service_label} randevunuz oluşturuldu."
            await _sms_to_owner(owner_email, sms_body)
            return {"status": "success", "event_link": event.get("htmlLink"), "details": details}
        else:
            suggestion = await find_next_available_slot(start=start, duration_minutes=duration_minutes)
            if suggestion:
                suggested_start_time, suggested_end_time = suggestion
                return {"status": "suggestion", "suggested_slot": {"start": suggested_start_time.isoformat(),
                                                                   "end": suggested_end_time.isoformat()},
                        "details": details}
            return {"status": "unavailable", "details": details}

    except Exception as e:
        logger.error(f"❌ Randevu oluşturma sırasında kritik hata: {e}", exc_info=True)
        return {"status": "error", "message": "Bir hata oluştu."}

async def check_availability(start: datetime.datetime, end: datetime.datetime, verbose=True) -> bool:

    """
    returns True if the slot wanted by the user is available false otherwise
    """

    if settings.SLOT_CACHE_ENABLED:
        day_str = start.strftime("%Y-%m-%d")
        time_str = start.strftime("%H:%M")
        cached_slots = get_cached_slots(day_str)
        if cached_slots is not None:
            is_available = time_str in cached_slots
            logger.info(
                f"ℹ️ Slot durumu önbellekten kontrol edildi: {day_str} {time_str} -> {'müsait' if is_available else 'dolu'}")
            return is_available

    logger.info("ℹ️ Önbellekte veri bulunamadı, Google Calendar'a soruluyor...")

    try:
        tz = pytz.timezone(settings.CALENDAR_TIMEZONE) # RFC3339 format (required by google calendar api)
        if start.tzinfo is None:
            start = tz.localize(start)
        if end.tzinfo is None:
            end = tz.localize(end)

        all_events =  await _list_events_async(
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy='startTime'
            )

        events = all_events.get('items', [])

        if events:
            if verbose:
                logger.info(f"Conflict with {len(events)} event(s)")
            return False
        else:
            if verbose:
                logger.info("Slot is yours")
            return True

    except HttpError as e:
        logger.error(f"❌ Google Calendar HttpError (availability): {e}")
        return False
    except Exception as e:
        logger.error(f"❌ Availability check failed: {e}", exc_info=True)
        return False

async def find_next_available_slot(start: datetime.datetime, duration_minutes: int = settings.DEFAULT_APPOINTMENT_DURATION_MINUTES, max_hours_ahead: int = settings.APPOINTMENT_SEARCH_HOURS_AHEAD):

    """
    finds the next available slot, tries 30 minute intervals (intervals can be changed)
    """

    tz = pytz.timezone(settings.CALENDAR_TIMEZONE)
    start = tz.localize(start) if start.tzinfo is None else start
    step = datetime.timedelta(minutes=duration_minutes)

    for i in range(int((60 * max_hours_ahead) / duration_minutes)):
        end = start + step
        if await check_availability(start, end, verbose=False):
            return(start, end)
        start += step

    return None

async def confirm_suggested_event(suggestion: dict) -> dict:

    try:

        details = suggestion["details"]
        suggested_start_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["start"])
        suggested_end_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["end"])

        summary = f"Veteriner Randevusu - {details['service']}"
        description = f"{details['service']} randevusu, sahibinin e-postası {details['owner_email']}"

        # Domain-Wide Delegation'a geçince attendees parametresi tekrar eklenecek.
        event = await create_calendar_event(summary, description, suggested_start_time, suggested_end_time)
        logger.info("✅ Randevu oluşturuldu: %s", event.get("htmlLink"))

        return {
            "status": "confirmed",
            "event_link": event.get("htmlLink"),
        }

    except Exception as e:
        logger.error("❌ Error while confirming event:", e)
        return {
            "status": "error",
            "message": "Onaylı randevuyu oluştururken bir hata oluştu."
        }


async def handle_appointment_request(user_id: uuid.UUID, pet_id: int, details: dict) -> dict:
    """
    Ana yönlendirici. Gerekli ID'leri ve detayları alıp schedule_event'i çağırır.
    """
    # E-POSTA KONTROLÜ MANTIĞI ARTIK AGENT'TA OLDUĞU İÇİN BURADAN SİLİNDİ
    return await schedule_event(user_id, pet_id, details)


async def delete_calendar_event(event_id: str) -> bool:
    """Verilen event_id'ye sahip takvim etkinliğini siler."""
    try:
        old_event = await _delete_event_async(event_id)
        await _delete_event_async(event_id)
        logger.info(f"✅ Event with ID: {event_id} successfully deleted.")
        try:
            owner_email = _email_from_event(old_event)
            start_iso = (old_event or {}).get("start", {}).get("dateTime")
            start_human = format_datetime_for_speech(start_iso) if start_iso else "ilgili tarih"
            summary = (old_event or {}).get("summary", "Randevu")
            sms_body = f"Bilgi: '{summary}' {start_human} tarihli randevunuz iptal edilmiştir."
            await _sms_to_owner(owner_email, sms_body)
        except Exception:
            logger.warning("⚠️ SMS bilgilendirmesi gönderilemedi (delete).", exc_info=True)
        return True
    except HttpError as e:
        status = _http_status(e)
        if status == 404:
            logger.warning(f"ℹ️ Event {event_id} not found (already deleted).")
            return True  # idempotent kabul
        logger.error(f"❌ Calendar delete error (status={status}) for {event_id}: {e}")
        return False
    except Exception as e:
        logger.error(f"❌ Unexpected delete error for {event_id}: {e}", exc_info=True)
        return False

async def find_future_events(user_email: Optional[str] = None, keywords: list = None, target_date: str = None, target_time: str = None) -> list:
    """
    Gelecekteki takvim etkinliklerini arar.
    Eğer user_email verilirse, sadece o kullanıcıya ait etkinlikleri filtreler.
    Eğer user_email verilmezse, tüm gelecek etkinlikleri döndürür.
    Tarih veya saat verilirse, sonuçları bunlara göre daha da filtreler.
    """

    tz = pytz.timezone(settings.CALENDAR_TIMEZONE)
    now = datetime.datetime.now(tz)

    try:
        # Takvimdeki tüm gelecekteki etkinlikleri listele
        events_result = await _list_events_async(
            timeMin=now.isoformat(),
            singleEvents=True,
            orderBy='startTime'
        )

        all_future_events = events_result.get('items', [])
        logger.info(f"Takvimden toplam {len(all_future_events)} adet gelecek randevu çekildi.")

        if user_email:
            # 1. Sadece bu kullanıcıya ait olanları al
            cleaned_email = is_valid_email(user_email)
            owner_tag = f"({cleaned_email})"
            all_future_events = [
                event for event in all_future_events
                if owner_tag in event.get('description', '')
            ]

        # 2. Tarih verilmişse, tarihe göre filtrele
        if target_date:
            all_future_events = [
                event for event in all_future_events
                if event['start'].get('dateTime', '').startswith(target_date)
            ]

        # 3. Saat verilmişse, saate göre filtrele
        if target_date and target_time:
            target_dt_str = f"{target_date}T{target_time}"
            all_future_events = [
                event for event in all_future_events
                if event['start'].get('dateTime', '').startswith(target_dt_str)
            ]

        logger.info(f"ℹ️ Kriterlere uyan {len(all_future_events)} adet randevu bulundu.")
        return all_future_events

    except Exception as e:
        logger.error(f"❌ Gelecekteki etkinlikleri ararken hata oluştu: {e}")
        return []

async def get_event_details(event_id: str) -> Optional[dict]:
    """Verilen event_id'ye sahip takvim etkinliğinin detaylarını getirir."""

    try:
        event = await _get_event_async(event_id)
        return event
    except HttpError as e:
        status = _http_status(e)
        if status == 404:
            logger.warning(f"ℹ️ Event not found: {event_id}")
        else:
            logger.error(f"❌ Calendar get error (status={status}) for {event_id}: {e}")
        return None
    except Exception as e:
        logger.error(f"❌ Unexpected get_event_details error for {event_id}: {e}", exc_info=True)
        return None

async def update_calendar_event(event_id: str, new_start_time: datetime.datetime, new_end_time: datetime.datetime) -> dict|None:
    """
    Mevcut bir takvim etkinliğinin başlangıç ve bitiş zamanını günceller.
    """

    # Sadece değiştirilecek alanları içeren bir 'body' oluşturuyoruz.

    try:
        old_event = await get_event_details(event_id)
        new_event_body = {
            'start': {'dateTime': new_start_time.isoformat(), 'timeZone': settings.CALENDAR_TIMEZONE},
            'end': {'dateTime': new_end_time.isoformat(), 'timeZone': settings.CALENDAR_TIMEZONE},
        }

        updated_event = await _patch_event_async(event_id, new_event_body)
        logger.info(f"✅ Etkinlik başarıyla güncellendi: {updated_event.get('htmlLink')}")

        try:
            # Eski zamanı öğrenmek için (güncel event dönüyorsa eskiyi ayrı getirmen gerekebilir;
            # yoksa güncellemeden ÖNCE get_event_details() çağır.)
            owner_email = _email_from_event(old_event or updated_event)
            old_start_iso = (old_event or {}).get("start", {}).get("dateTime")
            old_start_human = format_datetime_for_speech(old_start_iso) if old_start_iso else "eski tarih"
            new_start_human = format_datetime_for_speech(new_start_time.isoformat())
            sms_body = f"Bilgi: Randevunuz {old_start_human} tarihinden {new_start_human} tarihine güncellenmiştir."
            await _sms_to_owner(owner_email, sms_body)
        except Exception:
            logger.warning("⚠️ SMS bilgilendirmesi gönderilemedi (update).", exc_info=True)
        return updated_event

    except HttpError as e:
        status = _http_status(e)
        if status == 404:
             logger.warning(f"ℹ️ Event not found while updating: {event_id}")
        else:
            logger.error(f"❌ Calendar update error (status={status}): {e}")
        return None
    except Exception as e:
        logger.error(f"❌ Unexpected error on update event {event_id}: {e}", exc_info=True)
        return None


async def refresh_available_slots_for_day(target_day: str) -> None:
    """
    Belirli bir gün için tüm müsait slotları hesaplar ve bunları önbelleğe yazar.
    Ayarları settings.py dosyasından okur.
    """
    if not settings.SLOT_CACHE_ENABLED:
        return

    logger.info(f"Müsait slotlar hesaplanıyor ve önbelleğe alınıyor: {target_day}")
    try:
        # 1. O günkü tüm potansiyel slotları settings'e göre oluştur
        all_possible_slots = set()
        start_hour = settings.WORKING_HOURS_START
        end_hour = settings.WORKING_HOURS_END
        duration = settings.DEFAULT_APPOINTMENT_DURATION_MINUTES

        current_time = datetime.datetime.strptime(f"{start_hour:02d}:00", "%H:%M")
        end_time = datetime.datetime.strptime(f"{end_hour:02d}:00", "%H:%M")

        while current_time < end_time:
            all_possible_slots.add(current_time.strftime("%H:%M"))
            current_time += datetime.timedelta(minutes=duration)

        # 2. O günkü dolu randevuları (event) çek
        booked_events = await find_future_events(target_date=target_day)

        # 3. Dolu slotları saat formatına çevir
        booked_slots = set()
        for event in booked_events:
            start_iso = event.get('start', {}).get('dateTime', '')
            if start_iso:
                booked_time = datetime.datetime.fromisoformat(start_iso).strftime("%H:%M")
                booked_slots.add(booked_time)

        # 4. Müsait slotları hesapla ve önbelleğe yaz
        available_slots = sorted(list(all_possible_slots - booked_slots))
        set_cached_slots(target_day, available_slots)
        logger.info(f"✅ {target_day} için {len(available_slots)} adet müsait slot önbelleğe alındı.")

    except Exception as e:
        logger.error(f"❌ Slot önbelleği yenilenirken hata: {e}", exc_info=True)



@retry_google
async def _insert_event_async(body: dict):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().insert(calendarId=settings.GOOGLE_CALENDAR_ID, body=body).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _patch_event_async(event_id: str, body: dict):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().patch(calendarId=settings.GOOGLE_CALENDAR_ID, eventId=event_id, body=body).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _delete_event_async(event_id: str):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().delete(calendarId=settings.GOOGLE_CALENDAR_ID, eventId=event_id).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _get_event_async(event_id: str):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events()
            .get(calendarId=settings.GOOGLE_CALENDAR_ID, eventId=event_id)
            .execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _list_events_async(**params):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().list(calendarId=settings.GOOGLE_CALENDAR_ID, **params).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )


