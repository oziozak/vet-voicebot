import openai
import config
import os
import database
from calendar_integration import handle_appointment_request, confirm_suggested_event
from utils import format_datetime_for_speech
from zemberek import (
    TurkishMorphology,
    TurkishSentenceNormalizer,
    TurkishSentenceExtractor,
    TurkishTokenizer)

# Zemberek'i başlatıyoruz. Bu işlem biraz zaman alabilir,
# bu yüzden programın başında bir kere yapılması yeterlidir.
print("⏳ Zemberek NLP motoru başlatılıyor...")
morphology = TurkishMorphology.create_with_defaults()
print("✅ Zemberek NLP motoru hazır.")

try:
    client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
except Exception as e:
    print(f"HATA: OpenAI istemcisi başlatılamadı. API anahtarınızı kontrol edin. Hata: {e}")
    client = None


# Maps each animal type to excel column
animal_columns = {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
}


def get_intent(transcript: str) -> str:
    if not client:
        return "general_chat"

    system_prompt  = (
        "Kullanıcının niyetini şu kategorilerden birine sınıflandır: "
        "'price_query', 'appointment_request', 'confirmation', 'exit', 'general_chat'. "
        "Sadece kategori adını döndür.\n"
        "- 'price_query': Kullanıcı bir hizmetin maliyetini, fiyatını veya ücretini soruyor (örn: 'ücreti ne kadar', 'fiyatı nedir').\n"
        "- 'appointment_request': Kullanıcı randevu almak, planlamak veya kontrol etmek istiyor (örn: 'randevu almak istiyorum', 'yarın müsait misiniz').\n"
        "- 'confirmation': Kullanıcı bir soruya 'evet' veya 'hayır' gibi bir cevap veriyor (örn: 'evet', 'uygun', 'hayır').\n"
        "- 'exit': Kullanıcı konuşmayı bitirmek istiyor (örn: 'görüşürüz', 'bay bay').\n"
        "- 'general_chat': Diğer tüm konuşma türleri."
    )

    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": transcript},
            ],
            max_tokens=15,
            temperature=0  # En tutarlı sonucu almak için
        )
        intent = response.choices[0].message.content.strip().lower().replace("'", "")

        valid_intents = ['price_query', 'appointment_request', 'confirmation', 'exit', 'general_chat']
        if intent in valid_intents:
            return intent
        else:
            print(f"UYARI: Beklenmedik niyet '{intent}'. 'general_chat' olarak kabul ediliyor.")
            return "general_chat"  # GPT beklenmedik bir şey döndürürse
    except Exception as e:
        print(f"Niyet anlama hatası: {e}")
        return "general_chat"

def get_dynamic_response(transcript):
    if not client:
        return "Üzgünüm, asistan servisi şu anda çalışmıyor."


    system_prompt = (
        "Sen bir veteriner kliniği asistanısın."
        "Yanıtların kısa, öz, kibar ve ilgili olsun. Gereksiz detaylardan kaçın." 
        "CSV'den gelen fiyat bilgisi doğru ve günceldir ve ASLA kendi fiyatını oluşturma ya da fiyatı tahmin etme."
        "Fiyatın doğru ve güncel olduğunu sadece sana sorulursa söyle."
        "Kullanıcıya bu fiyatı aynen söyle."
        "Tahmin etme, fiyat aralıkları verme, kendi fiyatını üretme. "
        "Fiyatları sansürleme. '*' veya '****' gibi karakterler kullanma. "
        "Net ve konuşma diline uygun cevap ver. Tıbbi teşhis koyma."
    )
    try:

        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": transcript},
            ],
            max_tokens=100
        )

        reply = response.choices[0].message.content.strip()
        print("🧠 GPT Yanıtı:", reply)
        return reply
    except Exception as e:
        print(f"GPT yanıtı alınırken hata: {e}")
        return "Üzgünüm, şu anda size yardımcı olamıyorum."


def process_exit(transcript: str):
    if any(exit_word in transcript.lower() for exit_word in ["görüşürüz", "bay bay", "hoşçakal"]):
        goodbye_message = get_dynamic_response(transcript)
        print(goodbye_message)
        return True, goodbye_message
    return False, None

def process_price(transcript: str):
    text = transcript.lower() # direk price infonun içine transcript.lower yazsam ?

    valid_animal_roots = {"kedi", "köpek", "kuş", "sürüngen", "kemirgen", "egzotik"}

    # 1. Metindeki kelimelerin köklerini bul
    analysis = morphology.analyze_sentence(text)
    lemmas = [
        wa.analysis_results[0].item.lemma
        for wa in analysis
        if wa.analysis_results
              ] #kelimenin kökünü bulur
    print(f"DEBUG: Zemberek'ten gelen kelime kökleri (lemmas): {lemmas}")
    # 2. Hayvan ve Hizmet Köklerini Ara
    detected_animal = None
    for lemma in lemmas:
        if lemma in valid_animal_roots:
            detected_animal = lemma
            break

    if not detected_animal:
        return get_dynamic_response(f"Kullanıcı '{transcript}' dedi ama hangi hayvan için fiyat istediğini belirtmedi. Lütfen hangi hayvan için fiyat sorduğunu belirtmesini iste.")

    # 2. Hizmet Adını Bul
    print("ℹ️ Veritabanındaki tüm hizmetler dinamik olarak çekiliyor...")
    all_services_from_db = database.get_all_service_names()
    print(f"DEBUG: Veritabanından gelen hizmetler: {all_services_from_db}")  # Veritabanından ne geldiğini görelim

    detected_service = None
    for service_name in all_services_from_db:
        if service_name.lower() in text:
            detected_service = service_name
            break

    if not detected_service:
        for lemma in lemmas:
            # Yine her iki tarafı da küçük harfe çevirerek karşılaştır
            for service_name in all_services_from_db:
                if lemma == service_name.lower():
                    detected_service = service_name
                    break
            if detected_service:
                break

    if not detected_service:
        return get_dynamic_response(
            f"Kullanıcı '{transcript}' dedi ama bir hizmet adı bulamadım. Nazikçe hizmeti tekrar sormasını veya yardımcı olamayacağını belirt.")

    # 3. Veritabanı için doğru sütun adını bul
    animal_column = animal_columns.get(detected_animal)  # animal_columns sözlüğü hala lazım
    if not animal_column:
        return get_dynamic_response("Hayvan türü için veritabanı sütunu bulunamadı.")

    # 4. Veritabanından Fiyatı Sorgula
    print(f"🔍 Veritabanında sorgulanıyor: Hizmet='{detected_service}', Hayvan Sütunu='{animal_column}'")
    price = database.get_service_price(detected_service, animal_column)
    print(f"💰 Fiyat Bilgisi: {price}")

    # 5. Yanıtı Oluştur
    if price:
        prompt = f"'{detected_service}' hizmetinin {detected_animal} için ücreti {price}. Bu bilgiyi kullanıcıya kibarca söyle."
        return get_dynamic_response(prompt)
    else:
        prompt = f"'{detected_service}' hizmeti {detected_animal} için mevcut değil veya bir fiyat belirtilmemiş. Bu durumu kullanıcıya nazikçe açıkla."
        return get_dynamic_response(prompt)

def process_appointment(transcript: str):
    appointment_response = handle_appointment_request(transcript)
    status = appointment_response.get("status")

    if status == "missing_service":
        #TODO: daha sonra gpt kullanarak farklı versiyon cevaplar alabiliriz
        response = "Elbette yardımcı olurum. Randevunuz ne içindi acaba? Örneğin: genel muayene, aşı, kontrol veya başka bir işlem mi?"
        return response, 'waiting_for_service', {'original_transcript': transcript}

    if status == "missing_email":
        response = get_dynamic_response("Kullanıcı randevu istedi ama e-posta adresini belirtmedi. Kibarca e-posta adresini sor.")
        print("<UNK> Asistan Cevab<UNK>:", response)
        return response, 'waiting_for_email', None

    if status == "completed":
        event_link = appointment_response.get("event_link")
        print(f"📅 Event link:  {event_link}")
        response = get_dynamic_response("Randevu başarıyla oluşturuldu. Kibarca onayla ve başka bir isteği olup olmadığını sor.")
        return response, None, None #görev bitti hafıza sıfırlanabilir

    if status == "suggestion":
        current_suggestion = appointment_response.get("suggestion")
        start_time = current_suggestion["suggested_slot"]["start"]
        human_readable_time = format_datetime_for_speech(start_time)
        prompt = f"Kullanıcının istediği saat dolu. Alternatif olarak '{human_readable_time}' zamanını öner. Bu saatin uygun olup olmadığını sor."
        response = get_dynamic_response(prompt)
        return response, 'waiting_for_confirmation', {'suggestion': current_suggestion}

    if status == "unavailable":
        # google_tts(get_dynamic_response("Randevu alınamadı, hiçbir uygun saat yok. Üzgünüm de."))
        response = get_dynamic_response("Randevu alınamadı, hiçbir uygun saat yok. Üzgün olduğunu belirt.")
        return response, None, None


    if appointment_response["status"] == "no intent":  # randevu oluşturulmak istenmiyorsa oluşturma
        pass

    return None, None, None

def process_confirmation(transcript: str, suggestion):
    if "evet" in transcript.lower():
        result = confirm_suggested_event(suggestion)
        print(result.get("event_link"))
        response = get_dynamic_response("Kullanıcı randevuyu kabul etti. Kibarca onayla.")
        return response, None, None

    elif "hayır" in transcript.lower():
        response = get_dynamic_response("Kullanıcı önerilen randevuyu reddetti. Kibarca vazgeç.")
        return response, None, None

    else:
        # google_tts(get_dynamic_response("Kullanıcı evet ya da hayır demedi. Lütfen tekrar yanıt verin şeklinde rica et."))
        response = get_dynamic_response("Kullanıcı evet ya da hayır demedi. Lütfen tekrar yanıt verin şeklinde rica et.")
        return response, 'waiting_for_confirmation', {'suggestion': suggestion}

def fallback(transcript: str):
    return get_dynamic_response(transcript)



