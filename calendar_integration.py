import datetime
import os
import pytz
import openai
import json
import database
import config
import logging
from google.oauth2 import service_account
from googleapiclient.discovery import build
from email_utils import send_confirmation_email
from utils import format_datetime_for_speech, is_valid_email
from dotenv import load_dotenv


load_dotenv()
logger = logging.getLogger(__name__)

#Google Calendar setup:
SCOPES = ['https://www.googleapis.com/auth/calendar']
SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID")
logger.info(f"📄 Using service account file: {SERVICE_ACCOUNT_FILE}")

credentials = service_account.Credentials.from_service_account_file(
    SERVICE_ACCOUNT_FILE,
    scopes=SCOPES
)

calendar_service = build("calendar", "v3", credentials=credentials)

def create_calendar_event(summary: str, description: str, start_date: datetime.datetime,
                          end_date: datetime.datetime, attendees: list = None):
    """
       Creates a Google Calendar event.

       :param summary: Title of the event
       :param description: Event description
       :param start_dt: Event start as datetime
       :param end_dt: Event end as datetime
       :param attendees: List of dicts, e.g. [{'email': 'owner@example.com'}]
       :return: Created event object
       """

    event = {
        'summary': summary,
        'description': description,
        'start': {
            'dateTime': start_date.isoformat(),
            'timeZone': config.CALENDAR["TIMEZONE"],
        },
        'end': {
            'dateTime': end_date.isoformat(),
            'timeZone': config.CALENDAR["TIMEZONE"],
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

    created_event = calendar_service.events().insert(
        calendarId=CALENDAR_ID,
        body=event,
    ).execute()

    logger.info(f"✅ Event created: {created_event.get('htmlLink')}")
    return created_event

def extract_data_from_text(user_text: str):
    """
    Uses GPT to parse free-form user text into structured appointment details:
    'appointment_date' (YYYY-MM-DD), 'appointment_time' (HH:MM),
    optional 'duration_minutes', 'service', and 'owner_email'.
    Returns a dict (or empty if parsing fails).
    """

    today_str = datetime.date.today().isoformat()
    client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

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


    response = client.chat.completions.create(
        model=config.OPENAI["MODEL"],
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
        logger.error("❌ JSON parsing failed:", response.choices[0].message.content)
        return None

def schedule_event(details: dict) -> dict:
        """
        Detects appointment intent, extracts details via GPT, creates a calendar event,
        and returns a confirmation message with the event link.
        """

        logger.info("ℹ️ Takvimde müsaitlik durumu kontrol ediliyor...")
        if not details:
            return {"status": "error",
                    "message": "Randevu bilgileri anlaşılmadı lütfen tekrar edin"}

        #TODO: extract values using NLP libraries
        owner_email = details.get('owner_email')
        full_name = details.get('full_name')
        service = details.get('service')
        pet_name = details.get('pet_name')
        species = details.get('species')

        if not service:
            logger.info("❌ Randevu amacı (hizmet) belirtilmedi.")
            return {"status": "missing_service",
                    "details": details}

        if not pet_name and not species:
            return {"status": "missing_pet_info",
                    "details": details}

        if not owner_email:
            user_record = None

            if full_name:
                logger.info(f"ℹ️ E-posta belirtilmedi, '{full_name}' adına göre veritabanında aranıyor...")
                user_record = database.find_user_by_name(full_name)

            if not user_record and pet_name:
                logger.info(f"ℹ️ Sahip adı belirtilmedi, '{pet_name}' hayvan adına göre veritabanında aranıyor...")
                potential_owners = database.find_users_by_pet_name(pet_name)

                # Eğer tam olarak BİR sahip bulunursa, onu kullan
                if len(potential_owners) == 1:
                    user_record = potential_owners[0]
                    logger.info(f"✅ Hayvan adından tek bir sahip bulundu: {user_record['email']}")
                #TODO: bunu daha sonra değiştiricem, kullanıcıya ismini tekrar soraca ya da sms ekleyince direk tel no dan çıkarırız
                # Birden fazla sahip bulunursa, bu bir belirsizlik durumudur
                elif len(potential_owners) > 1:
                    logger.info(f"⚠️ '{pet_name}' adına sahip birden fazla kullanıcı var. Belirsizlik nedeniyle devam edilemiyor.")
                    return {"status": "ambiguous_owner", "details": details}

            # Sonuçları işleme
            if user_record:
                owner_email = user_record['email']
                details['owner_email'] = owner_email
                # Eğer full_name başta yoksa, bulunan kayıttan ekle
                if not details.get('full_name') and user_record.get('full_name'):
                    details['full_name'] = user_record['full_name']
            else:
                # Hiçbir şekilde sahip bulunamazsa
                logger.info(f"⚠️ Kullanıcı bulunamadı.")
                return {"status": "missing_email", "details": details}


        email = details.get("owner_email", "")

        corrected = email.replace("etmen.com", "hotmail.com")
        if corrected != email:
            logger.info(f"⚠️ Otomatik e-posta düzeltmesi: {email} → {corrected}")
            details["owner_email"] = email = corrected

        if not is_valid_email(owner_email):
            logger.info(f"❌ Geçersiz e-posta formatı tespit edildi: {owner_email}")
            return {"status": "invalid_email",
                    "details": details}


        # Kullanıcıyı veritabanında bul ya da oluştur
        full_name = details.get('full_name')
        user_id = database.find_or_create_user(email=owner_email, name=full_name)
        logger.info(f"✅ İşlem yapılan kullanıcı ID: {user_id}")

        # Hayvanı veritabanında bul veya oluştur
        if pet_name and species:
            pet_id = database.find_or_create_pet(user_id=user_id, pet_name=pet_name, species=species)
            logger.info(f"✅ İşlem yapılan hayvan ID: {pet_id}")

        try:
            appointment_date = details["appointment_date"]
            appointment_time = details["appointment_time"]
            duration_minutes = details.get("duration_minutes", 30)  # fallback to 30 minutes

            # Kişiselleştirilmiş randevu başlığı oluştur
            pet_name = details.get('pet_name')
            if pet_name:
                summary = f"{pet_name or species.capitalize()} - {service} Randevusu"
            else:
                summary = f"Veteriner Randevusu - {service}"

            description = f"Sahip: {full_name or 'Belirtilmedi'} ({owner_email})\nHayvan: {pet_name or 'Belirtilmedi'}"

            # Randevu saatini ve müsaitliğini kontrol et
            start = datetime.datetime.fromisoformat(f"{appointment_date}T{appointment_time}")
            end = start + datetime.timedelta(minutes=duration_minutes)

            if check_availability(start, end):
                # Domain-Wide Delegation'a geçince attendees parametresi tekrar eklenecek.
                event = create_calendar_event(summary, description, start, end)

                try:
                    human_readable_time = format_datetime_for_speech(start.isoformat())
                    send_confirmation_email(
                        recipient_email=owner_email,
                        summary=summary,
                        start_time_str=human_readable_time,
                        event_link=event.get('htmlLink')
                    )
                except Exception as e:
                    logger.error(f"E-posta gönderimi sırasında bir sorun yaşandı: {e}")

                return {
                    "status": "success",
                     "event_link": event.get("htmlLink"),
                    "details": details
                    }

            suggestion = find_next_available_slot(start=start, duration_minutes=duration_minutes)
            if suggestion:
                suggested_start_time, suggested_end_time= suggestion
                return {
                    "status": "suggestion",
                    "suggested_slot": {
                        "start": suggested_start_time.isoformat(),
                        "end": suggested_end_time.isoformat()
                    },
                    "details": details,
                }
            return {"status": "unavailable", "details": details}

        except KeyError as e:  # Eksik anahtar kelimeler için daha spesifik hata yakalama
            logger.error(f"❌ Gerekli bilgi eksik: {e}")
            return  {"status": "error", "message": f"Randevu oluşturmak için bazı bilgiler eksik: {e}"}
        except Exception as e:
            logger.error("❌ Error during event creation:", e)
            return {"status": "error", "message": "Bir hata oluştu."}

def check_availability(start: datetime.datetime, end: datetime.datetime, verbose=True) -> bool:

    """
    returns True if the slot wanted by the user is available false otherwise
    """

    try:
        tz = pytz.timezone(config.CALENDAR["TIMEZONE"]) # RFC3339 format (required by google calendar api)
        if start.tzinfo is None:
            start = tz.localize(start)
        if end.tzinfo is None:
            end = tz.localize(end)

        all_events = calendar_service.events().list( # Give me all the events between start and end

            calendarId=CALENDAR_ID,
            timeMin=start.isoformat(),
            timeMax=end.isoformat(),
            singleEvents=True, # makes sure recurring events are expanded properly
            orderBy='startTime' # orders them according to starting time
        ).execute()

        events = all_events.get('items', [])

        if events:
            if verbose:
                logger.info(f"Conflict with {len(events)} event(s)")
            return False
        else:
            if verbose:
                logger.info("Slot is yours")
            return True



    except Exception as e:
        logger.error(f"Failed to check availability: {e}")
        return False

def find_next_available_slot(start: datetime.datetime, duration_minutes: int = config.CALENDAR["DEFAULT_APPOINTMENT_DURATION_MINUTES"], max_hours_ahead: int = config.CALENDAR.get('APPOINTMENT_SEARCH_HOURS_AHEAD')):

    """
    finds the next available slot, tries 30 minute intervals (intervals can be changed)
    """

    tz = pytz.timezone(config.CALENDAR["TIMEZONE"])
    start = tz.localize(start) if start.tzinfo is None else start
    step = datetime.timedelta(minutes=duration_minutes)

    for i in range(int((60 * max_hours_ahead) / duration_minutes)):
        end = start + step
        if check_availability(start, end, verbose=False):
            return(start, end)
        start += step

    return None

def confirm_suggested_event(suggestion: dict) -> dict:

    try:

        details = suggestion["details"]
        suggested_start_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["start"])
        suggested_end_time = datetime.datetime.fromisoformat(suggestion["suggested_slot"]["end"])

        summary = f"Veteriner Randevusu - {details["service"]}"
        description = f"{details["service"]} randevusu, sahibinin e-postası {details["owner_email"]}"

        # Domain-Wide Delegation'a geçince attendees parametresi tekrar eklenecek.
        event = create_calendar_event(summary, description, suggested_start_time, suggested_end_time)
        logger.info("✅ Randevu oluşturuldu:", event.get("htmlLink"))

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


def handle_appointment_request(details: dict) -> dict:
    """
       Handles the full appointment flow from natural user input:
       - Parses date/time/service/email
       - Checks availability
       - Suggests new slot if needed
       - Waits for user confirmation (you handle that in app.py)
       Returns a dict with 'status' and 'message'
       """

    result = schedule_event(details)
    status = result.get("status")
    details = result.get("details", {})

    if status in ("completed", "success"):
        return{
            "status": "success",
            "event_link": result.get("event_link"), #güvenli erişim için .get() kullanılır
            "details": details

        }

    if status == "suggestion":
        return result

    if status == "missing_service":
        return {"status": "missing_service", "details": details}

    if status == "missing_pet_info":
        return {"status": "missing_pet_info", "details": details}

    if status == "missing_email":
        return {"status": "missing_email", "details": details}

    if status == "invalid_email":
        return {"status": "invalid_email", "message": result.get("message"), "details": details}

    if status == "unavailable":
        return {"status": "unavailable", "details": details}

    # fallback
    return {"status": "error", "message": result.get("message"), "details": details}

def delete_calendar_event(event_id: str) -> bool:
    """Verilen event_id'ye sahip takvim etkinliğini siler."""
    try:
        calendar_service.events().delete(
            calendarId=CALENDAR_ID,
            eventId=event_id
        ).execute()
        logger.info(f"✅ Event with ID: {event_id} successfully deleted.")
        return True
    except Exception as e:
        logger.info(f"❌ Error deleting event: {e}")
        return False

def find_future_events(user_email: str, keywords: list, target_date: str = None, target_time: str = None) -> list:
    """
    SADECE belirtilen kullanıcıya ait olan ve verilen anahtar kelimeleri
    içeren gelecekteki takvim etkinliklerini arar.
    """

    tz = pytz.timezone(config.CALENDAR["TIMEZONE"])
    now = datetime.datetime.now(tz)

    try:
        # Takvimdeki tüm gelecekteki etkinlikleri listele
        all_future_events = calendar_service.events().list(
            calendarId=CALENDAR_ID,
            timeMin=now.isoformat(),
            singleEvents=True,
            orderBy='startTime'
        ).execute().get('items', [])

        if not all_future_events:
            logger.debug("DEBUG: Takvimde geleceğe yönelik HİÇBİR etkinlik bulunamadı.")
            return []

        logger.debug( f"DEBUG: Geleceğe yönelik toplam {len(all_future_events)} etkinlik bulundu. Şimdi eşleşme kontrol ediliyor...")
        matched_events = []
        owner_tag = f"{user_email}"  # Randecu iptal ederken karşılaştılırılacak
        for event in all_future_events:
            description = event.get('description', ' ')
            summary = event.get('summary', '').lower()

            # 1. KONTROL: Bu randevu doğru kişiye mi ait?
            if owner_tag not in description:
                continue
            # 2. KONTROL: Eğer doğru kişiye aitse, anahtar kelimeler uyuyor mu?
            matches_keywords = any(keyword.lower() in summary for keyword in keywords)

            matches_time = False
            if target_date and target_time:
                event_start_dt = datetime.datetime.fromisoformat(event['start'].get('dateTime'))
                # Kullanıcının belirttiği tarih ve saati birleştirip datetime objesine çevir
                target_dt = tz.localize(datetime.datetime.fromisoformat(f"{target_date}T{target_time}"))
                # Sadece saat ve dakika değil, tüm tarih eşleşmeli
                if event_start_dt == target_dt:
                    matches_time = True
                # Eğer saat bilgisi belirtilmişse ve eşleşiyorsa, bu yeterlidir.
                # Veya saat belirtilmemişse, anahtar kelime eşleşmesi yeterlidir.

            if (target_time and matches_time) or (not target_time and matches_keywords):
                matched_events.append(event)

        logger.info(f"ℹ️ {len(matched_events)} adet eşleşen randevu bulundu.")
        return matched_events

    except Exception as e:
        logger.error(f"❌ Gelecekteki etkinlikleri ararken hata oluştu: {e}")
        return []