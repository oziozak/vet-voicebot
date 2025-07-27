# app.py (Son ve Temiz Hali)

import logging
import os
from fastapi import FastAPI, Request
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Gather
from pydantic import BaseModel
from typing import Optional

# Kendi modüllerimizi import edelim
from agent import LangChainAgent
import logger_config

# --- FastAPI ve Agent Kurulumu ---
app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    description="LangChain tabanlı bir yapay zeka asistanı için API.",
    version="1.0.0"
)
logger_config.setup_logging()
agent = LangChainAgent()


# --- API Endpoint'leri ---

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