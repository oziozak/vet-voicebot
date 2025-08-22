import asyncio
import datetime
from typing import List

import pytz
import json
import os
from settings import settings
from dataclasses import dataclass
from openai import AsyncOpenAI
from typing_extensions import Optional, Tuple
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

@dataclass(frozen=True)
class ClinicCtx:
    """
    Servis katmanında klinik bağlamını taşımak için hafif DTO.
    Veritabanı migrasyonundan önce 'default' ile de çalışır.
    """
    id: str
    calendar_id: str | None
    timezone: str
    working_hours_start: int
    working_hours_end: int
    slot_minutes: int = 30

def default_clinic_ctx() -> ClinicCtx:
    """
    DB migrasyonundan önce mevcut settings ile tek klinik modunda çalışmayı sürdürmek için.
    İleride giriş noktaları (voice/web) gerçek klinik kaydından dolduracak.
    """
    tz = getattr(settings, "CALENDAR_TIMEZONE", os.getenv("CALENDAR_TIMEZONE", "Europe/Istanbul"))
    slot_min = int(getattr(settings, "DEFAULT_SLOT_MINUTES", os.getenv("DEFAULT_SLOT_MINUTES", "30")))
    cal_id = getattr(settings, "GOOGLE_CALENDAR_ID", None)
    return ClinicCtx(
        id="default",
        calendar_id=cal_id,
        timezone=tz,
        working_hours_start=settings.WORKING_HOURS_START,
        working_hours_end=settings.WORKING_HOURS_END,
        slot_minutes=slot_min,
    )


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

# "Meşgul Zaman Aralığı" için bir tip tanımı
Busy = Tuple[datetime.datetime, datetime.datetime]  # (start, end)

def _overlaps(s1: datetime.datetime, e1: datetime.datetime, busy: List[Tuple[datetime.datetime, datetime.datetime]]) -> bool:
    """Verilen [s1, e1) aralığının, meşgul aralık listesindeki herhangi bir aralıkla kesişip kesişmediğini kontrol eder."""
    for bs, be in busy:
        if not (e1 <= bs or be <= s1):
            return True
    return False

async def create_calendar_event(clinic: ClinicCtx, summary: str, description: str, start_date: datetime.datetime,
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

    created_event = await _insert_event_async(calendar_id=clinic.calendar_id, body=event)

    logger.info(f"✅ Event created: {created_event.get('htmlLink')}")
    return created_event


async def schedule_event(clinic: ClinicCtx, user_id: uuid.UUID, pet_id: int, details: dict) -> dict:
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

        if await check_availability(clinic, start, end):
            event = await create_calendar_event(clinic, summary, description, start, end, attendees=[{'email': owner_email}])
            day_str = start.strftime("%Y-%m-%d")
            time_str = start.strftime("%H:%M")
            drop_slot(clinic.id,day_str, time_str)
            human = format_datetime_for_speech(f"{appointment_date}T{appointment_time}")
            service_label = (service or "randevu").strip().capitalize()
            owner = full_name or "Değerli müşterimiz"
            sms_body = f"Merhaba {owner}, {pet_name} için {human} tarihli {service_label} randevunuz oluşturuldu."
            await _sms_to_owner(owner_email, sms_body)
            return {"status": "success", "event_link": event.get("htmlLink"), "details": details}
        else:
            suggestion = await find_next_available_slot(clinic, start=start, duration_minutes=duration_minutes)
            if suggestion:
                suggested_start_time, suggested_end_time = suggestion
                return {"status": "suggestion", "suggested_slot": {"start": suggested_start_time.isoformat(),
                                                                   "end": suggested_end_time.isoformat()},
                        "details": details}
            return {"status": "unavailable", "details": details}

    except Exception as e:
        logger.error(f"❌ Randevu oluşturma sırasında kritik hata: {e}", exc_info=True)
        return {"status": "error", "message": "Bir hata oluştu."}

async def check_availability(clinic: ClinicCtx, start: datetime.datetime, end: datetime.datetime, verbose=True) -> bool:

    """
    returns True if the slot wanted by the user is available false otherwise
    """

    if settings.SLOT_CACHE_ENABLED:
        day_str = start.strftime("%Y-%m-%d")
        time_str = start.strftime("%H:%M")
        available_slots = await fetch_available_slots(clinic, day_str)
        is_available = time_str in available_slots
        if verbose:
            logger.info(f"ℹ️ Müsaitlik kontrolü: {day_str} {time_str} -> {'müsait' if is_available else 'dolu'}")

        return is_available

    logger.info("ℹ️ Önbellekte veri bulunamadı, Google Calendar'a soruluyor...")

    try:
        tz = pytz.timezone(clinic.timezone) # RFC3339 format (required by google calendar api)
        if start.tzinfo is None:
            start = tz.localize(start)
        if end.tzinfo is None:
            end = tz.localize(end)

        all_events =  await _list_events_async(
                calendar_id=clinic.calendar_id,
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

async def find_next_available_slot(clinic: ClinicCtx, start: datetime.datetime, duration_minutes: int = settings.DEFAULT_APPOINTMENT_DURATION_MINUTES, max_hours_ahead: int = settings.APPOINTMENT_SEARCH_HOURS_AHEAD):

    """
    finds the next available slot, tries 30 minute intervals (intervals can be changed)
    """

    tz = pytz.timezone(clinic.timezone)
    start = tz.localize(start) if start.tzinfo is None else start
    step = datetime.timedelta(minutes=duration_minutes)

    for i in range(int((60 * max_hours_ahead) / duration_minutes)):
        end = start + step
        if await check_availability(clinic, start, end, verbose=False):
            return (start, end)
        start += step

    return None

async def confirm_suggested_event(clinic: ClinicCtx, suggestion: dict) -> dict:

    try:

        details = suggestion["details"]
        suggested_start_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["start"])
        suggested_end_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["end"])

        summary = f"Veteriner Randevusu - {details['service']}"
        description = f"{details['service']} randevusu, sahibinin e-postası {details['owner_email']}"

        # Domain-Wide Delegation'a geçince attendees parametresi tekrar eklenecek.
        event = await create_calendar_event(clinic, summary, description, suggested_start_time, suggested_end_time)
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


async def handle_appointment_request(clinic: ClinicCtx, user_id: uuid.UUID, pet_id: int, details: dict) -> dict:
    """
    Ana yönlendirici. Gerekli ID'leri ve detayları alıp schedule_event'i çağırır.
    """
    # E-POSTA KONTROLÜ MANTIĞI ARTIK AGENT'TA OLDUĞU İÇİN BURADAN SİLİNDİ
    return await schedule_event(clinic, user_id, pet_id, details)


async def delete_calendar_event(clinic: ClinicCtx, event_id: str) -> bool:
    """Verilen event_id'ye sahip takvim etkinliğini siler."""
    try:
        old_event = await _get_event_async(calendar_id=clinic.calendar_id, event_id=event_id)
        if not old_event:
            logger.warning(f"ℹ️ Event {event_id} not found (already deleted).")
            return True

        await _delete_event_async(calendar_id=clinic.calendar_id, event_id=event_id)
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

async def find_future_events(clinic: ClinicCtx, user_email: Optional[str] = None, target_date: str = None, target_time: str = None) -> list:
    """
    Gelecekteki takvim etkinliklerini arar.
    Eğer user_email verilirse, sadece o kullanıcıya ait etkinlikleri filtreler.
    Eğer user_email verilmezse, tüm gelecek etkinlikleri döndürür.
    Tarih veya saat verilirse, sonuçları bunlara göre daha da filtreler.
    """

    tz = pytz.timezone(clinic.timezone)
    now = datetime.datetime.now(tz)

    try:
        # Takvimdeki tüm gelecekteki etkinlikleri listele
        events_result = await _list_events_async(
            calendar_id=clinic.calendar_id,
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

async def get_event_details(clinic: ClinicCtx, event_id: str) -> Optional[dict]:
    """Verilen event_id'ye sahip takvim etkinliğinin detaylarını getirir."""

    try:
        event = await _get_event_async(calendar_id=clinic.calendar_id, event_id=event_id)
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

async def update_calendar_event(clinic: ClinicCtx, event_id: str, new_start_time: datetime.datetime, new_end_time: datetime.datetime) -> dict|None:
    """
    Mevcut bir takvim etkinliğinin başlangıç ve bitiş zamanını günceller.
    """

    # Sadece değiştirilecek alanları içeren bir 'body' oluşturuyoruz.

    try:
        old_event = await get_event_details(clinic, event_id)
        new_event_body = {
            'start': {'dateTime': new_start_time.isoformat(), 'timeZone': settings.CALENDAR_TIMEZONE},
            'end': {'dateTime': new_end_time.isoformat(), 'timeZone': settings.CALENDAR_TIMEZONE},
        }

        updated_event = await _patch_event_async(clinic.calendar_id, event_id, new_event_body)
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

async def list_busy_intervals(calendar_id: str, start: datetime.datetime, end: datetime.datetime) -> List[Tuple[datetime.datetime, datetime.datetime]]:
    """
    Verilen bir takvim ve zaman aralığı için dolu (meşgul) olan tüm zaman aralıklarını döndürür.
    Bu fonksiyon, `find_future_events`'ten daha verimlidir çünkü sadece zaman bilgisi çeker.
    """
    try:
        resp = await _freebusy_query_async(calendar_id, start, end)
        windows = resp.get("calendars", {}).get(calendar_id, {}).get("busy", [])

        busy_intervals: List[Busy] = []
        for w in windows:
            bs = datetime.datetime.fromisoformat(w["start"])
            be = datetime.datetime.fromisoformat(w["end"])
            busy_intervals.append((bs, be))
        return busy_intervals
    except Exception as e:
        logger.error(f"❌ Google FreeBusy sorgusu başarısız oldu: {e}", exc_info=True)
        # Hata durumunda, sanki tüm gün doluymuş gibi davranmak en güvenlisidir.
        # Bu, hatalı bir durumda yanlışlıkla randevu verilmesini önler.
        return [(start, end)]


async def fetch_available_slots(clinic: ClinicCtx, day_iso: str) -> List[str]:
    """
    Bir klinik ve gün için müsait olan tüm randevu saatlerini hesaplar, önbelleğe alır ve döndürür.
    Bu fonksiyon, sistemdeki "müsaitlik için tek doğru kaynak"tır.
    """
    # 1. Adım: Önbelleği kontrol et
    cached = get_cached_slots(clinic.id, day_iso)
    if cached is not None:
        logger.info(f"✅ Slotlar önbellekten okundu: clinic={clinic.id}, day={day_iso}")
        return cached

    logger.info(f"⏳ Önbellekte veri yok, slotlar hesaplanıyor: clinic={clinic.id}, day={day_iso}")

    # 2. Adım: O gün için başlangıç ve bitiş zamanlarını kliniğin saat dilimine göre oluştur
    try:
        tz = pytz.timezone(clinic.timezone)
        day = datetime.datetime.strptime(day_iso, "%Y-%m-%d").date()
        start_of_day = tz.localize(datetime.datetime.combine(day, datetime.time(hour=clinic.working_hours_start)))
        end_of_day = tz.localize(datetime.datetime.combine(day, datetime.time(hour=clinic.working_hours_end)))
    except Exception as e:
        logger.error(f"Hatalı tarih/saat dilimi: {e}")
        return []

    # 3. Adım: Google Calendar'dan o günkü dolu zaman aralıklarını çek
    busy_intervals = await list_busy_intervals(clinic.calendar_id, start_of_day, end_of_day)

    # 4. Adım: Tüm potansiyel slotları üret ve dolu olanlarla karşılaştırarak filtrele
    available_slots: List[str] = []
    step = datetime.timedelta(minutes=clinic.slot_minutes)
    current_slot_start = start_of_day

    while current_slot_start + step <= end_of_day:
        current_slot_end = current_slot_start + step
        if not _overlaps(current_slot_start, current_slot_end, busy_intervals):
            available_slots.append(current_slot_start.strftime("%H:%M"))
        current_slot_start = current_slot_end

    # 5. Adım: Hesaplanan müsait slotları önbelleğe yaz ve döndür
    set_cached_slots(clinic.id, day_iso, available_slots)
    logger.info(
        f"✅ {len(available_slots)} adet müsait slot hesaplandı ve önbelleğe yazıldı: clinic={clinic.id}, day={day_iso}")

    return available_slots

@retry_google
async def _insert_event_async(calendar_id: str, body: dict):

    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().insert(calendarId=calendar_id, body=body).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _patch_event_async(calendar_id: str, event_id: str, body: dict):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().patch(calendarId=calendar_id, eventId=event_id, body=body).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _delete_event_async(calendar_id: str, event_id: str):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().delete(calendarId=calendar_id, eventId=event_id).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _get_event_async(calendar_id: str, event_id: str):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events()
            .get(calendarId=calendar_id, eventId=event_id)
            .execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _list_events_async(calendar_id:str, **params):
    return await asyncio.wait_for(
        asyncio.to_thread(
            calendar_service.events().list(calendarId=calendar_id, **params).execute
        ),
        timeout=settings.GOOGLE_TIMEOUT,
    )

@retry_google
async def _freebusy_query_async(calendar_id: str, start: datetime.datetime, end: datetime.datetime) -> dict:
    """Google Calendar FreeBusy API'sine asenkron bir çağrı yapar."""
    body = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "items": [{"id": calendar_id}],
        "timeZone": str(start.tzinfo)
    }
    return await asyncio.to_thread(
        calendar_service.freebusy().query(body=body).execute
    )




