import time
from urllib.parse import quote_plus
from settings import settings
from fastapi import Request, HTTPException
from twilio.twiml.voice_response import Gather
from twilio.request_validator import RequestValidator

validator = RequestValidator(settings.TWILIO_AUTH_TOKEN)
SPEECH_CACHE_TTL_SEC = 180
SPEECH_CACHE: dict[str, dict] = {}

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

def _normalize_caller_phone(s: str | None, fallback: str | None = None) -> str | None:
    """Query'den gelen '+' boşluğa dönüşebiliyor; formdaki From'u tercih et.
    Boşlukları kırp, başı '+' değil ve rakamla başlıyorsa '+' ekle."""
    s = (s or "").strip()
    if (not s) and fallback:
        s = (fallback or "").strip()
    if s and s[0].isdigit():  # örn. ' 9055...' gibi durumlar
        s = "+" + s
    return s or None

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
