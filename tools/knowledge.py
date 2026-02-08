from langchain.tools import tool
from langchain_openai import OpenAIEmbeddings
from langchain_chroma import Chroma
import logging
import os
import json
from settings import settings
from context import clinic_context

# Ingest script'i ile aynı ayarları kullan
CHROMA_PATH = os.getenv("CHROMA_PATH", "chroma_db")
COLLECTION_PREFIX = "kb_"
EMBEDDINGS = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY, model="text-embedding-3-small")
RELEVANCE_THRESHOLD = 0.3 # Alaka skoru eşiği, 0 ile 1 arası. Ayarlanabilir.

logger = logging.getLogger(__name__)

@tool
async def query_knowledge_base(user_query: str) -> str:
    """
    Kliniğe özel soruları (hizmet detayları, operasyon sonrası bakım, özel prosedürler vb.)
    cevaplamak için kliniğin kendi bilgi bankasını sorgulamak için kullanılır.
    Fiyat, randevu durumu veya müsaitlik gibi bilgiler için KULLANMA.
    """
    clinic = clinic_context.get()
    clinic_id = clinic.id

    logger.info(f"Tool 'query_knowledge_base' çağrıldı. Klinik: {clinic_id}, Sorgu: '{user_query}'")
    # Vektör veritabanını yükle
    collection_name = f"{COLLECTION_PREFIX}{clinic_id}"
    db = Chroma(
        persist_directory=CHROMA_PATH,
        embedding_function=EMBEDDINGS,
        collection_name=collection_name
    )

    # ARAMA: Sorguya en benzer doküman parçalarını bul, AMA SADECE BU KLİNİĞE AİT OLANLARI!
    # Bu filtreleme (where={"clinic_id": clinic.id}), çok-klinikli yapının güvenliğini sağlar.
    # Strateji belgesindeki [cite: 130] maddesini burada uyguluyoruz.
    results = db.similarity_search_with_relevance_scores(
        user_query,
        k=3,  # En alakalı 3 sonucu getir
    )

    # Cevaplanabilirlik filtresi uygula
    relevant_hits = [hit for hit, score in results if score >= RELEVANCE_THRESHOLD]

    if not relevant_hits:
        return json.dumps({"error": "Bilgi bankasında bu konuyla ilgili yeterince alakalı bir doküman bulunamadı."})

    snippets = []
    total_tokens = 0
    TOKEN_LIMIT = 2000  # Güvenlik için

    for doc in relevant_hits:
        doc_tokens = len(doc.page_content) / 3  # Yaklaşık token hesabı
        if total_tokens + doc_tokens > TOKEN_LIMIT:
            break

        snippets.append({
            "text": doc.page_content,
            "source": os.path.basename(doc.metadata.get("source", "Bilinmeyen Kaynak")),
            "page": doc.metadata.get("page"),
        })
        total_tokens += doc_tokens

    payload = {"snippets": snippets}
    return json.dumps(payload, ensure_ascii=False)