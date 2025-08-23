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