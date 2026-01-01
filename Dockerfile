# Basitleştirilmiş & Prod-ready Dockerfile

# 1. Temel imaj
FROM python:3.12-slim

# 2. Logların hemen görünmesi için
ENV PYTHONUNBUFFERED=1

# 3. Çalışma dizini
WORKDIR /app

# 4. Sistem bağımlılıkları
RUN apt-get update && apt-get install -y \
    build-essential \
    portaudio19-dev \
    ca-certificates \
    openssl \
    --no-install-recommends && \
    update-ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# 5. Pip & setuptools güncelle
RUN pip install --upgrade pip setuptools

# 6. Önce requirements.txt'i kopyala ve yükle
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN pip install --no-cache-dir gunicorn

# 7. Ardından tüm proje dosyalarını kopyala
COPY . .

# 8. Varsayılan port (Render gibi PaaS'lar $PORT sağlar)
EXPOSE 8000

# 9. Prod server: Gunicorn + Uvicorn worker
CMD ["gunicorn", "-k", "uvicorn.workers.UvicornWorker", "main:app", "--bind", "0.0.0.0:8000", "--forwarded-allow-ips", "*"]