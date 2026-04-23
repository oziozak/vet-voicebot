# University Staging Durumu ve Kalan İşler
Güncelleme: 2026-04-23

Bu dosya, üniversite veteriner randevu akışı için mevcut staging durumunu tek yerde toplar. Dağınık rollout / checklist / özet dosyaları yerine bu dosya referans alınmalıdır.

## Mevcut Durum

- Backend staging Render üzerinde çalışıyor.
- Frontend staging Vercel üzerinde çalışıyor.
- Google Calendar entegrasyonu staging'de çalışıyor.
- Verimor SMS entegrasyonu henüz tamamlanmadı.
- Istanbul University production domain ve kurumsal gönderici e-posta bilgileri henüz netleşmedi.

## Test Edildi ve Geçti

- Kullanıcı kayıt olma
- Kullanıcı giriş yapma
- Şifremi unuttum akışı
- Şifre sıfırlama akışı
- Aynı eski şifreyle reset etmeyi engelleme
- 8 karakter altı şifreyi engelleme
- Veteriner listesi görüntüleme
- Slot listeleme
- Randevu oluşturma
- Hasta tarafında `Randevularım` görüntüleme
- Hasta tarafından randevu iptali
- İptal edilen slotun tekrar rezerve edilebilir hale gelmesi
- Aynı slot için double-booking koruması
- Concurrency yük testi
  - beklenen sonuç alındı: `1 success / 49 slot_unavailable / 0 error`
- Veteriner hesabıyla giriş
- Veteriner paneli
- Veteriner tarafında slot oluşturma
- Veteriner tarafında sadece uygun slotları silme
- Dolu / bağlı slotları silememe
- Veteriner tarafından randevu iptali
- Rebooking link üretimi
- Rebooking akışı
- Rebooking token'ının tek kullanımlık olması
- Yetki kontrolü
  - hasta vet dashboard'a giremiyor
  - vet sadece kendi slot ve randevularını görüyor
- Mobil / responsive smoke testi
- Türkçe metin düzenlemeleri
- Reset sonrası login sayfasına yönlendirme

## Bilinen Açık Konular

### 1. Verimor SMS

Şu an staging loglarında görülen durum:

- Verimor isteği gerçekten atılıyor
- Ancak provider `401 Geçersiz kullanıcı adı/şifre` dönüyor
- Retry queue çalışıyor
- Bu yüzden SMS testi fonksiyonel olarak tamamlandı sayılamaz

Bu konu Verimor yanıtı geldikten sonra tekrar doğrulanacak.

### 2. Rebooking Calendar Metni

- Rebook edilen randevunun Google Calendar görünümü veteriner tarafı için daha anlaşılır hale getirilebilir
- Bu bir UX iyileştirmesi, launch blocker değil

### 3. Production Domain / Gönderici Bilgileri

- `ALLOWED_HOSTS` için gerçek production backend domain'i gerekiyor
- `UNIVERSITY_WEB_URL` için gerçek production frontend domain'i gerekiyor
- SendGrid / üniversite kurumsal gönderici ayarları production öncesi netleşmeli

## Şu An Kalan Testler

Verimor tarafı çözülene kadar büyük website testi kalmadı. Kalan işler:

1. Verimor düzeltildikten sonra tekrar test edilecekler
   - booking SMS
   - vet cancel + rebooking SMS
   - gerçek telefona teslim doğrulaması

2. Production öncesi son kontroller
   - `.env.production` son kontrolü
   - gerçek production domainlerle preflight
   - production deploy health check

3. Gerekirse stakeholder / UAT
   - üniversite tarafı demo
   - son kullanıcı kabulü

## Production'a Geçmeden Önce

Production'a geçmeden önce aşağıdakiler net olmalı:

1. Verimor staging veya production testinde başarılı SMS kabulü / teslimi
2. Istanbul University domain bilgileri
3. Kurumsal gönderici e-posta / sender setup
4. Production env tamamlanması
5. Son smoke test

## Not

Staging website tarafında ana akışlar şu an büyük ölçüde tamamlanmış durumda. Bundan sonraki ana blocker uygulama mantığı değil, dış servis / production operasyon hazırlığıdır.
