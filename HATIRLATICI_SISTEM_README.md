# 🔔 Hatırlatıcı Sistemi (Reminder System)

## ✨ Özellikler

- ✅ **Multi-Tenant**: Her klinik için ayrı ayrı çalışır
- ✅ **SMS Hatırlatıcı**: Yarın randevusu olan kullanıcılara SMS gönderir
- ✅ **Email Hatırlatıcı**: Yarın randevusu olan kullanıcılara email gönderir
- ✅ **Otomatik Zamanlama**: Her gün saat 07:00'da otomatik çalışır
- ✅ **Veritabanı Entegrasyonu**: Aktif klinikleri ve kullanıcıları DB'den çeker
- ✅ **Google Calendar Entegrasyonu**: Randevuları Google Calendar'dan alır

## 🏗️ Mimari

### Scheduler (`scheduler.py`)

1. **`check_and_send_reminders()`**: Ana hatırlatıcı fonksiyonu
   - Her aktif klinik için çalışır
   - Yarın için randevuları bulur
   - SMS ve email gönderir

2. **`_iter_all_clinic_ctxs()`**: Veritabanından tüm aktif klinikleri çeker
   - Multi-tenant yapıya uygun
   - Her kliniğin kendi timezone'u, calendar_id'si vb. bilgilerini alır

3. **`warm_cache_for_horizon()`**: Slot cache'ini doldurur
   - Her klinik için gelecek N gün için slotları hesaplar
   - Performans optimizasyonu

### Zamanlama

```python
# Her gün saat 07:00'da çalışır
_scheduler.add_job(
    check_and_send_reminders,
    'cron',
    hour=7,
    minute=0,
    id="reminder_job"
)
```

## 📝 Yapılan Değişiklikler

### 1. Multi-Tenant Desteği Eklendi

**Önce:**
```python
# Hard-coded, tek klinik
def _iter_all_clinic_ctxs():
    yield default_clinic_ctx()
```

**Sonra:**
```python
# Database'den tüm aktif klinikleri çeker
async def _iter_all_clinic_ctxs():
    async with get_async_session() as db:
        result = await db.execute(
            select(Clinic).where(Clinic.is_active == True)
        )
        # Her klinik için ClinicCtx oluştur
```

### 2. Clinic ID Filtresi Eklendi

**Önce:**
```python
# Tüm kullanıcılarda arama yapıyordu (YANLIŞ!)
result = await db.execute(select(User).filter(User.email == owner_email))
```

**Sonra:**
```python
# Sadece ilgili kliniğin kullanıcılarında arama (DOĞRU!)
result = await db.execute(
    select(User).filter(
        User.email == owner_email,
        User.clinic_id == int(clinic.id)
    )
)
```

### 3. Email Hatırlatıcısı Eklendi

**Önce:**
```python
# Sadece SMS gönderiliyordu
await send_sms(to_number=user.phone_number, body=sms_body)
```

**Sonra:**
```python
# Hem SMS hem email gönderiliyor
await send_sms(to_number=user.phone_number, body=sms_body, fire_and_forget=True)
await send_appointment_email(
    clinic=clinic,
    recipient_email=user.email,
    summary=f"Hatırlatma: {event_summary}",
    start_time_str=human_time,
    event_link=event_link
)
```

### 4. Hard-Coded Klinik İsmi Kaldırıldı

**Önce:**
```python
sms_body = f"Hatırlatma: Merhaba {user.full_name}, Veti Kliniği'ndeki..."
```

**Sonra:**
```python
sms_body = f"Hatırlatma: Merhaba {user.full_name}, {clinic.name}'deki..."
```

## 🧪 Test Etme

### 1. Otomatik Testler (Unit Tests)

```bash
# Tüm testleri çalıştır
python -m pytest tests/test_reminders.py -v

# Belirli bir test çalıştır
python -m pytest tests/test_reminders.py::TestReminders::test_check_and_send_reminders_with_appointments -v -s

# Loglı çalıştır
python -m pytest tests/test_reminders.py -v -s --log-cli-level=INFO
```

### 2. Manuel Test (Gerçek Veritabanı ile)

```bash
# Python script olarak çalıştır
python tests/test_reminders.py

# VEYA tek satırda
python -c "import asyncio; from tests.test_reminders import manual_test_reminders; asyncio.run(manual_test_reminders())"
```

### 3. Scheduler'ı Manuel Çalıştırma

```python
import asyncio
from scheduler import check_and_send_reminders

# Hatırlatıcıları şimdi gönder
asyncio.run(check_and_send_reminders())
```

## 🔧 Yapılandırma

### Settings (`settings.py`)

```python
# Hatırlatıcı zamanlaması
# scheduler.py içinde cron job olarak ayarlanır:
# hour=7, minute=0  -> Her gün saat 07:00

# SMS ayarları
TWILIO_ACCOUNT_SID = "..."
TWILIO_AUTH_TOKEN = "..."
TWILIO_PHONE_NUMBER = "+1234567890"
SEND_TRANSACTIONAL_SMS = True

# Email ayarları
SENDGRID_API_KEY = "..."
SENDGRID_FROM_EMAIL = "noreply@yourdomain.com"
SENDGRID_FROM_NAME = "VetiAsistan"
```

### Database

Her kliniğin kendi ayarları:
- `google_calendar_id`: Google Calendar ID
- `timezone`: Saat dilimi (örn: "Europe/Istanbul")
- `email`: Klinik email adresi
- `is_active`: Aktif/pasif durumu

## 📋 Test Senaryoları

### Test 1: Veritabanından Klinik Çekme
```bash
pytest tests/test_reminders.py::TestReminders::test_iter_all_clinic_ctxs -v
```
**Beklenen Sonuç:** En az 1 aktif klinik bulunmalı

### Test 2: Randevu Yoksa
```bash
pytest tests/test_reminders.py::TestReminders::test_check_and_send_reminders_no_appointments -v
```
**Beklenen Sonuç:** SMS/email gönderilmemeli

### Test 3: Randevu Varsa
```bash
pytest tests/test_reminders.py::TestReminders::test_check_and_send_reminders_with_appointments -v -s
```
**Beklenen Sonuç:** Hem SMS hem email gönderilmeli

### Test 4: Multi-Tenant İzolasyon
```bash
pytest tests/test_reminders.py::TestReminders::test_reminder_multi_tenant_isolation -v
```
**Beklenen Sonuç:** Her klinik için ayrı ayrı çalışmalı

## 🚀 Production'a Alma

### 1. Sistem Kontrolü

```bash
# Database'de aktif klinik var mı?
sqlite3 vet_clinic.db "SELECT id, name, is_active FROM clinics WHERE is_active=1;"

# Yarın randevu var mı? (manuel kontrol için Google Calendar'a bakın)
```

### 2. İlk Çalıştırma

```bash
# Application başlatıldığında scheduler otomatik olarak çalışır
# main.py içinde initialize_scheduler() çağrılır
uvicorn main:app --reload
```

### 3. Manuel Tetikleme (Test için)

```python
# Python console'dan
import asyncio
from scheduler import check_and_send_reminders

asyncio.run(check_and_send_reminders())
```

### 4. Logları Kontrol Etme

```bash
# Uygulama loglarını izle
tail -f app.log

# Hatırlatıcı loglarını filtrele
grep "Hatırlatma" app.log
grep "📱 SMS hatırlatıcısı" app.log
grep "📧 Email hatırlatıcısı" app.log
```

## 🔍 Troubleshooting

### Hatırlatıcı Gönderilmiyor

1. **Klinik aktif mi?**
   ```sql
   SELECT id, name, is_active FROM clinics;
   ```

2. **Google Calendar erişimi var mı?**
   - `gcloud-credentials.json` dosyası doğru mu?
   - Calendar ID doğru mu?

3. **Yarın randevu var mı?**
   - Google Calendar'da yarın için randevu oluştun

4. **Kullanıcı bilgileri doğru mu?**
   ```sql
   SELECT email, phone_number, clinic_id FROM users WHERE email='test@example.com';
   ```

5. **SMS/Email ayarları doğru mu?**
   - `.env` dosyasında `SENDGRID_API_KEY` var mı?
   - `.env` dosyasında `TWILIO_*` ayarları var mı?

### Log Mesajları

- ✅ `✅ {clinic.name} için hatırlatma işlemi tamamlandı.` → Başarılı
- ⚠️ `⚠️ Kullanıcı {email} bulunamadı` → User kaydı yok veya farklı klinike ait
- ❌ `❌ SMS hatırlatıcısı gönderilemedi` → Twilio hatası
- ❌ `❌ Email hatırlatıcısı gönderilemedi` → SendGrid hatası

## 📊 Örnek Log Çıktısı

```
⏰ Hatırlatma görevi çalıştırılıyor...
🔍 Hatırlatmalar kontrol ediliyor: clinic='İstanbul Veteriner Kliniği' (ID: 1)
ℹ️ İstanbul Veteriner Kliniği: 2 adet yaklaşan randevu bulundu. Bildirimler gönderiliyor...
📱 SMS hatırlatıcısı gönderildi: +905551234567
📧 Email hatırlatıcısı gönderildi: test@example.com
📱 SMS hatırlatıcısı gönderildi: +905559876543
📧 Email hatırlatıcısı gönderildi: user2@example.com
✅ İstanbul Veteriner Kliniği için hatırlatma işlemi tamamlandı.
```

## 🎯 Sonraki Adımlar

- [ ] Hatırlatıcı zamanını `.env` dosyasından ayarlanabilir yap
- [ ] Hatırlatıcı gönderme süresini randevu başlamadan X saat önce ayarlanabilir yap
- [ ] Email template'ini özelleştir (HTML tasarımı)
- [ ] SMS template'ini klinik bazında özelleştir
- [ ] Hatırlatıcı geçmişi için veritabanı tablosu ekle
- [ ] Dashboard'da hatırlatıcı istatistikleri göster

