import os
import sys
import openai
from dotenv import load_dotenv
import logging
import logger_config
import audio
from agent import LangChainAgent


load_dotenv()
logger_config.setup_logging()

def main():
    """Ana uygulama döngüsünü başlatır."""
    logging.info("🤖 Asistan başlatılıyor...")

    agent = LangChainAgent()
    logging.info("✅ LangChain Ajanı başarıyla oluşturuldu.")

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
            response_data = agent.run(transcript)
            response_text = response_data.get("output")
            status = response_data.get("status")

            if response_text:
                audio.speak(response_text)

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
