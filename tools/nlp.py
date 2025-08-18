import logging

logger = logging.getLogger(__name__)

zemberek_morphology = None

def _create_morphology():
    """
    Zemberek'i mümkün olan en hafif yoldan başlatır.
    utils.initialize_zemberek() varsa onu kullanır; yoksa doğrudan TurkishMorphology yaratmayı dener.
    Başarısız olursa None döner (uygulama gracefully degrade eder).
    """
    # 1) Varsa utils.initialize_zemberek() kullan
    try:
        from utils import initialize_zemberek  # type: ignore
        try:
            morph = initialize_zemberek()
            if morph:
                return morph
        except Exception as e:
            logger.warning("utils.initialize_zemberek() başarısız: %s", e)
    except Exception:
        pass

    # 2) Doğrudan Zemberek import & create
    try:
        from zemberek.morphology.turkish_morphology import TurkishMorphology  # type: ignore
        return TurkishMorphology.create_with_defaults()
    except Exception as e:
        logger.warning("Zemberek başlatılamadı: %s", e)
        return None

def get_zemberek():
    """
    Lazy + cache: İlk çağrıda başlatır, sonra aynı instance'ı döndürür.
    Testler bu modülde `zemberek_morphology`'yi patch'leyebilir.
    """
    global zemberek_morphology
    if zemberek_morphology is not None:
        return zemberek_morphology
    zemberek_morphology = _create_morphology()
    return zemberek_morphology

def reset_zemberek():
    """
    Testler için cache temizleme yardımcı fonksiyonu.
    """
    global zemberek_morphology
    zemberek_morphology = None