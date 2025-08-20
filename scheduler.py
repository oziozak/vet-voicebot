import asyncio
import logging
import re
from datetime import datetime, timedelta
import pytz

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.future import select
from settings import settings
from database import get_async_session, User
from appointment_service import find_future_events, refresh_available_slots_for_day
from notifications import send_sms
from utils import format_datetime_for_speech

logger = logging.getLogger(__name__)

async def check_and_send_reminders():
    """
    Yaklaşan randevuları kontrol eder ve sahiplerine hatırlatma SMS'i gönderir.
    Bu fonksiyon, zamanlayıcı tarafından periyodik olarak (örn: saatte bir) çalıştırılır.
    """

    logger.info("⏰ Hatırlatma görevi çalıştırılıyor...")
    try:

        # 1. Zaman aralığını belirle: "şimdiden önümüzdeki 24 saate kadar"
        tz = pytz.timezone(settings.CALENDAR_TIMEZONE)
        today = datetime.now(tz).date()
        tomorrow = today + timedelta(days=1)

        # 2. Google Calendar'dan TÜM gelecek randevuları al
        all_events = await find_future_events()

        # 3. Sadece önümüzdeki 24 saat içinde olanları filtrele
        upcoming_events =[
            event for event in all_events if (
                datetime.fromisoformat(event['start']['dateTime']).date() == tomorrow
            )
        ]

        if not upcoming_events:
            logger.info("✅ Önümüzdeki 24 saat içinde yaklaşan randevu bulunamadı.")
            return

        logger.info(f"ℹ️ {len(upcoming_events)} adet yaklaşan randevu bulundu. SMS gönderimi başlıyor...")

        # 4. Veritabanı oturumu aç ve randevuları döngüye al
        async with get_async_session() as db:
            for event in upcoming_events:
                logger.info(f"İŞLENEN AÇIKLAMA: >>>{event.get('description', '')}<<<")
                description = event.get('description', '')
                # 5. Randevu açıklamasından sahibinin e-postasını ayıkla
                email_match = re.search(r'([\w\.-]+@[\w\.-]+)', description)
                owner_email = email_match.group(1) if email_match else None

                if owner_email:
                    # 6. E-posta ile veritabanından kullanıcıyı ve telefon numarasını bul
                    result = await db.execute(select(User).filter(User.email == owner_email))
                    user = result.scalar_one_or_none()

                    if user and user.phone_number:
                        # 7. SMS metnini oluştur ve gönder
                        event_summary = event.get('summary', 'Randevunuz')
                        human_time = format_datetime_for_speech(event['start'].get('dateTime'))
                        sms_body = f"Hatırlatma: Merhaba {user.full_name}, Veti Kliniği'ndeki '{event_summary}' başlıklı randevunuz yarın, {human_time}."
                        await send_sms(to_number=user.phone_number, body=sms_body)
                    else:
                        logger.warning(f"Kullanıcı {owner_email} için telefon numarası bulunamadı, SMS gönderilemedi.")

    except Exception as e:
        logger.error(f"❌ Hatırlatma gönderimi sırasında kritik bir hata oluştu: {e}", exc_info=True)


async def refresh_cache_for_next_n_days(n: int = 7):
    """Bugünden başlayıp N gün sonrası için müsait slotları hesaplayıp önbelleğe yazar."""
    if not settings.SLOT_CACHE_ENABLED: return

    logger.info(f"Önümüzdeki {n} gün için slot önbelleği yenileme görevi başlıyor...")
    base_date = datetime.now().date()
    tasks = []
    for i in range(n):
        target_day = (base_date + timedelta(days=i)).isoformat()
        tasks.append(refresh_available_slots_for_day(target_day))

    await asyncio.gather(*tasks)
    logger.info("✅ Slot önbelleği yenileme görevi tamamlandı.")


def initialize_scheduler():
    """
    Zamanlayıcıyı (Scheduler) başlatır ve periyodik görevi ayarlar.
    """
    global _scheduler
    if _scheduler:
        return
    _scheduler = AsyncIOScheduler(timezone="Europe/Istanbul")
    _scheduler.start()

    scheduler = AsyncIOScheduler(timezone=settings.CALENDAR_TIMEZONE)
    # Görevi her saat başı çalışacak şekilde ayarla
    scheduler.add_job(check_and_send_reminders, 'cron', hour=7, minute=0, id="reminder_job")
    #scheduler.add_job(check_and_send_reminders, 'interval', minutes=1, id="reminder_job") # <=== test için lazım
    scheduler.start()
    logger.info("✅ Randevu hatırlatma zamanlayıcısı başarıyla başlatıldı ve saatte bir çalışacak şekilde ayarlandı.")

    if settings.SLOT_CACHE_ENABLED:
        scheduler.add_job(
            refresh_cache_for_next_n_days,  # GÜNCELLENDİ
            "interval",
            hours=1,
            kwargs={"n": settings.SLOT_CACHE_HORIZON_DAYS},
            id="slot_cache_refresh_hourly",
            replace_existing=True,
        )
        logger.info("Slot cache job scheduled (hourly).")