import openai
import config
import os
import pandas as pd
from calendar_integration import handle_appointment_request, confirm_suggested_event
from utils import format_datetime_for_speech

try:
    client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
except Exception as e:
    print(f"HATA: OpenAI istemcisi başlatılamadı. API anahtarınızı kontrol edin. Hata: {e}")
    client = None

# Defines different ways people might say for each animal
animal_aliases = {
        "kedi": ["kedi", "kedim", "kedimiz", "kedin", "kedimin"],
        "köpek": ["köpek", "köpeğim", "köpeğimiz", "köpeğin", "köpeğimin"],
        "kuş": ["kuş", "kuşum", "kuşumuz", "kuşumun"],
        "sürüngen": ["sürüngen"],
        "kemirgen": ["kemirgen"],
        "egzotik": ["egzotik", "egzotik hayvan", "egzotik hayvanım"]
}

# Maps each animal type to excel column
animal_columns = {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
}

service_aliases = {
        "muayene": ["muayene", "evde muayene"],
        "subkutan enjeksiyon": ["ağrısı var muayene ettirmek istiyorum", "enjeksiyon"],
        "yara temizliği(basit)": ["yara temizliği", "yara bakımı"],
        "pansuman uygulama": ["ağızdan ilaç", "pansuman", "yarasına pansuman"],
        "oral ilaç ugulaması": ["oral ilaç verilecek", "ilaç içirme"],
        "danışma(1/4 saat)": ["danışmak istiyorum"],
        "shirmer göz yaşı": ["gözyaşı testi"],
        "köpek çiftiği muayenesi (gidiş tutarı ayrıca ilave edilecektir)": ["köpek çiftliği kontrol"]
}

def find_service_text(text: str, df: pd.DataFrame) -> str:
    if df.empty:
        print("UYARI: Fiyat tablosu boş veya yüklenemedi.")
        return None

    text = text.lower()

    # Checks if the version of the animal exists
    animal_column = None
    for animal, forms in animal_aliases.items():
        if any(form in text for form in forms):
            animal_column = animal_columns[animal]
            break
    # If no animal is detected, returns a friendly message
    if not animal_column:
        return None

    # For matching to work consistently
    df_services = df["service"].str.lower().str.strip()

    # Searches the user's text for a service name
    matched_service = None
    for service in df["service"]:
        if service in text:
            matched_service = service
            break

    if not matched_service:
        for base, aliases in service_aliases.items():
            if any(alias in text for alias in aliases):
                matched_service = base
                break
    # If it couldn't find any matching service name it returns a friendly message
    if matched_service is None:
        return None

    matched_rows = df[df["service"].str.lower().str.strip() == matched_service.lower()]

    # Looks up the price for the animal

    prices = matched_rows[animal_column].dropna().unique()
    prices = [p for p in prices if isinstance(p, str) and "no such" not in p.lower()]
    prices = list(set(prices))  # remove duplicates

    # Of the Excel cell contains "No such service" returns a unavailable service message
    if not prices:
        reverse_animal_map = {
            "price_for_cats": "kediler",
            "price_for_dogs": "köpekler",
            "price_for_birds": "kuşlar",
            "price_for_reptilians": "sürüngenler",
            "price_for_rodents": "kemirgenler",
            "price_for_exotic_animals": "egzotik hayvanlar"
        }

        animal_name = reverse_animal_map.get(animal_column, "bu tür")
        return f"{matched_service.title()} hizmet türü maalesef {animal_name} için sunulmuyor"

    # Returns the price for the wanted service
    if len(prices) == 1:
        return f"{matched_service.title()} hizmetinin ücreti: {prices[0]}"
    else:
        return f"{matched_service.title()} hizmetinin ücretleri: {', '.join(prices)}"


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

def process_price(transcript: str, df_prices: pd.DataFrame):
    text = transcript.lower() # direk price infonun içine transcript.lower yazsam ?
    price_info = find_service_text(text, df_prices)
    print("💰 Fiyat Bilgisi:", price_info)
    if price_info:
        prompt = f"{price_info}\nBaşka bir konuda nasıl yardımcı olabilirim?"
        response = get_dynamic_response(prompt)
        print("🗣️ Asistan Cevabı:", response)
        return response
    else:
        prompt = (f"Kullanıcı '{transcript}' dedi ama bu hizmet için bir fiyat bulamadım. "
                  f"Nazikçe bu hizmetin fiyatının olmadığını veya yardımcı olamayacağını belirt ve başka bir hizmet sorup sormadığını sor.")
        response =  get_dynamic_response(prompt)
        print("🗣️ Asistan Cevabı:", response)
        return response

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



