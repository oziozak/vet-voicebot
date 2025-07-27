import logging
import base64
import json
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional
from fastapi import Request, WebSocket
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Start, Stream

from agent import LangChainAgent
import logger_config

app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    description="LangChain tabanlı bir yapay zeka asistanı için API.",
    version="1.0.0"
)

logger_config.setup_logging()

agent = LangChainAgent()

# İstek ve Cevap modellerini tanımlama
# API'mizin ne tür veri alıp ne tür veri göndereceğini standartlaştırır.

class ChatRequest(BaseModel):
    text: str
    session_id: Optional[str] = None # Gelecekte her kullanıcıya özel hafıza tutmak için

class ChatResponse(BaseModel):
    output: str
    status: str

# API "Endpoint"lerini oluşturma

@app.get("/")
def read_root():
    """API'nin çalışıp çalışmadığını kontrol etmek için basit bir endpoint."""
    return {"message": "Veteriner Asistanı API'sine hoş geldiniz!"}

@app.post("/chat", response_model=ChatResponse)
def handle_chat(request: ChatRequest) -> ChatResponse:
    """
    Kullanıcıdan gelen metni alır, LangChain ajanını çalıştırır
    ve ajanın cevabını döndürür.
    """

    logging.info(f"API'den gelen istek: {request.text}")

    # LangChain ajanını çalıştır
    response_data = agent.run(request.text)

    logging.info(f"API'den gönderilen cevap: {response_data['output']}")

    # Pydantic modelimize uygun bir cevap nesnesi oluşturup döndür
    return ChatResponse(output=response_data['output'], status=response_data['status'])

@app.post("/voice")
async def voice_webbook():
    """Twilio'dan bir arama geldiğinde bu endpoint çağrılır."""
    response = VoiceResponse()

    # Twilio'ya ses akışını başlatmasını söyleyen bir komut ekle
    # Ses akışı, bizim /stream adresimize, WebSocket (wss) üzerinden gönderilecek
    start = Start()
    start.stream(url=f"wss://vet-voicebot.onrender.com/stream")
    response.append(start)

    response.say("Merhaba, ben Sesli Asistan. Size nasıl yardımcı olabilirim?")

    return Response(content=str(response), media_type="application/xml")

@app.websocket("/stream")
async def stream_ws(websocket: WebSocket):
    """Twilio'dan gelen WebSocket bağlantısını ve ses verisini yönetir."""
    await websocket.accept()
    logging.info(f"API'den gelen websocket: {websocket.url}")

    while True:
        try:
            text = await websocket.receive_text()
            message = json.loads(text)
            logging.info(f"API'den gelen websocket: {message}")

            event = message.get('event')

            if event == 'media':
                # ŞİMDİLİK: Gelen ses verisinin boyutunu ekrana basalım
                # Bu, bağlantının çalıştığını ve sesin geldiğini teyit etmemizi sağlar.
                # Bir sonraki adımda bu veriyi Whisper'a göndereceğiz.
                audio_chunk = base64.b64decode(message['media']['payload'])
                logging.info(f"Gelen ses paketi: {len(audio_chunk)} bytes")

        except Exception as e:
            print(f"WebSocket hatası: {e}")
            break

    print("WebSocket bağlantısı kapandı.")