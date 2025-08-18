from langchain.tools import tool
from .nlp import get_zemberek
try:
    from rapidfuzz import process  # alias'ı 'process' olarak koruyoruz
    from rapidfuzz.fuzz import WRatio
except Exception:  # rapidfuzz yoksa
    from fuzzywuzzy import process  # tests: pricing.process.extractOne patch'i aynı kalır
    from fuzzywuzzy.fuzz import WRatio

import logging
import database
from settings import settings


logger = logging.getLogger(__name__)
MATCH_THRESHOLD = 70

@tool
async def query_price(user_query: str) -> str:
    """Bir veterinerlik hizmetinin (muayene, aşı, kısırlaştırma gibi) fiyatını öğrenmek için kullanılır. Kullanıcının orijinal ve tam sorusunu girdi olarak alır. Örnek: 'Kedi muayenesi ne kadar?'"""

    # nlp_eski.py'deki _process_price fonksiyonunun mantığını buraya taşıyoruz
    async with database.SessionLocal() as db:
        text = user_query.lower()
        morph = get_zemberek()

        if morph is not None:
            analysis = morph.analyze_sentence(text)
            lemmas = [
                wa.analysis_results[0].get_stem()
                for wa in analysis
                if getattr(wa, "analysis_results", None)
            ]
        else:
            logger.warning("Zemberek başlatılamadı; morfolojik çözümleme atlandı.")
            lemmas = []


        detected_animal = None
        for lemma in lemmas:
            for animal, column in settings.ANIMAL_COLUMN_MAP.items():
                if lemma == animal:
                    detected_animal = animal
                    break
            if detected_animal:
                break

        if not detected_animal:
            return "Fiyat bilgisi için hangi hayvan türü (kedi, köpek vb.) olduğunu anlayamadım."

        all_services_from_db = await database.get_all_service_names(db)

        # Kullanıcının sorgusundan hayvan adını ve alakasız kelimeleri temizleyelim
        clean_query = text.replace(detected_animal, "").strip()

        # fuzzywuzzy ile en olası hizmeti bulalım (benzerlik skoru > 75)
        # process.extractOne, en iyi eşleşmeyi ve skorunu döndürür.
        best_match = process.extractOne(clean_query, all_services_from_db, scorer=WRatio)

        if not best_match:
            return "Fiyatını sorduğunuz hizmeti (muayene, aşı vb.) anlayamadım veya sistemde kayıtlı değil."

        detected_service = best_match[0]  # Eşleşen hizmetin adı
        match_score = best_match[1]  # Benzerlik skoru (0-100)
        logger.info(f"Fuzzy matching sonucu: '{detected_service}' bulundu (Skor: {match_score})")



        animal_column = settings.ANIMAL_COLUMN_MAP.get(detected_animal)
        price = await database.get_service_price(db, detected_service, animal_column)

        if price:
            # "1.200TL" -> "1200 TL"
            price_for_tts = price.replace('.', '').replace(',', '')
            if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
                price_for_tts = price_for_tts.upper().replace("TL", " Türk Lirası").strip()

            response_text = f"'{detected_service}' hizmetinin {detected_animal} için ücreti: {price_for_tts} Türk Lirasıdır."
            # Metni göndermeden önce bozuk karakterlerden arındır
            return response_text.encode('utf-8', 'replace').decode('utf-8') #error veriyor bazen onu düzeltiyor
        else:
            return f"'{detected_service}' hizmeti için {detected_animal} türünde bir fiyat bilgisi bulunamadı."


