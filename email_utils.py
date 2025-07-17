import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

def send_confirmation_email(recipient_email: str, summary: str, start_time_str: str, event_link: str):
    """Kullanıcıya randevu onay e-postası gönderir."""

    sender_email = os.getenv("EMAIL_HOST_USER")
    password = os.getenv("EMAIL_HOST_PASSWORD")

    if not all ([sender_email, password]):
        print("HATA: E-posta göndermek için .env dosyasında gerekli bilgiler eksik.")
        return

    message = MIMEMultipart("alternative")
    message["Subject"] = f"Randevu Onayı: {summary}"
    message["From"] = sender_email
    message["To"] = recipient_email

    #E-posta içeriği

    text = f"""
        Merhaba,
        Randevunuz başarıyla oluşturulmuştur.
        Detaylar:
        - Konu: {summary}
        - Zaman: {start_time_str}
        - Takviminize eklemek için link: {event_link}
        """

    try:
        with open('email_template.html', 'r', encoding='utf-8') as f:
            html_template = f.read()
    except FileNotFoundError:
        print("HATA: email_template.html dosyası bulunamadı.")
        return

    html_body = html_template.format(
        summary=summary,
        start_time_str=start_time_str,
        event_link=event_link,
    )

    part = MIMEText(html_body, "html")
    message.attach(part)

    try:
        # Gmail SMTP sunucusuna bağlan
        server = smtplib.SMTP(os.getenv("EMAIL_HOST"), int(os.getenv("EMAIL_PORT")))
        server.starttls()  # Güvenli bağlantı için
        server.login(sender_email, password)
        server.sendmail(sender_email, recipient_email, message.as_string())
        server.quit()
        print(f"✅ Onay e-postası {recipient_email} adresine başarıyla gönderildi.")
    except Exception as e:
        print(f"❌ E-posta gönderilirken bir hata oluştu: {e}")

