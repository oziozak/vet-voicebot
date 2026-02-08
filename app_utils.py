import time
import json
import logging
from urllib.parse import quote_plus
from settings import settings
from twilio.twiml.voice_response import Gather

SPEECH_CACHE_TTL_SEC = 180
logger = logging.getLogger(__name__)

# Simple in-process cache (Redis removed).
# Keyed by call_sid; stores a dict of values + expiration.
_MEM_CACHE: dict[str, tuple[float, dict]] = {}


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
                      speech_timeout: str = "auto",
                      expect_email: bool = False) -> Gather:
    action_url = build_action_url(next_path, caller_phone, clinic_id)

    # E-posta bekliyorsak, Twilio'ya ipucu verelim
    hints = "hotmail.com, gmail.com, outlook.com, yahoo.com, mail.com" if expect_email else None

    g = Gather(
        input="speech",
        action=action_url,
        method="POST",
        speech_timeout="auto",
        language="tr-TR",
        barge_in=True,
        hints = hints
    )
    if say_text:
        g.say(say_text, language="tr-TR")
    return g


def cache_set_speech(call_sid: str, text: str) -> None:
    cache_set_value(call_sid, "speech_text", text)

def cache_get_speech(call_sid: str) -> str|None:
    return cache_get_value(call_sid, "speech_text")


def _normalize_caller_phone(s: str | None, fallback: str | None = None) -> str | None:
    """Query'den gelen '+' boşluğa dönüşebiliyor; formdaki From'u tercih et.
    Boşlukları kırp, başı '+' değil ve rakamla başlıyorsa '+' ekle."""
    s = (s or "").strip()
    if (not s) and fallback:
        s = (fallback or "").strip()
    if s and s[0].isdigit():  # örn. ' 9055...' gibi durumlar
        s = "+" + s
    return s or None

def cache_set_value(call_sid: str, key: str, value: any):
    """Belirli bir arama için kısa ömürlü in-process cache'e anahtar-değer yazar."""
    if not call_sid:
        return
    now = time.time()
    expires_at = now + SPEECH_CACHE_TTL_SEC
    _, current = _MEM_CACHE.get(call_sid, (0.0, {}))
    if not isinstance(current, dict):
        current = {}
    current[key] = value
    _MEM_CACHE[call_sid] = (expires_at, current)


def cache_get_value(call_sid: str, key: str) -> any:
    """Belirli bir arama için kısa ömürlü in-process cache'den değer okur."""
    if not call_sid:
        return None
    entry = _MEM_CACHE.get(call_sid)
    if not entry:
        return None
    expires_at, data = entry
    if time.time() > expires_at:
        _MEM_CACHE.pop(call_sid, None)
        return None
    if not isinstance(data, dict):
        return None
    return data.get(key)
