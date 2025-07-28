# Basitleştirilmiş Single-Stage Dockerfile

# 1. Adım: Temel imajı belirle
FROM python:3.12-slim

# 2. Adım: Çalışma dizinini ayarla
WORKDIR /app

# 3. Adım: Sistem bağımlılıklarını kur
RUN apt-get update && apt-get install -y \
    build-essential \
    portaudio19-dev \
    --no-install-recommends && \
    rm -rf /var/lib/apt/lists/*

# 4. Adım: ÖNCE tüm proje dosyalarını kopyala
# Bu, olası tüm "dosya bulunamadı" hatalarını engeller.
COPY . .

# 5. Adım: SONRA Python bağımlılıklarını kur
# requirements.txt dosyasının da artık konteynerin içinde olduğundan eminiz.
RUN pip install --no-cache-dir -r requirements.txt

# 6. Adım: Portu dış dünyaya aç
EXPOSE 8000

# 7. Adım: Konteyneri başlatma komutu
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]