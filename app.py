import logging
import base64
import json
import wave
import io
import os
import audioop
import openai
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional
from fastapi import Request, WebSocket
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
from twilio.rest import Client
from agent import LangChainAgent
import logger_config

app = FastAPI(
    title="Veteriner Kliniği AI Asistanı API",
    description="LangChain tabanlı bir yapay zeka asistanı için API.",
    version="1.0.0"
)

logger_config.setup_logging()
agent = LangChainAgent()
openai_client = openai.OpenAI()
twilio_account_sid = os.getenv("TWILIO_ACCOUNT_SID")
twilio_auth_token = os.getenv("TWILIO_AUTH_TOKEN")
twilio_client = Client(twilio_account_sid, twilio_auth_token)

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
async def voice_webhook():
    """Twilio'dan bir arama geldiğinde bu endpoint çağrılır."""
    response = VoiceResponse()

    # Twilio'ya ses akışını başlatmasını söyleyen bir komut ekle
    # Ses akışı, bizim /stream adresimize, WebSocket (wss) üzerinden gönderilecek
    start = Start()
    start.stream(url=f"wss://vet-voicebot.onrender.com/stream")
    response.append(start)

    response.say(
        "Merhaba, ben Sesli Asistan. Size nasıl yardımcı olabilirim?",
                 language="tr-TR")

    response.gather(
        input='speech',  # Ses girişi bekle
        action='/handle-speech',  # Metni bu adrese yolla
        method='POST',
        speech_timeout='auto',  # Konuşma bitince ne kadar bekleyeceğini otomatik ayarla
        language='tr-TR'  # Türkçe konuşma bekle
    )


    return Response(content=str(response), media_type="application/xml")

@app.websocket("/stream")
async def stream_ws(websocket: WebSocket):
    """Twilio'dan gelen WebSocket bağlantısını ve ses verisini yönetir."""
    await websocket.accept()
    logging.info(f"API'den gelen websocket: {websocket.url}")

    audio_buffer  = bytearray()
    call_sid = None #Aramanın benzersiz kimliğini (ID) saklamak için

    while True:
        try:
            text = await websocket.receive_text()
            message = json.loads(text)
            #logging.info(f"API'den gelen websocket: {message}")

            event = message.get('event')

            if event == 'start':
                # Arama başladığında Twilio bu olayı gönderir.
                # Aramayı daha sonra güncellemek için CallSid'i kaydediyoruz
                call_sid = message.get('start', {}).get('callSid')
                print(f"Arama SID'si alındı: {call_sid}")

            if event == 'media':
                # ŞİMDİLİK: Gelen ses verisinin boyutunu ekrana basalım
                # Bu, bağlantının çalıştığını ve sesin geldiğini teyit etmemizi sağlar.
                # Bir sonraki adımda bu veriyi Whisper'a göndereceğiz.
                audio_chunk = base64.b64decode(message['media']['payload'])
                audio_buffer.extend(audio_chunk)
                #logging.info(f"Gelen ses paketi: {len(audio_chunk)} bytes")

            elif event == 'stop':
                logging.info("Konuşma durdu, transkripsiyon başlıyor...")

                if not audio_buffer:
                    logging.info("İşlenecek ses verisi bulunamadı")
                    continue

                pcm_data = audioop.ulaw2lin(audio_buffer, 2)
                # Bu PCM verisini hafızada geçici bir WAV dosyasına yazıyoruz.
                wav_buffer = io.BytesIO()
                with wave.open(wav_buffer, 'wb') as wf:
                    wf.setnchannels(1)  # Mono
                    wf.setsampwidth(2)  # 16-bit PCM
                    wf.setframerate(8000)  # 8kHz örnekleme oranı
                    wf.writeframes(pcm_data)

                wav_buffer.seek(0)
                wav_buffer.name = "stream.wav"

                transcript = openai_client.audio.transcriptions.create(
                    model="whisper-1",
                    file=wav_buffer,
                    language="tr"
                )

                user_text = transcript.text
                logging.info(f"-> Whisper Transkripti: '{user_text}'")

                agent_response = ""
                if user_text:
                    response_data = agent.run(user_text)
                    agent_response = response_data.get("output")
                    print(f"<- Ajanın Cevabı: '{agent_response}'")

                if agent_response and call_sid:
                    new_response = VoiceResponse()
                    new_response.say(agent_response, language="tr-TR")

                    # 3. ÖNEMLİ: Cevabı okuduktan sonra tekrar dinlemeye başlaması için
                    #    Stream'i yeniden başlatmasını söyle. Bu, konuşma döngüsünü oluşturur.
                    new_response.start().stream(url=f"wss://vet-voicebot.onrender.com/stream")

                    # 4. Twilio API'sini kullanarak canlı aramayı bu yeni TwiML ile güncelle
                    twilio_client.calls(call_sid).update(twiml=str(new_response))
                    print("Arama, ajanın cevabıyla güncellendi.")

                audio_buffer = bytearray()

        except Exception as e:
            print(f"WebSocket hatası: {e}")
            break

    print("WebSocket bağlantısı kapandı.")


@app.post("/handle-speech")
async def handle_speech(request: Request):
    """Twilio'nun <Gather> ile yakaladığı metni işler."""

    # Twilio'dan gelen form verisini al
    form_data = await request.form()
    user_text = form_data.get('SpeechResult', '')

    print(f"-> Twilio Transkripti: '{user_text}'")

    response = VoiceResponse()

    if user_text:
        # Metni LangChain ajanına gönder
        agent_response_data = agent.run(user_text)
        agent_text_response = agent_response_data.get('output', 'Üzgünüm, bir sorun oluştu.')

        print(f"<- Ajanın Cevabı: '{agent_text_response}'")

        # Ajanın cevabını kullanıcıya sesli olarak oku
        response.say(agent_text_response, language="tr-TR")
    else:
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