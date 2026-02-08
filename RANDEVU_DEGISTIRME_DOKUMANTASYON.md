# Randevu Değiştirme (Modify Appointment) Özelliği

## Genel Bakış

Sesli asistan aracılığıyla kullanıcılar mevcut randevularını farklı tarih ve saatlere taşıyabilir. Sistem, randevu değişikliğini Google Calendar ve veritabanında senkron şekilde yönetir ve kullanıcıya SMS/E-posta ile bildirim gönderir.

---

## Özellikler

### ✅ Tamamlanan İşlevler

1. **Orijinal Randevu Bulma**
   - Kullanıcının e-posta, tarih ve saat bilgilerine göre mevcut randevuyu bulur
   - Birden fazla eşleşme varsa kullanıcıya seçenekler sunar

2. **Yeni Zaman Müsaitlik Kontrolü**
   - İstenen yeni tarih/saatin Google Calendar'da müsait olup olmadığını kontrol eder
   - Müsait değilse yakın alternatif slot önerir

3. **Google Calendar Güncellemesi**
   - `google_calendar_client.update_calendar_event()` ile randevuyu günceller
   - Başlangıç ve bitiş zamanlarını yeni değerlerle değiştirir

4. **Veritabanı Senkronizasyonu**
   - `Appointment` tablosundaki `start_time` ve `end_time` kolonlarını günceller
   - Slot cache yönetimi (eski slot müsait hale gelir, yeni slot dolu olur)

5. **Bildirim Sistemi**
   - SMS bildirimi (`notifications.py`)
   - E-posta bildirimi (`email_utils.py`)
   - Güncellenmiş randevu detaylarını içerir

6. **Hata Yönetimi**
   - Google Calendar hatalarında kullanıcıya anlamlı mesaj
   - Veritabanı hatalarında işlem devam eder (Google Calendar başarılıysa)
   - Bildirim hatalarında ana işlem etkilenmez

---

## Kullanım

### Tool: `modify_appointment`

**Lokasyon:** `/tools/appointments.py`

**Parametreler:**
```python
owner_email: str        # Kullanıcının e-posta adresi (kimlik doğrulama için)
current_date: str       # Mevcut randevu tarihi (YYYY-MM-DD formatında)
current_time: str       # Mevcut randevu saati (HH:MM formatında)
new_date: str          # Yeni randevu tarihi (YYYY-MM-DD formatında)
new_time: str          # Yeni randevu saati (HH:MM formatında)
```

**Örnek Kullanım:**
```python
result = await modify_appointment(
    owner_email="user@example.com",
    current_date="2025-10-26",
    current_time="11:00",
    new_date="2025-10-26",
    new_time="14:00"
)
```

---

## Test Senaryoları

### Senaryo 1: Başarılı Randevu Değişikliği
**Kullanıcı:** "Yarın 11'deki randevumu 14:00'e alabilir miyim?"

**Agent Akışı:**
1. Kullanıcı bağlamından e-posta adresini alır
2. "Yarın" → `2025-10-26` olarak çevirir
3. `modify_appointment(owner_email="...", current_date="2025-10-26", current_time="11:00", new_date="2025-10-26", new_time="14:00")`

**Beklenen Yanıt:**
> "Harika! 'Pamuk - Kontrol Randevusu' randevunuz başarıyla 26 Ekim 2025, Pazar günü saat 14:00 olarak güncellendi. Onay SMS'i ve e-postası gönderildi."

---

### Senaryo 2: İstenen Saat Dolu - Alternatif Önerisi
**Kullanıcı:** "Perşembe 10:00'daki randevumu Cuma 10:00'a alabilir miyim?"

**Agent Akışı:**
1. `modify_appointment(...)` çağrısı yapar
2. Tool, Cuma 10:00'ın dolu olduğunu tespit eder
3. Tool, alternatif slot bulur (örn: Cuma 10:30)

**Tool Yanıtı:**
> "Üzgünüm, istediğiniz yeni zaman (2025-10-31 10:00) dolu. Ancak 31 Ekim 2025, Cuma günü saat 10:30 uygun. Bu saat uyar mı?"

**Agent Kullanıcıya:**
> "Üzgünüm, Cuma 10:00 dolu ama 10:30 uygun. Bu saat size uyar mı?"

**Kullanıcı:** "Evet, olur."

**Agent:**
> YENİ `modify_appointment(current_date="2025-10-30", current_time="10:00", new_date="2025-10-31", new_time="10:30")` çağrısı

---

### Senaryo 3: Birden Fazla Randevu Bulunma
**Kullanıcı:** "Yarınki randevumu değiştirmek istiyorum."

**Agent Akışı:**
1. Yarın için randevuları sorgular
2. 2 farklı randevu bulur (örn: 11:00 Kontrol, 15:00 Aşı)

**Tool Yanıtı:**
> "Bu kriterlere uyan birden fazla randevu buldum: 'Pamuk - Kontrol Randevusu' (26 Ekim 2025, saat 11:00), 'Boncuk - Aşı Randevusu' (26 Ekim 2025, saat 15:00). Lütfen hangisini değiştirmek istediğinizi daha spesifik belirtin."

**Agent Kullanıcıya:**
> "Yarın için iki randevunuz var: 11:00'de Pamuk için kontrol ve 15:00'de Boncuk için aşı randevusu. Hangisini değiştirmek istersiniz?"

**Kullanıcı:** "11'deki kontrol randevusunu."

**Agent:**
> `modify_appointment(current_date="2025-10-26", current_time="11:00", ...)` ile devam eder

---

### Senaryo 4: Randevu Bulunamama
**Kullanıcı:** "Pazartesi 14:00'deki randevumu değiştirmek istiyorum."

**Agent Akışı:**
1. `modify_appointment(...)` çağrısı
2. Belirtilen tarih/saatte randevu yok

**Tool Yanıtı:**
> "Belirttiğiniz eski tarih ve saatte (2025-10-27 14:00) size ait bir randevu bulunamadı."

**Agent Kullanıcıya:**
> "Pazartesi 14:00'de bir randevunuz görünmüyor. Tarih veya saati yanlış mı söylediniz? Randevularınızı listelememi ister misiniz?"

---

### Senaryo 5: Eksik Bilgi
**Kullanıcı:** "Randevumu değiştirmek istiyorum."

**Agent:**
> "Tabii ki! Hangi randevunuzu değiştirmek istersiniz? Tarih ve saatini söyler misiniz?"

**Kullanıcı:** "Yarınki randevuyu."

**Agent:**
> "Anladım, yarınki randevunuzu hangi tarihe ve saate taşımak istersiniz?"

**Kullanıcı:** "Öbür güne, aynı saatte."

**Agent:**
> (Yarınki randevunun saatini bulur, örn: 11:00) → `modify_appointment(current_date="2025-10-26", current_time="11:00", new_date="2025-10-27", new_time="11:00")`

---

## Sistem Akış Diyagramı

```
Kullanıcı İsteği
      ↓
Agent - Niyet Tespiti (modify_appointment)
      ↓
Eksik Bilgi Var mı?
   ├─ Evet → Kullanıcıya Sor → Bilgileri Topla → Tekrar Dene
   └─ Hayır → modify_appointment Tool Çağrısı
                     ↓
        1. Validasyon (tarih/saat formatı)
                     ↓
        2. Orijinal Randevuyu Bul
           ├─ Bulunamadı → Hata Mesajı → Agent → Kullanıcıya Bildir
           ├─ Birden Fazla → Seçenekleri Göster → Agent → Kullanıcıya Sor
           └─ Tek Bulundu → Devam Et
                     ↓
        3. Yeni Zamanın Müsaitliğini Kontrol Et
           ├─ Müsait Değil → Alternatif Bul
           │                  ├─ Var → Kullanıcıya Öner → Onay Bekle
           │                  └─ Yok → Hata Mesajı
           └─ Müsait → Devam Et
                     ↓
        4. Google Calendar Güncelle
           ├─ Başarısız → Hata Mesajı
           └─ Başarılı → Devam Et
                     ↓
        5. Veritabanını Güncelle
           - start_time, end_time
           - Slot cache yönetimi
                     ↓
        6. Bildirim Gönder
           - SMS
           - E-posta
                     ↓
        7. Başarı Mesajı → Agent → Kullanıcıya Bildir
```

---

## Agent Prompt Kuralları

Sisteme eklenen yeni prompt kuralları:

```
13. RANDEVU DEĞİŞTİRME: Kullanıcı mevcut bir randevusunu başka bir zamana taşımak 
    istediğinde ('randevumu yarına al', 'saat 2'deki randevumu 4'e kaydır', 
    'randevumu değiştirmek istiyorum' gibi), 'modify_appointment' aracını kullan.
    
    - Bu araç için GEREKLİ parametreler: owner_email, current_date (eski randevu tarihi 
      YYYY-MM-DD formatında), current_time (eski randevu saati HH:MM formatında), 
      new_date (yeni tarih YYYY-MM-DD formatında), new_time (yeni saat HH:MM formatında).
      
    - Eğer kullanıcı sadece "randevumu değiştirmek istiyorum" derse, önce HANGİ 
      randevusunu (eski tarih ve saat) ve NE ZAMANA taşımak istediğini 
      (yeni tarih ve saat) sor.
      
    - Kullanıcı "yarınki randevumu öbür güne al" derse, "yarınki" kısmından eski tarihi, 
      "öbür güne" kısmından da yeni tarihi çıkar. Saat bilgisi yoksa sor.
      
    - Eğer araç "birden fazla randevu bulundu" mesajı döndürürse, kullanıcıya 
      seçenekleri göster ve hangisini değiştirmek istediğini sor.
      
    - Eğer araç "yeni zaman dolu ama alternatif var" mesajı döndürürse, alternatifi 
      kullanıcıya sun ve onay alırsan YENİ bir modify_appointment çağrısı yap 
      (bu sefer alternatif zamanla).
```

---

## Teknik Detaylar

### Veritabanı Değişiklikleri
- `Appointment.start_time` güncellenir
- `Appointment.end_time` güncellenir
- `google_calendar_event_id` değişmez (aynı event güncellenir)

### Slot Cache Yönetimi
```python
# Eski slot artık müsait
add_slot(clinic_id, old_date, old_time)

# Yeni slot artık dolu
drop_slot(clinic_id, new_date, new_time)
```

### Bildirim Formatları

**SMS:**
```
Randevunuz güncellendi! 'Pamuk - Kontrol Randevusu' randevunuz 
26 Ekim 2025, Pazar günü saat 14:00 olarak değiştirildi. VetiAsistan
```

**E-posta:**
- Konu: "Güncellendi: Pamuk - Kontrol Randevusu"
- İçerik: Yeni tarih/saat, Google Calendar linki

---

## Hata Durumları ve Çözümleri

| Hata | Sebep | Çözüm |
|------|-------|-------|
| "Randevu bulunamadı" | Yanlış tarih/saat/email | Kullanıcıya bilgilerini doğrulat, list_appointments ile mevcut randevuları göster |
| "Yeni zaman dolu" | İstenen slot başka randevu var | Alternatif slot öner, kullanıcı kabul ederse tekrar dene |
| "Birden fazla randevu" | Aynı kriterlere uyan 2+ randevu | Seçenekleri göster, kullanıcıdan netleştirme iste |
| "Google Calendar hatası" | API sorunu, yetki problemi | Kullanıcıya "Teknik bir sorun oluştu" de, loglara yaz |
| "Veritabanı hatası" | DB connection, constraint | Google Calendar güncellemesi başarılıysa devam et, logla |

---

## Performans ve Optimizasyon

- **Müsaitlik Kontrolü:** Google Calendar API'dan direkt kontrol (slot cache bypass)
- **Alternatif Slot Arama:** Maksimum 72 saat içinde 30 dakikalık adımlarla
- **Bildirimler:** Asenkron (arkaplanda) gönderilir, ana akışı bloklamaz
- **İdempotency:** Randevu güncellemesi idempotent değil (her çağrı yeni güncelleme)

---

## Güvenlik ve Validasyon

1. **E-posta Doğrulama:** Sadece randevu sahibi değişiklik yapabilir
2. **Tarih/Saat Formatı:** Pydantic ile validasyon (`ModifyAppointmentInput`)
3. **Timezone Handling:** Kliniğin timezone'ı kullanılır
4. **Event ID Kontrolü:** Yanlış randevu güncellemesini önler

---

## Gelecek Geliştirmeler

- [ ] Toplu randevu değiştirme (örn: tüm haftayı kaydırma)
- [ ] Randevu değişikliği geçmişi (audit log)
- [ ] Sık değiştiren kullanıcılar için uyarı sistemi
- [ ] Mobil push notification desteği
- [ ] Randevu değiştirme için self-service web arayüzü

---

## İletişim ve Destek

Bu özellikle ilgili sorular için:
- **Kod Sahibi:** Agent & Appointment Services Team
- **Dokümantasyon:** `RANDEVU_DEGISTIRME_DOKUMANTASYON.md`
- **Test Dosyası:** `tests/test_modify_appointment.py` (oluşturulacak)

---

**Son Güncelleme:** 2025-10-25
**Versiyon:** 1.0.0

