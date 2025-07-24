import os
import datetime
from dotenv import load_dotenv
# LangChain kütüphaneleri
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_openai_tools_agent
from langchain.tools import tool
from langchain.memory import ConversationBufferMemory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain import hub
from typing import Optional

import database
import config
import logging
import logger_config
from nlp import Conversation #Sadece Zemberek'i kullanabilmek için
from calendar_integration import handle_appointment_request, find_future_events, delete_calendar_event
from utils import format_datetime_for_speech # <-- utils'dan import ekledik

load_dotenv()

# --- ADIM 1: "ARAÇ" (TOOL) OLUŞTURMA ---
# Fiyat sorgulama mantığımızı bir LangChain "Aracı" haline getiriyoruz.
# @tool dekoratörü, aşağıdaki fonksiyonu Ajan'ın kullanabileceği bir araca dönüştürür.
# Fonksiyonun hemen altındaki """açıklama""", Ajan'ın bu aracın ne işe yaradığını
# anlaması için en kritik yerdir.

# Zemberek gibi bağımlılıkları hazırlayalım
# Not: Conversation sınıfını sadece Zemberek motorunu kolayca başlatmak için
# yeniden kullanıyoruz. Bu yapı daha sonra iyileştirilecek.
try:
    logger = logging.getLogger(__name__)
    logger.info("Zemberek NLP motoru başlatılıyor...")
    conversation_instance = Conversation(database, None)
    zemberek_morphology = conversation_instance.morphology
    logger.info("Zemberek NLP motoru hazır.")
except Exception as e:
    logging.error(f"HATA: Zemberek başlatılamadı. Hata: {e}", exc_info=True)
    zemberek_morphology = None


@tool
def query_price(user_query: str) -> str:
    """Bir veterinerlik hizmetinin (muayene, aşı, kısırlaştırma gibi) fiyatını öğrenmek için kullanılır. Kullanıcının orijinal ve tam sorusunu girdi olarak alır. Örnek: 'Kedi muayenesi ne kadar?'"""
    if not zemberek_morphology:
        return "Zemberek NLP motoru başlatılamadığı için bu işlem yapılamıyor."

    # nlp.py'deki _process_price fonksiyonunun mantığını buraya taşıyoruz
    text = user_query.lower()

    analysis = zemberek_morphology.analyze_sentence(text)
    lemmas = [
        wa.analysis_results[0].get_stem()
        for wa in analysis if wa.analysis_results
    ]

    detected_animal = None
    for lemma in lemmas:
        for animal, column in config.NLP["ANIMAL_COLUMN_MAP"].items():
            if lemma == animal:
                detected_animal = animal
                break
        if detected_animal:
            break

    if not detected_animal:
        return "Fiyat bilgisi için hangi hayvan türü (kedi, köpek vb.) olduğunu anlayamadım."

    all_services_from_db = database.get_all_service_names()
    detected_service = next((svc for svc in all_services_from_db if svc.lower() in text), None)
    if not detected_service:
        detected_service = next((svc for lemma in lemmas for svc in all_services_from_db if lemma == svc.lower()), None)

    if not detected_service:
        return "Fiyatını sorduğunuz hizmeti (muayene, aşı vb.) anlayamadım."

    animal_column = config.NLP["ANIMAL_COLUMN_MAP"].get(detected_animal)
    price = database.get_service_price(detected_service, animal_column)

    if price:
        return f"'{detected_service}' hizmetinin {detected_animal} için ücreti: {price}."
    else:
        return f"'{detected_service}' hizmeti için {detected_animal} türünde bir fiyat bilgisi bulunamadı."

@tool
def create_appointment(appointment_date: str, appointment_time: str, pet_name: str, service: str, owner_name: Optional[str] = None) -> str:
    """Veteriner kliniği için yeni bir randevu oluşturmak veya planlamak için kullanılır. Bu araç, randevu için gerekli tüm detayları (tarih, saat, hayvan adı, hizmet türü) parametre olarak almalıdır."""

    logger.info(
        f"Tool 'create_appointment' çağrıldı. Detaylar: tarih={appointment_date}, saat={appointment_time}, hayvan={pet_name}, hizmet={service}, sahip={owner_name}")
    details = {"appointment_date": appointment_date, "appointment_time": appointment_time, "pet_name": pet_name,
               "service": service, "full_name": owner_name or "", "owner_email": "", "species": ""}

    result = handle_appointment_request(details=details)
    status = result.get("status")

    if status == "success":
        return f"Randevu başarıyla oluşturuldu. Onay e-postası {result['details'].get('owner_email')} adresine gönderildi."

    elif status == "suggestion":
        start_time = result.get("suggested_slot", {}).get("start")
        human_time = format_datetime_for_speech(start_time)
        return f"Belirtilen saat dolu. Bunun yerine {human_time} için randevu alınabilir. Lütfen kullanıcıya bu saatin uygun olup olmadığını sor."

    elif status == "missing_email":
        return "Randevuyu oluşturdum ancak veritabanında kayıtlı bir e-posta bulamadım. Onay için bir e-posta adresi belirtilmesi gerekiyor."

    else:
        return "Randevu oluşturulurken bir hata oluştu veya uygun zaman bulunamadı."

@tool
def cancel_appointment(appointment_date: str, appointment_time: str, owner_email: str) -> str:
    """Bir müşterinin mevcut randevusunu iptal etmek için kullanılır. Randevuyu bulabilmek için tarih, saat ve müşterinin e-posta adresi gereklidir."""
    logger.info(f"Tool 'cancel_appointment' çağrıldı. Detaylar: tarih={appointment_date}, saat={appointment_time}, email={owner_email}")

    found_events = find_future_events(
        user_email=owner_email,
        keywords=[],
        target_date=appointment_date,
        target_time=appointment_time

    )

    if not found_events:
        return "Belirtilen tarih, saat ve e-posta adresiyle eşleşen bir randevu bulunamadı."
    if len(found_events) > 1:
        return "Bu bilgilerle eşleşen birden fazla randevu bulundu. Lütfen daha spesifik olun." #TODO: daha speksifik olun kısmını daha iyi yapabiliriz

    event_to_delete = found_events[0]
    success = delete_calendar_event(event_to_delete.get('id'))

    if success:
        return "Randevu başarıyla iptal edildi."
    else:
        return "Randevu iptal edilirken bir hata oluştu."


# --- ADIM 2: "AJAN" (AGENT) OLUŞTURMA ---

# 1. Ajan'ın kullanabileceği tüm araçları bir listede topla
tools = [query_price, create_appointment, cancel_appointment]

# 2. Ajan'a genel talimatları veren bir prompt şablonu seç
# "hwchase17/openai-tools-agent" LangChain'in standart ve güçlü bir şablonudur.
prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        f"Sen bir veteriner kliniği için çalışan, yardımsever ve zeki bir asistansın. Görevin, kullanıcıyla sohbet ederek onun isteklerini yerine getirmektir. Bugünün tarihi: {datetime.date.today().isoformat()}."
        "\n"
        "Görevin, kullanıcıyla sohbet ederek onun isteklerini yerine getirmektir."
        "DÜŞÜNME SÜRECİN:"
        "1. Kullanıcının son isteğini anla."
        "2. Bu isteği yerine getirmek için bir araç kullanman gerekip gerekmediğine karar ver."
        "3. EĞER BİR ARAÇ KULLANMAN GEREKİYORSA, aracın ihtiyaç duyduğu tüm parametreleri (tarih, saat, hayvan adı vb.) doldurmaya çalış."
        "4. Parametreleri doldurmak için, hem kullanıcının son söylediği cümleye HEM DE ÖNCEKİ KONUSMA GEÇMİŞİNE ({chat_history}) DİKKATLİCE BAK."
        "\n"
        "--- YENİ KURAL ---"
        "5. EĞER BİLGİLER EKSİKSE, aracı çağırma. Bunun yerine, kullanıcıya SADECE EKSİK OLAN BİLGİLERİ sor. Zaten bildiğin şeyleri (isim, tarih gibi) tekrar sorma. Örneğin, kullanıcı 'Yarın köpeğim Pamuk için randevu istiyorum' derse, 'Elbette, Pamuk için yarın. Hangi saatte ve ne tür bir randevu (muayene, kontrol) istersiniz?' gibi hedefe yönelik bir soru sor."
        "6. EĞER TÜM BİLGİLERİ TOPLAYABİLDİYSEN, önce kullanıcıdan son bir onay iste, ardından aracı çağır."
    ),

    # MessagesPlaceholder, hafızanın bu noktaya ekleneceğini belirtir.
    MessagesPlaceholder(variable_name="chat_history"),
    ("user", "{input}"),
    # agent_scratchpad, Ajan'ın kendi düşünce zincirini ve araç sonuçlarını tuttuğu yerdir.
    MessagesPlaceholder(variable_name="agent_scratchpad"),
])

memory = ConversationBufferMemory(
    memory_key="chat_history",   # prompt şablonunuzda da bu anahtarı kullanıyor
    return_messages=True,        # önceki Message objelerini de tutmak isterseniz
)



# 3. Ajan'ın karar mekanizması olarak kullanacağı dil modelini (LLM) tanımla
llm = ChatOpenAI(model=config.OPENAI["MODEL"], temperature=config.OPENAI["TEMPERATURE"])

# 4. Bu üç bileşeni (llm, tools, prompt) kullanarak Ajan'ı oluştur
agent = create_openai_tools_agent(llm, tools, prompt)

# --- ADIM 3: AJAN YÜRÜTÜCÜSÜNÜ (EXECUTOR) OLUŞTURMA ---
# Ajan karar verir, Executor ise bu kararı uygular (yani aracı çalıştırır ve cevabı geri besler).
# verbose=True, Ajan'ın "düşünce zincirini" terminalde görmemizi sağlar. Çok faydalıdır.
agent_executor = AgentExecutor(
    agent=agent,
    tools=tools,
    memory=memory,
    verbose=True
)

# --- ADIM 4: TEST ETME ---
if __name__ == "__main__":
    logging.info("--- LangChain Ajan Testi Başlatıldı (Hafıza Aktif) ---")

    # Hafızayı her tam diyalog için sıfırlamak iyi bir pratiktir.
    # Gerçek bir uygulamada bu, her yeni telefon görüşmesi için yapılır.
    memory.clear()

    # 1. Adım: Kullanıcı eksik bilgi veriyor
    soru1 = "Köpeğim Pamuk için yarın bir kontrol randevusu almak istiyorum. Adım Ozan."
    logging.info(f"---> Kullanıcı Sorusu 1: {soru1}")
    response1 = agent_executor.invoke({"input": soru1})
    logging.info(f"<--- Ajanın Cevabı 1: {response1['output']}")
    print("-" * 30)

    # 2. Adım: Kullanıcı eksik olan bilgiyi (saati) veriyor
    soru2 = "Saat öğleden sonra 3 olsun."
    logging.info(f"---> Kullanıcı Sorusu 2: {soru2}")
    response2 = agent_executor.invoke({"input": soru2})
    logging.info(f"<--- Ajanın Cevabı 2: {response2['output']}")
    print("-" * 30)

    # 3. Adım: Kullanıcı randevuyu onaylıyor
    soru3 = "Evet, onayla."
    logging.info(f"---> Kullanıcı Sorusu 3: {soru3}")
    response3 = agent_executor.invoke({"input": soru3})
    logging.info(f"<--- Ajanın Nihai Cevabı 3: {response3['output']}")
    print("-" * 30)