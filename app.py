import os
import sys
import openai
from dotenv import load_dotenv

import audio
import nlp
import database


def main():
    """Ana uygulama döngüsünü başlatır."""
    load_dotenv()

    # API istemcilerini ve veritabanı modülünü hazırla
    try:
        openai_client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        db_module = database

        # Google Cloud kimlik bilgilerinin ayarlandığından emin ol
        google_credentials = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if not google_credentials:
            print("UYARI: 'GOOGLE_APPLICATION_CREDENTIALS' .env dosyasında bulunamadı. Program sonlandırılıyor.")
            return
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = google_credentials

    except Exception as e:
        print(f"HATA: Gerekli servisler başlatılamadı: {e}")
        return

    # Konuşma yöneticisi nesnesini oluştur ve bağımlılıkları enjekte et
    conversation = nlp.Conversation(db_module, openai_client)

    # Karşılama mesajı
    welcome_message = "Merhaba, ben veteriner kliniği asistanınız. Size nasıl yardımcı olabilirim?"
    print(f"🤖 Asistan: {welcome_message}")
    audio.speak(welcome_message)

    # Ana döngü
    while True:
        temp_filename = "temp_audio.wav"
        try:
            audio.record_audio(temp_filename)
            transcript = audio.transcribe_audio(temp_filename)

            if not transcript or len(transcript.strip()) < 2:
                continue

            print(f"👤 Kullanıcı: {transcript}")

            # Tüm zeka ve mantık tek bir fonksiyonda toplanıyor
            response, status = conversation.handle(transcript)

            if response:
                audio.speak(response)

            if status == 'exit':
                print("\nKullanıcı tarafından sonlandırıldı. Hoşça kalın!")
                break

        except KeyboardInterrupt:
            print("\nProgram sonlandırıldı.")
            break
        except Exception as e:
            print(f"\nBeklenmedik bir hata oluştu: {e}")
            audio.speak("Üzgünüm, beklenmedik bir teknik sorunla karşılaştım.")
        finally:
            if os.path.exists(temp_filename):
                os.remove(temp_filename)


if __name__ == "__main__":
    main()
