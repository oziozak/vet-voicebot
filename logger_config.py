import logging
import sys

def setup_logging():
    """Proje genelinde kullanılacak olan logging yapılandırmasını kurar."""
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s - %(levelname)s - [%(name)s] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.FileHandler("app.log", mode='a', encoding='utf-8'),  # Mesajları app.log dosyasına ekle
            logging.StreamHandler(sys.stdout)  # Mesajları terminalde de göster
        ]
    )
    print("✅ Logging sistemi başarıyla kuruldu.")

