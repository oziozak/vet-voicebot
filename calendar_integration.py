import datetime
import os
import pytz
import openai
import json
from google.oauth2 import service_account
from googleapiclient.discovery import build
from email_utils import send_confirmation_email
from utils import format_datetime_for_speech, is_valid_email
from dotenv import load_dotenv


load_dotenv()

#Google Calendar setup:
SCOPES = ['https://www.googleapis.com/auth/calendar']
SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID")
print("📄 Using service account file:", SERVICE_ACCOUNT_FILE)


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
            'timeZone': 'Europe/Istanbul',
        },
        'end': {
            'dateTime': end_date.isoformat(),
            'timeZone': 'Europe/Istanbul',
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

    print(f"✅ Event created: {created_event.get('htmlLink')}")
    return created_event

def extract_appointment_date(user_text: str):
    """
    Uses GPT to parse free-form user text into structured appointment details:
    'appointment_date' (YYYY-MM-DD), 'appointment_time' (HH:MM),
    optional 'duration_minutes', 'service', and 'owner_email'.
    Returns a dict (or empty if parsing fails).
    """

    today_str = datetime.date.today().isoformat()

    client = openai.OpenAI(api_key=os.getenv("openai_api_key"))

    system_prompt = (
        f"Bugünün tarihi: {today_str}. "
        "Kullanıcının mesajından randevu tarihi (YYYY-MM-DD), saati (HH:MM), hizmet adı (örnek: aşı, muayene), "
        "ve e-posta adresini JSON formatında çıkarmanı istiyorum. Tarih belirten ifadeleri bugüne göre yorumla. "
        "Eğer bir bilgi yoksa, değerini null olarak ata. Cevap sadece geçerli JSON olsun.\n"
        "Örnek:\n"
        "{\n"
        "  \"appointment_date\": \"2025-07-05\",\n"
        "  \"appointment_time\": \"15:00\",\n"
        "  \"service\": \"aşı\",\n"
        "  \"owner_email\": null\n"  
        "E-POSTA İÇİN ÖNEMLİ KURALLAR:\n"
        "- Kullanıcı 'et', 'at', 'et işareti' gibi ifadeleri derse bunu '@' sembolüne çevir.\n"
        "- Kullanıcı 'nokta' derse bunu '.' sembolüne çevir.\n"
        "- E-posta içindeki tüm boşlukları kaldır.\n"
        "- Sonuçta ortaya çıkan e-postanın standart formatta (`kullanici@alanadi.com`) olduğundan emin ol.\n"
        "- Eğer format tamamen geçersizse veya e-posta yoksa, değerini null olarak ata.\n"
        "Cevap sadece geçerli JSON olsun."
        "}"
    )

    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text}
        ]
    )

    try:
        extracted = json.loads(response.choices[0].message.content)
        return extracted
    except json.JSONDecodeError:
        print("❌ JSON parsing failed:", response.choices[0].message.content)
        return None



def schedule_event(user_text: str) -> dict:
    """
        Detects appointment intent, extracts details via GPT, creates a calendar event,
        and returns a confirmation message with the event link.
        """

    details = extract_appointment_date(user_text)
    if not details:
        return {"status": "error",
                "message": "Randevu bilgileri anlaşılmadı lütfen tekrar edin"}

    #TODO: extract values using NLP libraries
    owner_email = details.get('owner_email')
    service = details.get('service')

    if not is_valid_email(owner_email):
        print(f"❌ Geçersiz e-posta formatı tespit edildi: {owner_email}")
        return {"status": "invalid_email",
                "message": f"Belirttiğiniz '{owner_email}' adresi geçerli bir e-posta formatında değil. Lütfen tekrar belirtir misiniz?"}

    if not owner_email:
        return {"status": "missing_email"}

    if not service:
        print("❌ Randevu amacı (hizmet) belirtilmedi.")
        return {"status": "missing_service", "message": "Randevu için bir hizmet belirtilmedi."}

    try:
        appointment_date = details["appointment_date"]
        appointment_time = details["appointment_time"]
        service = details["service"]
        owner_email = details["owner_email"]
        duration_minutes = details.get("duration_minutes", 30)  # fallback to 30 minutes


        start = datetime.datetime.fromisoformat(f"{appointment_date}T{appointment_time}")
        end = start + datetime.timedelta(minutes=duration_minutes)

        summary = f"Veteriner Randevusu - {service}"
        description = f"{service} randevusu, sahibinin e-posta: {owner_email}"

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
                print(f"E-posta gönderimi sırasında bir sorun yaşandı: {e}")

            return {
                "status": "success",
                 "event_link": event.get("htmlLink"),
                "message": f"Randevu oluşturuldu: {event.get('htmlLink')}"
                }

        else:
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
            else:
                return {
                    "status": "unavailable",

                }
    except KeyError as e:  # Eksik anahtar kelimeler için daha spesifik hata yakalama
        print(f"❌ Gerekli bilgi eksik: {e}")
        return  {"status": "error", "message": f"Randevu oluşturmak için bazı bilgiler eksik: {e}"}
    except Exception as e:
        print("❌ Error during event creation:", e)
        return {"status": "error", "message": "Bir hata oluştu."}

def check_availability(start: datetime.datetime, end: datetime.datetime, verbose=True) -> bool:

    """
    returns True if the slot wanted by the user is available false otherwise
    """

    try:
        tz = pytz.timezone("Europe/Istanbul") # RFC3339 format (required by google calendar api)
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
                print(f"Conflict with {len(events)} event(s)")
            return False
        else:
            if verbose:
                print("Slot is yours")
            return True



    except Exception as e:
        print(f"Failed to check availability: {e}")
        return False

def find_next_available_slot(start: datetime.datetime, duration_minutes: int = 30, max_hours_ahead: int = 4):

    """
    finds the next available slot, tries 30 minute intervals (intervals can be changed)
    """

    tz = pytz.timezone("Europe/Istanbul")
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
        print("✅ Randevu oluşturuldu:", event.get("htmlLink"))

        return {
            "status": "confirmed",
            "event_link": event.get("htmlLink"),
        }

    except Exception as e:
        print("❌ Error while confirming event:", e)
        return {
            "status": "error",
            "message": "Onaylı randevuyu oluştururken bir hata oluştu."
        }


def handle_appointment_request(user_txt: str) -> dict:
    """
       Handles the full appointment flow from natural user input:
       - Parses date/time/service/email
       - Checks availability
       - Suggests new slot if needed
       - Waits for user confirmation (you handle that in app.py)
       Returns a dict with 'status' and 'message'
       """

    result = schedule_event(user_txt)

    if result["status"] == "success":
        return{
            "status": "completed",
            "event_link": result.get("event_link") #güvenli erişim için .get() kullanılır
        }

    elif result["status"] == "suggestion":
        return {
            "status": "suggestion",
            "suggestion": result
        }

    elif result["status"] == "missing_email":
        return {"status": "missing_email"}

    elif result["status"] == "unavailable":
        return {"status": "unavailable"}

    else:
        return {
            "status": "error",
            "message": result["message"]
        }