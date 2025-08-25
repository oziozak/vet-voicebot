import os
import argparse
import logging
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_community.document_loaders import PyPDFLoader, DirectoryLoader, Docx2txtLoader, TextLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_chroma import Chroma
from settings import settings

# ChromaDB'nin diskte saklanacağı yer
CHROMA_PATH = os.getenv("CHROMA_PATH", "chroma_db")
COLLECTION_PREFIX = "kb_" # Koleksiyon isimleri "kb_default", "kb_baskent" gibi olacak
# LangChain'in OpenAI embedding modeli
EMBEDDINGS = OpenAIEmbeddings(api_key=settings.OPENAI_API_KEY,
                              model="text-embedding-3-small",
                              )
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

def ingest_documents_for_clinic(clinic_id: str, source_directory: str):
    """
    Belirtilen bir klinik için kaynak dizindeki belgeleri işler ve vektör veritabanına ekler.
    """
    logging.info(f"'{clinic_id}' kliniği için '{source_directory}' dizinindeki belgeler işleniyor...")

    # Farklı dosya türleri için yükleyicileri ayarla
    pdf_loader = DirectoryLoader(source_directory, glob="**/*.pdf", loader_cls=PyPDFLoader, show_progress=True)
    docx_loader = DirectoryLoader(source_directory, glob="**/*.docx", loader_cls=Docx2txtLoader, show_progress=True)
    txt_loader = DirectoryLoader(source_directory, glob="**/*.txt", loader_cls=TextLoader, show_progress=True)
    md_loader = DirectoryLoader(source_directory, glob="**/*.md", loader_cls=TextLoader, show_progress=True)

    # Belgeleri yükle
    documents = pdf_loader.load() + docx_loader.load() + txt_loader.load() + md_loader.load()
    if not documents:
        logging.warning("İşlenecek belge bulunamadı.")
        return

    logging.info(f"{len(documents)} adet belge sayfası/bölümü yüklendi.")

    # Belgeleri daha küçük parçalara (chunk) böl
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=800,
                                                   chunk_overlap=120,
                                                   separators=["\n\n", "\n", " ", ""])
    chunks = text_splitter.split_documents(documents)
    logging.info(f"Belgeler {len(chunks)} adet parçaya (chunk) bölündü.")

    # Veritabanını oluştur veya mevcut olanı yükle
    collection_name = f"{COLLECTION_PREFIX}{clinic_id}"
    db = Chroma.from_documents(
        chunks,
        EMBEDDINGS,
        collection_name=collection_name,
        persist_directory=CHROMA_PATH
    )

    logging.info(f"✅ '{clinic_id}' kliniği için '{collection_name}' koleksiyonu başarıyla oluşturuldu/güncellendi.")

if __name__ == '__main__':
    # Bu script'i komut satırından çalıştırmak için
    parser = argparse.ArgumentParser(description="Belgeleri işleyip vektör veritabanına ekler.")
    parser.add_argument("clinic_id", type=str, help="Belgelerin ait olduğu kliniğin ID'si.")
    parser.add_argument("source_dir", type=str, help="İşlenecek belgelerin bulunduğu klasör.")
    args = parser.parse_args()
    ingest_documents_for_clinic(args.clinic_id, args.source_dir)
