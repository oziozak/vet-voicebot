import datetime
import re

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


def is_valid_email(email: str) -> bool:
    """Basit bir regex ile bir e-postanın geçerli formatta olup olmadığını kontrol eder."""
    if not email:
        return False
    # Temel format kontrolü: içerisinde @ olmalı ve @'den sonra en az bir nokta olmalı.
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return re.match(pattern, email) is not None