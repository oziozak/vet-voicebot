import datetime
import asyncio
from typing import List
from email_utils import send_appointment_email
from schemas import ClinicCtx, default_clinic_ctx
from . import google_calendar_client as calendar
import pytz
from settings import settings
from typing_extensions import Optional, Tuple
from googleapiclient.errors import HttpError
import logging
from utils import format_datetime_for_speech, is_valid_email
import uuid
from dotenv import load_dotenv
from database import ensure_idempotent, SessionLocal, Appointment, remove_idempotent_key

from slot_cache import get_cached_slots, set_cached_slots, drop_slot

load_dotenv()
logger = logging.getLogger(__name__)


def create_safe_background_task(coro, task_name: str = "background_task"):
    """
    Creates an asyncio task that catches and logs exceptions instead of crashing silently.

    Args:
        coro: The coroutine to run as a background task
        task_name: A descriptive name for logging purposes
    """
    async def safe_wrapper():
        try:
            await coro
        except Exception as e:
            logger.error(f"Background task '{task_name}' failed: {e}", exc_info=True)

    return asyncio.create_task(safe_wrapper())


logger.info(f"📄 Using service account file: {settings.GOOGLE_APPLICATION_CREDENTIALS}")

# "Meşgul Zaman Aralığı" için bir tip tanımı

def _overlaps(s1: datetime.datetime, e1: datetime.datetime, busy: List[Tuple[datetime.datetime, datetime.datetime]]) -> bool:
    """Verilen [s1, e1) aralığının, meşgul aralık listesindeki herhangi bir aralıkla kesişip kesişmediğini kontrol eder."""
    for bs, be in busy:
        if not (e1 <= bs or be <= s1):
            return True
    return False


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
            # Daha spesifik key: clinic_id, user_id, pet_id, service, start_time
            key = f"{clinic.id}:{user_id}:{pet_id}:{service}:{start.isoformat()}"
            async with SessionLocal() as db:
                is_new = await ensure_idempotent(db, key)
            if not is_new:
                # İdempotency key'i var ama Google Calendar'da gerçekten randevu var mı kontrol et
                logger.info("⏭️ İdempotency key bulundu, Google Calendar kontrolü yapılıyor...")
                
                # Google Calendar'da bu zaman diliminde randevu var mı kontrol et
                if await check_availability(clinic, start, end, verbose=False):
                    # Google Calendar'da randevu yok, idempotency key'i sil ve devam et
                    logger.info("⚠️ Google Calendar'da randevu bulunamadı, idempotency key'i siliniyor ve yeni randevu oluşturuluyor...")
                    async with SessionLocal() as db:
                        await remove_idempotent_key(db, key)
                else:
                    # Google Calendar'da gerçekten randevu var, duplicate suppress
                    logger.info("✅ Google Calendar'da randevu mevcut, duplicate suppress")
                    return {"status": "duplicate", "details": details}

        if await check_availability(clinic, start, end):
            human_time = format_datetime_for_speech(f"{appointment_date}T{appointment_time}")

            # Kliniğin timezone'ını al
            clinic_timezone = pytz.timezone(clinic.timezone)
            if start.tzinfo is None:
                start_localized = clinic_timezone.localize(start)
            else:
                start_localized = start

            if end.tzinfo is None:
                end_localized = clinic_timezone.localize(end)
            else:
                end_localized = end

            # TRANSACTION SAFETY: DB first, then Google Calendar
            # 1. Create DB record first (without event ID), add to session but don't commit
            new_db_appointment = Appointment(
                google_calendar_event_id=None,  # Will be updated after Google Calendar succeeds
                clinic_id=int(clinic.id),
                user_id=user_id,
                pet_id=pet_id,
                service_name=service,
                start_time=start_localized,
                end_time=end_localized,
                created_by_user_id=None  # Sesli asistan tarafından oluşturuldu
            )

            async with SessionLocal() as db:
                try:
                    db.add(new_db_appointment)
                    await db.flush()  # Assign ID but don't commit yet
                    logger.info(f"DB kaydı hazırlandı (henüz commit edilmedi), ID: {new_db_appointment.id}")

                    # 2. Create Google Calendar event
                    try:
                        event = await calendar.create_calendar_event(clinic, summary, description, start, end, attendees=[{'email': owner_email}])
                        logger.info(f"Google Calendar etkinliği oluşturuldu: {event.get('id')}")
                    except Exception as calendar_error:
                        # Google Calendar failed - rollback DB transaction
                        await db.rollback()
                        logger.error(f"❌ Google Calendar hatası, DB transaction geri alındı: {calendar_error}")
                        raise calendar_error

                    # 3. Update DB record with Google Calendar event ID
                    new_db_appointment.google_calendar_event_id = event.get("id")

                    # 4. Commit DB transaction
                    try:
                        await db.commit()
                        logger.info(f"Randevu, {new_db_appointment.id} ID ile yerel veritabanına kaydedildi.")
                    except Exception as commit_error:
                        # DB commit failed after Google Calendar succeeded
                        # Compensation: delete the Google Calendar event
                        logger.error(f"❌ DB commit hatası, Google Calendar etkinliği siliniyor: {commit_error}")
                        try:
                            await calendar.delete_calendar_event(clinic, event.get("id"))
                            logger.info(f"Compensation: Google Calendar etkinliği silindi: {event.get('id')}")
                        except Exception as delete_error:
                            logger.error(f"❌ CRITICAL: Google Calendar etkinliği silinemedi (orphan event): {event.get('id')}, hata: {delete_error}")
                        raise commit_error

                except Exception as transaction_error:
                    if "UNIQUE constraint failed" in str(transaction_error):
                        logger.warning(f"⚠️ Duplicate appointment detected - işlem atlanıyor")
                        return {"status": "duplicate", "details": details}
                    logger.error(f"❌ Transaction hatası: {transaction_error}")
                    return {"status": "error", "message": "Randevu oluşturulurken bir hata oluştu."}

            # Update slot cache after successful transaction
            day_str = start.strftime("%Y-%m-%d")
            time_str = start.strftime("%H:%M")
            drop_slot(clinic.id, day_str, time_str)
            human_time = format_datetime_for_speech(f"{appointment_date}T{appointment_time}")
            
            # Veritabanına Appointment kaydı ekle
            try:
                # Kliniğin timezone'ını al
                clinic_timezone = pytz.timezone(clinic.timezone)
                if start.tzinfo is None:
                    start_localized = clinic_timezone.localize(start)
                else:
                    start_localized = start
                    
                if end.tzinfo is None:
                    end_localized = clinic_timezone.localize(end)
                else:
                    end_localized = end
                
                new_db_appointment = Appointment(
                    google_calendar_event_id=event.get("id"),
                    clinic_id=int(clinic.id),
                    user_id=user_id,
                    pet_id=pet_id,
                    service_name=service,
                    start_time=start_localized,
                    end_time=end_localized,
                    created_by_user_id=None  # Sesli asistan tarafından oluşturuldu
                )
                
                async with SessionLocal() as db:
                    db.add(new_db_appointment)
                    await db.commit()
                    logger.info(f"Randevu, {new_db_appointment.id} ID ile yerel veritabanına kaydedildi.")
            except Exception as db_error:
                # Log the error and re-raise to avoid silent failures
                if "UNIQUE constraint failed" in str(db_error):
                    logger.warning(f"⚠️ Google Calendar event ID zaten veritabanında mevcut: {event.get('id')} - Randevu Google'da oluşturuldu, DB kaydı atlanıyor.")
                else:
                    logger.error(f"Google randevusu oluşturuldu (ID: {event.get('id')}) ANCAK veritabanına kayıtta hata oluştu: {db_error}", exc_info=True)
                    raise
            
            # E-POSTA GÖNDERİMİ (SendGrid ile arkaplanda)
            # event.get("htmlLink") takvime ekleme linkini içerir
            if owner_email and event.get("htmlLink"):
                # E-postayı arkaplanda gönder, ana akışı tıkamasın
                create_safe_background_task(
                    send_appointment_email(
                        clinic=clinic,
                        recipient_email=owner_email,
                        summary=summary,
                        start_time_str=human_time,
                        event_link=event.get("htmlLink")
                    ),
                    task_name=f"send_appointment_email:{owner_email}"
                )

            return {"status": "success", "event_link": event.get("htmlLink"), "event_id": event.get("id"), "details": details}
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

    # Önce Google Calendar'dan doğrudan kontrol et (slot cache'i bypass et)
    logger.info("ℹ️ Google Calendar'dan doğrudan müsaitlik kontrolü yapılıyor...")
    
    try:
        tz = pytz.timezone(clinic.timezone) # RFC3339 format (required by google calendar api)
        if start.tzinfo is None:
            start = tz.localize(start)
        if end.tzinfo is None:
            end = tz.localize(end)

        all_events =  await calendar._list_events_async(
                calendar_id=clinic.calendar_id,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy='startTime'
            )

        events = all_events.get('items', [])

        if events:
            if verbose:
                logger.info(f"❌ Google Calendar'da {len(events)} adet çakışan etkinlik bulundu")
                for event in events:
                    logger.info(f"   - {event.get('summary', 'Başlıksız')} ({event.get('start', {}).get('dateTime', 'Tarih yok')})")
            return False
        else:
            if verbose:
                logger.info(f"✅ Google Calendar'da çakışan etkinlik bulunamadı - Slot müsait")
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
        event = await calendar.create_calendar_event(clinic, summary, description, suggested_start_time, suggested_end_time)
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
        events_result = await calendar._list_events_async(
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
    # IMPORTANT: If Google API fails transiently (e.g. SSLEOFError), do NOT poison cache with "0 slots".
    try:
        busy_intervals = await calendar.list_busy_intervals(clinic.calendar_id, start_of_day, end_of_day)
    except Exception as e:
        logger.error(
            f"❌ Slot hesaplama sırasında Google FreeBusy hatası; cache güncellenmeyecek: clinic={clinic.id}, day={day_iso}, err={e}",
            exc_info=True,
        )
        return []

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




