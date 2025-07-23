import os
import sys
import openai
from dotenv import load_dotenv
import logging

print("--- HATA AYIKLAMA BAŞLADI ---")
found_dotenv = load_dotenv()
print(f".env dosyası bulundu ve yüklendi mi?: {found_dotenv}")

# Yüklendikten sonra değişkenlerin değerlerini KONTROL ET
openai_key = os.getenv("OPENAI_API_KEY")
google_creds = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

print(f"Okunan OPENAI_API_KEY Değeri: {openai_key}")
print(f"Okunan GOOGLE_APPLICATION_CREDENTIALS Değeri: {google_creds}")

# Eğer değişkenlerden biri bile None ise, programı burada durdur.
if not openai_key or not google_creds:
    print("\nHATA: .env dosyasındaki değişkenler okunamadı. Lütfen aşağıdaki kontrolleri yapın:")
    print("1. .env dosyasının 'app.py' ile aynı klasörde olduğundan emin olun.")
    print("2. .env dosyasının içinde 'OPENAI_API_KEY=...' ve 'GOOGLE_APPLICATION_CREDENTIALS=...' satırlarının doğru yazıldığından emin olun.")
    sys.exit() # Programı burada sonlandırıyoruz.

print("--- HATA AYIKLAMA BAŞARILI, PROGRAM BAŞLIYOR ---")
# --- HATA AYIKLAMA KODU SONU ---

import logger_config
import audio
import nlp
import database


def main():
    """Ana uygulama döngüsünü başlatır."""
    logger_config.setup_logging()

    # API istemcilerini ve veritabanı modülünü hazırla
    try:
        openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        db_module = database

        # Google Cloud kimlik bilgilerinin ayarlandığından emin ol
        google_credentials = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if not google_credentials:
            logging.warning("UYARI: 'GOOGLE_APPLICATION_CREDENTIALS' .env dosyasında bulunamadı. Program sonlandırılıyor.")
            return
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = google_credentials

    except Exception as e:
        print(f"HATA: Gerekli servisler başlatılamadı: {e}")
        return

    # Konuşma yöneticisi nesnesini oluştur ve bağımlılıkları enjekte et
    conversation = nlp.Conversation(db_module, openai_client)

    # Karşılama mesajı
    welcome_message = "Merhaba, ben veteriner kliniği asistanınız. Size nasıl yardımcı olabilirim?"
    logging.info(f"🤖 Asistan: {welcome_message}")
    audio.speak(welcome_message)

    # Ana döngü
    while True:
        temp_filename = "temp_audio.wav"
        try:
            audio.record_audio(temp_filename)
            transcript = audio.transcribe_audio(temp_filename)

            if not transcript or len(transcript.strip()) < 2:
                continue

            logging.info(f"👤 Kullanıcı: {transcript}")

            # Tüm zeka ve mantık tek bir fonksiyonda toplanıyor
            response, status = conversation.handle(transcript)

            if response:
                audio.speak(response)

            if status == 'exit':
                logging.info("\nKullanıcı tarafından sonlandırıldı. Hoşça kalın!")
                break

        except KeyboardInterrupt:
            logging.info("\nProgram sonlandırıldı.")
            break
        except Exception as e:
            logging.error(f"\nBeklenmedik bir hata oluştu: {e}")
            audio.speak("Üzgünüm, beklenmedik bir teknik sorunla karşılaştım.")
        finally:
            if os.path.exists(temp_filename):
                os.remove(temp_filename)


if __name__ == "__main__":
    main()
