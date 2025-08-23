from langchain.tools import tool
from typing import Optional
import logging

logger = logging.getLogger(__name__)

@tool
def exit_conversation(reason: Optional[str] = None) -> str:
    """Kullanıcı 'teşekkürler', 'görüşürüz', 'kapat' gibi ifadelerle konuşmayı bitirmek istediğinde kullanılır."""

    logger.info("Tool 'exit_conversation' çağrıldı.")
    response_text = "Konuşma sonlandırma isteği alındı." #main.py için
    return response_text.encode('utf-8', 'replace').decode('utf-8')

@tool
def trigger_emergency_transfer(reason: str) -> str:
    """Kullanıcının konuşması bir veteriner acil durumu (kaza, kanama, zehirlenme vb.) içerdiğinde kullanılır. Bu araç, telefon görüşmesini derhal bir hekime aktarır."""
    logger.info(f"Tool 'trigger_emergency_transfer' çağrıldı. Sebep: {reason}")
    # Bu metin, agent'ın kendi kendine konuştuğu bir metindir, kullanıcıya gitmez.
    return "Acil durum transferi tetiklendi."