import uuid
import sys
import openai
import os
import pandas as pd
from dotenv import load_dotenv
from google.cloud import texttospeech
import calendar_integration
import nlp
import audio

# Load api's
load_dotenv()

openai_api_key = os.getenv("openai_api_key")
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

google_client = texttospeech.TextToSpeechClient()

def start_conversation():

    google_credentials = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if google_credentials:
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = google_credentials
    else:
        print("UYARI: 'GOOGLE_APPLICATION_CREDENTIALS' .env dosyasında bulunamadı.")

    # Gelişmiş Hafıza
    conversation_status = None # 'waiting_for_email', 'waiting_for_confirmation' gibi durumları tutar
    context_data = {}          # Hafızada tutulacak verileri (öneri, orijinal metin) saklar
    #waiting_for_confirmation = False
    #current_suggestion = None

    # --- Karşılama ---
    welcome_message = "Merhaba, ben veteriner kliniği asistanınız. Size nasıl yardımcı olabilirim?"
    print(f"🤖 Asistan: {welcome_message}")
    #audio.speak(welcome_message)

    # ==================== DİNAMİK HİZMET TEST KODU ====================
    print("\n--- DİNAMİK HİZMET TESTİ BAŞLATILIYOR ---")

    # Veritabanında kesinlikle var olan bir hizmet ve hayvan içeren bir cümle
    test_transcript = "Köpeğimin muayene ücreti ne kadar?"
    print(f"👤 Kullanıcı (Metin Girişi): {test_transcript}")

    # Niyeti anla
    intent = nlp.get_intent(test_transcript)
    print(f"🔍 Algılanan Niyet: {intent}")

    # Fiyat sorgusu ise ilgili fonksiyonu çalıştır
    if intent == 'price_query':
        response = nlp.process_price(test_transcript)
        print("\n--- TEST SONUCU ---")
        print(f"✅ Asistanın Son Üretilen Yanıtı: {response}")
    else:
        print("HATA: 'price_query' niyeti algılanmadı.")

    print("\n--- TEST BİTTİ ---")
    # =================================================================
"""
    # Ana Konuşma döngüsü
    while True:
        temp_filename = f"temp_audio_{uuid.uuid4()}.wav"

        try:
            audio.record_audio(temp_filename)
            transcript = audio.transcribe_audio(temp_filename)

            if not transcript:
                print("Anlaşılmadı lütfen tekrar konuşun")
                continue
            print(f"👤 Kullanıcı: {transcript}")

            #if waiting_for_confirmation:
            #    intent = 'confirmation'
            #else:
            #    intent = nlp.get_intent(transcript)
            #print(f"Algılanan niyet {intent}")

            response = "" #her döngüde yanıt sıfırlanacak
            new_status = conversation_status
            new_context = context_data

            # Durum Kontrolü
            if conversation_status == "waiting_for_email":
                original_transcript = context_data.get("original_transcript", " ")
                combined_transcript = f"{original_transcript}. E-posta adresim: {transcript}"
                print(f"🔄 Bilgiler birleştirildi: {combined_transcript}")

                response, new_status, new_context = nlp.process_appointment(combined_transcript)

            elif conversation_status == "missing_service":
                original_transcript = context_data.get("original_transcript", " ")
                # Kullanıcının yeni söylediği hizmeti, eski cümleye ekliyoruz
                combined_transcript = f"{original_transcript}. Randevu amacım {transcript}."
                print(f"🔄 Bilgiler birleştirildi: {combined_transcript}")
                response, new_status, new_context = nlp.process_appointment(combined_transcript)

            elif conversation_status == "waiting_for_confirmation":
                response, new_status, new_context = nlp.process_confirmation(transcript,context_data.get('suggestion'))

            else:
                intent = nlp.get_intent(transcript)
                print(f"🔍 Algılanan Niyet: {intent}")
                # 1) Çıkış
                if intent == 'exit':
                    is_exit, response = nlp.process_exit(transcript)
                    if is_exit:
                        audio.speak(response)
                        break

                # 2) Fiyat sorgulama
                elif intent == 'price_query':
                    response = nlp.process_price(transcript)
                    if not response:
                        response = nlp.fallback("Üzgünüm, istediğiniz hizmet için bir fiyat bilgisi bulamadım. Başka nasıl yardımcı olabilirim?")

                # 4) randevu işlemleri
                elif intent == 'appointment_request':
                    response, new_status, new_context = nlp.process_appointment(transcript)
                    if new_status == 'waiting_for_email':
                        new_context = {'original_transcript': transcript}

                # 5) genel yanıt sistemi (general_chat)
                else:
                    response = nlp.fallback(transcript)

            conversation_status = new_status
            context_data = new_context or {}

            if response:
                audio.speak(response)
            else:
                audio.speak(nlp.fallback("Üzgünüm, tam olarak anlayamadım. Tekrar eder misiniz?"))

        finally:
            if os.path.exists(temp_filename):
                os.remove(temp_filename)

"""
if __name__ == "__main__":
    try:
        start_conversation()
    except KeyboardInterrupt:
        print("\nProgram sonlandırıldı.")
        sys.exit(0)
    except Exception as e:
        print(f"\nBeklenmedik bir hata oluştu: {e}")
        sys.exit(1)