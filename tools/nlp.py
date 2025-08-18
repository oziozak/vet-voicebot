from utils import initialize_zemberek
import logging

logger = logging.getLogger(__name__)

zemberek_morphology = None
_zemberek = None
def get_zemberek():
    """Zemberek’i ilk kullanımda başlatır (lazy-load)."""
    global _zemberek, zemberek_morphology
    if zemberek_morphology is not None:
        return zemberek_morphology
    if _zemberek is None:
        try:
            logger.info("Zemberek NLP motoru başlatılıyor...")
            _zemberek = initialize_zemberek()
            zemberek_morphology = _zemberek
            logger.info("Zemberek NLP motoru hazır.")
        except Exception as e:
            logger.error(f"Zemberek başlatılamadı: {e}", exc_info=True)
            _zemberek = None
    return _zemberek