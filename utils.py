import datetime
import re
import logging
from settings import settings
from typing import Optional, Tuple
from zemberek import TurkishMorphology
from database import SessionLocal, find_user_by_email_for_sms
from notifications import send_sms

_EMAIL_RE = re.compile(r"\(([^()@\s]+@[^()\s]+)\)")

Busy = Tuple[datetime.datetime, datetime.datetime]  # (start, end)

def format_datetime_for_speech(dt_iso_str: str) -> str:
    """ISO formatındaki tarihi '5 Temmuz Cuma, saat 15:00' gibi okunabilir bir formata çevirir."""
    try:
        dt = datetime.datetime.fromisoformat(dt_iso_str)

        days = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        months = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

        day = days[dt.weekday()]
        month = months[dt.month]

        return f"{dt.day} {month} {day}, saat {dt.strftime('%H:%M')}"
    except(ValueError, TypeError):
        return dt_iso_str #hata durumunda orijinal metini returnle


def is_valid_email(email_text: str) -> Optional[str]:
    """
    Konuşmadan metne çevrilmiş bir e-posta metnini, önceliklendirilmiş desen tanıma
    kullanarak temizler, düzeltir ve doğrular.
    """
    if not email_text:
        return None

    # 1. Adım: Tüm metni küçük harfe çevir ve BÜTÜN boşlukları kaldır.
    text = "".join(email_text.lower().split())

    # 2. Adım: Fonetik kelimeleri sembollere çevir.
    # ÖNCELİKLENDİRME: Önce en uzun ve en olası kalıpları ('edat') ara.
    # Bu, 'edat' kelimesinin yanlışlıkla 'ed' ve 'at' olarak parçalanmasını önler.
    # count=1 parametresi, sadece ilk bulduğu kalıbı değiştirmesini sağlar.
    text = re.sub(r'edat', '@', text, count=1)

    # Eğer metinde hala '@' yoksa, daha kısa kalıpları dene.
    if '@' not in text:
        text = re.sub(r'(et|ed|at)', '@', text, count=1)

    # 'nokta' kelimesini '.' sembolü ile değiştir.
    text = re.sub(r'(nokta|dot)', r'.', text)

    # 3. Adım: Yaygın domain hatalarını Regex ile düzelt.
    domain_replacements = {
        r'hatm(a|e)?(y)?il': 'hotmail',
        r'hotm(a|e)?(y)?il': 'hotmail',
        r'gim(a|e)?(y)?il': 'gmail',
        r'cim(a|e)?(y)?il': 'gmail',
        r'autluk': 'outlook',
    }
    for pattern, replacement in domain_replacements.items():
        text = re.sub(pattern, replacement, text)

    # 4. Adım: Son halinin geçerli olup olmadığını kontrol et.
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    if re.match(pattern, text):
        return text
    else:
        return None


def initialize_zemberek():
    """Zemberek NLP motorunu başlatır ve bir örneğini (instance) döndürür."""
    logger = logging.getLogger(__name__)
    logger.info("⏳ Zemberek NLP motoru merkezi yerden başlatılıyor...")
    try:
        morphology = TurkishMorphology.create_with_defaults()
        logger.info("✅ Zemberek NLP motoru hazır.")
        return morphology
    except Exception as e:
        logger.error(f"HATA: Zemberek başlatılamadı. Hata: {e}", exc_info=True)
        return None

def _http_status(err:Exception)-> int|None:
    return getattr(getattr(err, "resp", None), "status", None)

def _email_from_event(event: dict) -> Optional[str]:
    """Etkinlik açıklamasından (Sahip: İsim (mail)) e-postayı çek."""
    desc = (event or {}).get("description") or ""
    m = _EMAIL_RE.search(desc)
    return m.group(1) if m else None

async def _sms_to_owner(owner_email: Optional[str], body: str) -> None:
    """Owner e-mail → DB’den telefon bul ve SMS yolla."""
    if not settings.SEND_TRANSACTIONAL_SMS or not owner_email:
        return
    async with SessionLocal() as db:
        user = await find_user_by_email_for_sms(db, owner_email)
        if user and getattr(user, "phone_number", None):
            await send_sms(to_number=user.phone_number, body=body, fire_and_forget=True)


