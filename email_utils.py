# email_utils.py (YENİ HALİ - SendGrid ile)
import logging
import asyncio
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from schemas import ClinicCtx
from settings import settings

logger = logging.getLogger(__name__)

async def send_appointment_email(
    clinic: ClinicCtx, 
    recipient_email: str, 
    summary: str, 
    start_time_str: str, 
    event_link: str
):
    """
    SendGrid kullanarak dinamik, multi-tenant randevu e-postası gönderir.
    """
    if not settings.SENDGRID_API_KEY:
        logger.error("HATA: SENDGRID_API_KEY .env dosyasında ayarlanmamış.")
        return

    # 1. Kliniğe özel gönderici oluştur
    # Kliniğin veritabanında kayıtlı bir 'email' alanı varsa onu kullan,
    # yoksa varsayılan sistem e-postasını kullan.
    sender_email = clinic.email if hasattr(clinic, 'email') and clinic.email else "randevu-asistani@vet-voicebot.com"
    sender_name = f"{clinic.name} Randevu Sistemi"

    # 2. E-posta şablonunu doldur (templates/email_template.html'i kullan)
    try:
        with open('templates/email_template.html', 'r', encoding='utf-8') as f:
            html_template = f.read()
    except FileNotFoundError:
        logger.error("HATA: templates/email_template.html dosyası bulunamadı.")
        # Fallback olarak düz metin kullan
        html_template = f"<html><body><p>Merhaba, {summary} başlıklı randevunuz {start_time_str} için onaylanmıştır.</p><p><a href='{event_link}'>Takvime Ekle</a></p></body></html>"

    html_content = html_template.format(
        summary=summary,
        start_time_str=start_time_str,
        event_link=event_link,
    )

    # 3. SendGrid Mail objesini oluştur
    message = Mail(
        from_email=(sender_email, sender_name),
        to_emails=recipient_email,
        subject=f"Randevu Onayı: {summary}",
        html_content=html_content
    )

    # 4. API'yi kullanarak gönder
    try:
        sg = SendGridAPIClient(settings.SENDGRID_API_KEY)
        # Senkron fonksiyonu asenkron çalıştır
        response = await asyncio.to_thread(sg.send, message)
        
        if response.status_code in [200, 202]:
            logger.info(f"✅ E-posta {recipient_email} adresine başarıyla gönderildi (Klinik: {clinic.name}).")
        else:
            logger.error(f"❌ E-posta gönderilemedi: {response.body}")
    except Exception as e:
        logger.error(f"❌ E-posta gönderilirken kritik hata: {e}", exc_info=True)
