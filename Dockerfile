# ----- 1. Dependencies Katmanı (Cache için) -----
FROM python:3.12-slim AS deps

# Çalışma dizini
WORKDIR /app

# Sadece requirements dosyasını kopyalayıp, sistem ve pip bağımlılıklarını kur
# Böylece requirements.txt değişmedikçe bu katman cache’den gelir
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential \
      portaudio19-dev \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip install --upgrade pip

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


# ----- 2. Uygulama Katmanı -----
FROM python:3.12-slim AS runtime

WORKDIR /app

# Önceden kurulmuş tüm pip paketlerini buraya kopyala
COPY --from=deps /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
# Eğer virtualenv kullanıyorsanız, onun yolunu da kopyalayın

# Sadece ihtiyaç duyduğunuz dosyaları kopyalayın
# (örn. .env, app klasörü, agent.py vs)
COPY app.py agent.py logger_config.py database.py models.py ./
COPY templates/ templates/     # varsa
COPY static/ static/           # varsa

# Uygulamanın dinleyeceği port
EXPOSE 8000

# Production modu için
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
