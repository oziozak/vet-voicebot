# Vionera

Veteriner klinikleri için geliştirilen, yapay zeka destekli telefon asistanı ve randevu yönetim sistemi. Bu proje, telefon çağrılarını otomatik olarak yanıtlar, doğal dildeki randevu taleplerini anlar, Google Calendar'a kaydeder ve SMS ile bildirimler gönderir.

## ✨ Özellikler

- **Yapay Zeka Destekli IVR:** Telefon çağrılarını karşılar ve doğal dildeki talepleri anlar.
- **Otomatik Randevu Yönetimi:** `oluşturma`, `iptal etme`, `listeleme` ve `değiştirme` işlemlerini sesli komutlarla yapar.
- **Google Calendar Entegrasyonu:** Alınan randevuları otomatik olarak kliniğin takvimine işler ve müsaitlik kontrolü yapar.
- **Proaktif SMS Bildirimleri:** Randevu oluşturma, güncelleme, iptal ve hatırlatmalar için otomatik SMS gönderir.
- **Yönetim Paneli:** Klinik personelinin randevuları görüntüleyebileceği web tabanlı bir arayüz.

## 🛠️ Teknoloji Yığını

- **Backend:** FastAPI
- **AI & Agent:** LangChain, OpenAI GPT-4
- **Telefoni:** Twilio
- **Veritabanı:** SQLAlchemy, Alembic (PostgreSQL / SQLite)
- **Takvim:** Google Calendar API
- **Doğal Dil Ayrıştırma:** `dateparser`, `rapidfuzz`
---

## 🚀 Quick Start

### 1) Ortam Değişkenleri
Projeyi klonladıktan sonra `.env.example` dosyasını kopyalayarak `.env` oluştur:

```bash
cp .env.example .env
```
Daha sonra .env içindeki değerleri kendi API key / credential bilgilerinizle doldurun.

### 2) Kurulum

Python 3.12 kullanmanız önerilir.
```bash
pip install -r requirements.txt
```

### 3) Veritabanı Migrasyonu (opsiyonel)

Eğer veritabanı migration gerekiyorsa:

```bash
alembic upgrade head
```

### 4) Çalıştırma

Uygulamayı başlatmak için:
```bash
uvicorn app:app --reload --port 8000
```

Ya da agent.py üzerinden:
```
python agent.py
```

## 🧪 Testler

Tüm testleri çalıştırmak için:
```
pytest -q
```

## ⚙️ Versiyonlar

Python 3.12

FastAPI / Uvicorn

LangChain

Twilio SDK

Google API Client

📌 Not

Bu proje kapalı kaynak olarak geliştirilmiştir.
Herhangi bir paylaşım veya dağıtım yapılmayacaktır.
