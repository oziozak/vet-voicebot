import time
import json
import logging
from urllib.parse import quote_plus
from settings import settings
from twilio.twiml.voice_response import Gather
import redis

SPEECH_CACHE_TTL_SEC = 180
logger = logging.getLogger(__name__)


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
    """Belirli bir arama için Redis cache'ine anahtar-değer çifti ekler."""
    if not getattr(settings, "redis_client", None):
        return
    # call_sid'yi ana anahtar, içindeki verileri bir sözlük olarak saklayacağız.
    # Bu, tüm arama verilerini tek bir Redis anahtarında gruplamayı sağlar.
    cache_key = f"cache:{call_sid}"

    # Mevcut veriyi oku
    try:
        current_data_str = settings.redis_client.get(cache_key)  # type: ignore[union-attr]
        current_data = json.loads(current_data_str) if current_data_str else {}
    except (json.JSONDecodeError, TypeError):
        current_data = {}
    except redis.exceptions.RedisError as e:
        logger.warning("⚠️ Redis unavailable in cache_set_value (key=%s): %s", key, e)
        return

    # Yeni değeri ekle/güncelle
    current_data[key] = value

    # Güncellenmiş sözlüğü JSON formatında Redis'e yaz ve TTL ayarla
    try:
        settings.redis_client.setex(cache_key, SPEECH_CACHE_TTL_SEC, json.dumps(current_data))  # type: ignore[union-attr]
    except redis.exceptions.RedisError as e:
        logger.warning("⚠️ Redis unavailable in cache_set_value (setex key=%s): %s", key, e)


def cache_get_value(call_sid: str, key: str) -> any:
    """Belirli bir arama için Redis cache'den bir değeri okur."""
    if not getattr(settings, "redis_client", None):
        return None
    cache_key = f"cache:{call_sid}"

    try:
        data_str = settings.redis_client.get(cache_key)  # type: ignore[union-attr]
    except redis.exceptions.RedisError as e:
        logger.warning("⚠️ Redis unavailable in cache_get_value (key=%s): %s", key, e)
        return None
    if not data_str:
        return None

    try:
        data = json.loads(data_str)
        return data.get(key)
    except (json.JSONDecodeError, TypeError):
        return None
