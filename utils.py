import datetime
import re
import logging
import logger_config
from typing import Optional
from zemberek import TurkishMorphology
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
