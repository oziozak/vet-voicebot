import logging
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional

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
