# app.py (Son ve Temiz Hali)

import logging
from fastapi import FastAPI, Request, Depends
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Gather
from contextlib import asynccontextmanager

# Kendi modüllerimiz
from agent import LangChainAgent
import logger_config
from database import create_tables, User
from auth import auth_backend, fastapi_users, google_oauth_client


# Uygulama başlangıcında veritabanı tablolarını oluşturan fonksiyon
@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Uygulama başlıyor...")
    await create_tables()
    print("Veritabanı tabloları kontrol edildi/oluşturuldu.")
    yield
    print("Uygulama kapanıyor...")

# --- FastAPI ve Agent Kurulumu ---
app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    lifespan=lifespan
)
logger_config.setup_logging()
agent = LangChainAgent()


# Bu üç satır, /login, /logout, /auth/google/authorize, /users/me gibi
# onlarca hazır adresi (endpoint) uygulamamıza ekler.

app.include_router(
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"]
)

app.include_router(
    fastapi_users.get_oauth_router(google_oauth_client, auth_backend, SECRET),
    prefix="/auth",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_users_router(User, None), prefix="/users", tags=["users"]
)

# Örnek korumalı endpoint (sadece giriş yapanlar erişebilir)
@app.get("/dashboard")
async def authenticated_route(user: User = Depends(fastapi_users.current_user(active=True))):
    return {"message": f"Hoş geldin {user.email}!", "user_id": user.id}

# --- MEVCUT SESLİ ASİSTAN ROTALARI ---
@app.get("/")
def read_root():
    """API'nin çalışıp çalışmadığını kontrol etmek için basit bir endpoint."""
    return {"message": "Veteriner Asistanı API'sine hoş geldiniz!"}


@app.post("/voice")
async def voice_webhook():
    """Arama geldiğinde TwiML ile cevap vererek konuşmayı başlatır."""
    response = VoiceResponse()

    response.say("Merhaba, ben Veti. Size nasıl yardımcı olabilirim?", language="tr-TR")

    # Twilio'ya konuşmayı dinlemesini, bitince metne çevirip /handle-speech adresine yollamasını söyle
    response.gather(
        input='speech',
        action='/handle-speech',
        method='POST',
        speech_timeout='auto',
        language='tr-TR'
    )

    return Response(content=str(response), media_type="application/xml")


@app.post("/handle-speech")
async def handle_speech(request: Request):
    """Twilio'nun <Gather> ile yakaladığı metni işler ve konuşma döngüsünü devam ettirir."""

    form_data = await request.form()
    user_text = form_data.get('SpeechResult', '')

    logging.info(f"-> Twilio Transkripti: '{user_text}'")

    response = VoiceResponse()

    if user_text:
        # Metni LangChain ajanına gönder
        agent_response_data = agent.run(user_text)
        agent_text_response = agent_response_data.get('output', 'Üzgünüm, bir sorun oluştu.')

        logging.info(f"<- Ajanın Cevabı: '{agent_text_response}'")

        # Ajanın cevabını kullanıcıya sesli olarak oku
        response.say(agent_text_response, language="tr-TR")
    else:
        # Twilio bir şey duyamadıysa
        response.say("Üzgünüm, sizi anlayamadım. Lütfen tekrar dener misiniz?", language="tr-TR")

    # Konuşma döngüsünü devam ettirmek için tekrar dinlemeye başla
    response.gather(
        input='speech',
        action='/handle-speech',
        method='POST',
        speech_timeout='auto',
        language='tr-TR'
    )

    return Response(content=str(response), media_type="application/xml")