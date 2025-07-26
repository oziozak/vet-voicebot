# 1. Adım: Temel imajı belirle
# Uygulamamızın çalışacağı temel ortamı seçiyoruz. Python 3.12'nin hafif bir versiyonu.
FROM python:3.12-slim

# 2. Adım: Çalışma dizinini ayarla
# Konteynerin içindeki ana klasörümüz burası olacak.
WORKDIR /app

# 3. Adım: Bağımlılıkları kur
# Önce sadece gereksinimler dosyasını kopyalayıp kuruyoruz.
# Bu katmanlama, kodumuzu her değiştirdiğimizde kütüphanelerin tekrar tekrar kurulmasını engeller.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential \
      portaudio19-dev \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip install --upgrade pip

COPY requirements.txt .
RUN pip install -r requirements.txt

# 4. Adım: Proje kodunu konteynere kopyala
# Geriye kalan tüm proje dosyalarını /app klasörünün içine kopyala.
COPY . .

# 5. Adım: Sunucunun çalışacağı portu dış dünyaya aç
# FastAPI sunucumuz 8000 portunda çalışacak.
EXPOSE 8000

# 6. Adım: Konteyner çalıştığında hangi komutun çalışacağını belirt
# Bu, 'uvicorn app:app --host 0.0.0.0 --port 8000' komutunu çalıştırır.
# --host 0.0.0.0, konteynerin dışından gelen isteklere cevap vermesini sağlar.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]