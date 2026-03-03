import asyncio
import datetime
import logging
from typing import List, Optional, Tuple
from schemas import ClinicCtx, default_clinic_ctx
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from tenacity import retry, stop_after_attempt, wait_random_exponential, retry_if_exception_type, before_sleep_log
from requests.exceptions import ConnectionError as RequestsConnectionError
from urllib3.exceptions import ProtocolError
from notifications import sms_to_owner
from settings import settings
from utils import format_datetime_for_speech, _http_status, _email_from_event, Busy

logger = logging.getLogger(__name__)

credentials = service_account.Credentials.from_service_account_file(
    settings.GOOGLE_APPLICATION_CREDENTIALS,
    scopes=settings.SCOPES
)

retry_google = retry(
    stop=stop_after_attempt(settings.RETRY_MAX_ATTEMPTS),
    wait=wait_random_exponential(multiplier=settings.RETRY_MIN, max=settings.RETRY_MAX),
    retry=retry_if_exception_type((
        HttpError,
        ConnectionResetError,
        ConnectionError,
        OSError,
        RequestsConnectionError,
        ProtocolError,
        TimeoutError,
    )),
    reraise=True,
    before_sleep=before_sleep_log(logger, logging.WARNING),
)

calendar_service = build("calendar", "v3", credentials=credentials)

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

async def create_calendar_event(
    clinic: ClinicCtx,
    summary: str,
    description: str,
    start_date: datetime.datetime,
    end_date: datetime.datetime,
    attendees: list = None,
    patient_name: str | None = None,
    vet_name: str | None = None,
):
    """
       Creates a Google Calendar event.

       :param summary: Title of the event
       :param description: Event description
       :param start_date: Event start as datetime
       :param end_date: Event end as datetime
       :param attendees: List of dicts, e.g. [{'email': 'owner@example.com'}]
       :return: Created event object
       """

    event_summary = summary
    if patient_name and vet_name:
        event_summary = f"Randevu: {patient_name} - {vet_name}"

    event = {
        'summary': event_summary,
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
            await sms_to_owner(owner_email, sms_body, int(clinic.id))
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


async def cancel_calendar_event_only(clinic: ClinicCtx, event_id: str) -> bool:
    """
    Delete a calendar event without any SMS side effect.
    """
    try:
        await _delete_event_async(calendar_id=clinic.calendar_id, event_id=event_id)
        logger.info(f"✅ Event with ID: {event_id} deleted (calendar-only cancellation).")
        return True
    except HttpError as e:
        status = _http_status(e)
        if status == 404:
            logger.warning(f"ℹ️ Event {event_id} not found (already deleted).")
            return True
        logger.error(f"❌ Calendar-only delete error (status={status}) for {event_id}: {e}")
        return False
    except Exception as e:
        logger.error(f"❌ Unexpected calendar-only delete error for {event_id}: {e}", exc_info=True)
        return False
    except Exception as e:
        logger.error(f"❌ Unexpected delete error for {event_id}: {e}", exc_info=True)
        return False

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
            await sms_to_owner(owner_email, sms_body, int(clinic.id))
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
        # Let callers decide how to handle transient network/TLS issues.
        raise
