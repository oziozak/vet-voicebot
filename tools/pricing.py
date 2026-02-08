from langchain.tools import tool
from .nlp import get_zemberek
from context import clinic_context


try:
    from rapidfuzz import process  # alias'ı 'process' olarak koruyoruz
    from rapidfuzz.fuzz import WRatio
except Exception:  # rapidfuzz yoksa
    from fuzzywuzzy import process  # tests: pricing.process.extractOne patch'i aynı kalır
    from fuzzywuzzy.fuzz import WRatio

import logging
import database
from settings import settings
from time import perf_counter
from observability import increment_metric, observe_duration, log_tool_start, log_tool_end
import re


logger = logging.getLogger(__name__)
MATCH_THRESHOLD = 70
BEAUTY_MATCH_THRESHOLD = 55

_TR_ASCII_MAP = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
    "Ç": "c", "Ğ": "g", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u",
})
_BEAUTY_STOP_WORDS = {
    "ne", "kadar", "fiyat", "fiyati", "ucret", "ucreti", "ucreti", "ucretsiz",
    "kac", "tl", "lira", "lirasi", "nedir", "acaba", "mi", "midir"
}
_MALE_HINTS = {"erkek", "bay", "adam"}
_FEMALE_HINTS = {"kadin", "bayan", "kiz"}


def _normalize_beauty_text(text: str) -> str:
    """
    Normalize free-text queries and service names for robust fuzzy matching.
    Handles Turkish characters and strips filler words like "ne kadar".
    """
    t = (text or "").strip().lower().translate(_TR_ASCII_MAP)
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return ""
    tokens = [tok for tok in t.split() if tok not in _BEAUTY_STOP_WORDS]
    return " ".join(tokens) if tokens else t


def _beauty_gender_hint(normalized_query: str) -> str | None:
    toks = set((normalized_query or "").split())
    if toks & _MALE_HINTS:
        return "male"
    if toks & _FEMALE_HINTS:
        return "female"
    return None

@tool
async def query_price(user_query: str) -> str:
    """Bir veterinerlik hizmetinin (muayene, aşı, kısırlaştırma gibi) fiyatını öğrenmek için kullanılır. Kullanıcının orijinal ve tam sorusunu girdi olarak alır. Örnek: 'Kedi muayenesi ne kadar?'"""

    # ölçüm başlangıcı
    increment_metric("tool_calls", {"tool": "query_price"})
    log_tool_start("query_price", user_query_preview=(user_query or "")[:64])
    _t0 = perf_counter()

    if not user_query or not user_query.strip():
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "invalid"})
        log_tool_end("query_price", status="invalid", duration_ms=dur, reason="blank_query")
        return "Ne hakkında fiyat bilgisi istediğinizi anlayamadım."

    clinic = clinic_context.get()
    if not clinic:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "error"})
        log_tool_end("query_price", status="error", duration_ms=dur, reason="no_clinic_context")
        return "Klinik bilgisi bulunamadı. Lütfen tekrar deneyin."

    # Default clinic için clinic_id'yi None olarak geç
    clinic_id = None if clinic.id == 'default' else int(clinic.id)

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
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "invalid"})
            log_tool_end("query_price", status="invalid", duration_ms=dur, reason="animal_not_detected")
            return "Fiyat bilgisi için hangi hayvan türü (kedi, köpek vb.) olduğunu anlayamadım."

        all_services_from_db = await database.get_all_service_names(db)

        # Kullanıcının sorgusundan hayvan adını ve alakasız kelimeleri temizleyelim
        clean_query = text.replace(detected_animal, "").strip()

        # fuzzywuzzy ile en olası hizmeti bulalım (benzerlik skoru > 75)
        # process.extractOne, en iyi eşleşmeyi ve skorunu döndürür.
        best_match = process.extractOne(clean_query, all_services_from_db, scorer=WRatio)

        if not best_match or best_match[1] <= MATCH_THRESHOLD:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "ambiguous"})
            log_tool_end("query_price", status="ambiguous", duration_ms=dur, reason="low_score")
            return "Sorduğunuz hizmeti tam anlayamadım. Lütfen daha net belirtir misiniz? (Örn: 'Köpek karma aşı ücreti')"

        detected_service = best_match[0]  # Eşleşen hizmetin adı
        match_score = best_match[1]  # Benzerlik skoru (0-100)
        logger.info(f"Fuzzy matching sonucu: '{detected_service}' bulundu (Skor: {match_score})")


        animal_column = settings.ANIMAL_COLUMN_MAP.get(detected_animal)
        price = await database.get_service_price_for_clinic(db, clinic_id=clinic_id, service_name=detected_service, animal_column=animal_column)
        if not price:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "not_found"})
            log_tool_end("query_price", status="not_found", duration_ms=dur, service=detected_service, animal=detected_animal)
            return f"'{detected_service}' hizmeti için {detected_animal} türünde bir fiyat bilgisi bulunamadı."

        if price:
            # "1.200TL" -> "1200 TL"
            price_for_tts = price.replace('.', '').replace(',', '')
            if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
                price_for_tts = price_for_tts.upper().replace("TL", " Türk Lirası").strip()

            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "success"})
            log_tool_end("query_price", status="success", duration_ms=dur, animal=detected_animal,
                         service=detected_service)

            response_text = f"'{detected_service}' hizmetinin {detected_animal} için ücreti: {price_for_tts} Türk Lirasıdır."
            # Metni göndermeden önce bozuk karakterlerden arındır
            return response_text.encode('utf-8', 'replace').decode('utf-8')  # error veriyor bazen onu düzeltiyor
        else:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price", "status": "not_found"})
            log_tool_end("query_price", status="not_found", duration_ms=dur, service=detected_service,
                         animal=detected_animal)
            return f"'{detected_service}' hizmeti için {detected_animal} türünde bir fiyat bilgisi bulunamadı."


@tool
async def query_price_beauty(user_query: str) -> str:
    """Bir güzellik salonu hizmetinin (sac kesimi, manikur, fon gibi) fiyatini ogrenmek icin kullanilir. Kullanicinin sorusunu girdi olarak alir. Ornek: 'Sac kesimi ne kadar?'"""

    increment_metric("tool_calls", {"tool": "query_price_beauty"})
    log_tool_start("query_price_beauty", user_query_preview=(user_query or "")[:64])
    _t0 = perf_counter()

    if not user_query or not user_query.strip():
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "invalid"})
        log_tool_end("query_price_beauty", status="invalid", duration_ms=dur, reason="blank_query")
        return "Ne hakkinda fiyat bilgisi istediginizi anlayamadim."

    clinic = clinic_context.get()
    if not clinic:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "error"})
        log_tool_end("query_price_beauty", status="error", duration_ms=dur, reason="no_clinic_context")
        return "Salon bilgisi bulunamadi. Lutfen tekrar deneyin."

    clinic_id = None if clinic.id == 'default' else int(clinic.id)

    async with database.SessionLocal() as db:
        all_services = await database.get_all_service_names(db)
        if not all_services:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "not_found"})
            log_tool_end("query_price_beauty", status="not_found", duration_ms=dur, reason="no_services")
            return "Bu salon icin tanimli hizmet bulunamadi."

        normalized_query = _normalize_beauty_text(user_query)
        normalized_by_service = {
            svc: _normalize_beauty_text(svc) for svc in all_services if isinstance(svc, str) and svc.strip()
        }

        # 1) Prefer direct containment matches ("sac kesimi" -> "Sac Kesimi (Erkek/Kadin)")
        direct_candidates = [
            svc for svc, norm in normalized_by_service.items()
            if norm and (normalized_query == norm or normalized_query in norm or norm in normalized_query)
        ]
        gender = _beauty_gender_hint(normalized_query)
        if gender == "male":
            direct_candidates = [svc for svc in direct_candidates if "erkek" in _normalize_beauty_text(svc)]
        elif gender == "female":
            direct_candidates = [svc for svc in direct_candidates if "kadin" in _normalize_beauty_text(svc)]

        # Generic "sac kesimi" query with multiple variants -> return both priced options
        if len(direct_candidates) > 1 and "sac kesim" in normalized_query:
            lines = []
            for svc in sorted(direct_candidates):
                price_val = await database.get_service_price_flat(db, clinic_id=clinic_id, service_name=svc)
                if not price_val:
                    continue
                price_for_tts = price_val.replace('.', '').replace(',', '')
                if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
                    price_for_tts = price_for_tts.upper().replace("TL", " Turk Lirasi").strip()
                lines.append(f"- {svc}: {price_for_tts}")
            if lines:
                dur = (perf_counter() - _t0) * 1000
                observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "success"})
                log_tool_end("query_price_beauty", status="success", duration_ms=dur, service="multi_haircut")
                return "Sac kesimi icin birden fazla secenek var:\n" + "\n".join(lines)

        # 2) Direct single candidate
        if len(direct_candidates) == 1:
            scored_services = [(100, direct_candidates[0])]
        else:
            # 3) Fuzzy fallback over normalized strings
            scored_services = sorted(
                (
                    (WRatio(normalized_query, norm), svc)
                    for svc, norm in normalized_by_service.items()
                    if norm
                ),
                key=lambda x: x[0],
                reverse=True
            )

        detected_service = None
        detected_score = 0
        price = None
        for score, service_name in scored_services:
            if score < BEAUTY_MATCH_THRESHOLD:
                break
            candidate_price = await database.get_service_price_flat(
                db, clinic_id=clinic_id, service_name=service_name
            )
            if candidate_price:
                detected_service = service_name
                detected_score = score
                price = candidate_price
                break

        if not detected_service or not price:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "ambiguous"})
            log_tool_end("query_price_beauty", status="ambiguous", duration_ms=dur, reason="low_score_or_no_price")
            return "Sordugunuz hizmeti tam anlayamadim. Lutfen daha net belirtir misiniz? (Orn: 'Sac kesimi ne kadar?')"
        logger.info("Beauty fuzzy match sonucu: '%s' (skor=%s)", detected_service, detected_score)

        price_for_tts = price.replace('.', '').replace(',', '')
        if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
            price_for_tts = price_for_tts.upper().replace("TL", " Turk Lirasi").strip()

        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "query_price_beauty", "status": "success"})
        log_tool_end("query_price_beauty", status="success", duration_ms=dur, service=detected_service)
        return f"'{detected_service}' hizmetinin ucreti: {price_for_tts} Turk Lirasidir."
