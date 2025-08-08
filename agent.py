import re
import asyncio
import datetime
from dotenv import load_dotenv
from typing import Optional
from fuzzywuzzy import process
# LangChain kütüphaneleri
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_openai_tools_agent
from langchain.tools import tool
from langchain.memory import ConversationBufferMemory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder


import database
import logging
import logger_config
from appointment_service import handle_appointment_request, find_future_events, delete_calendar_event, \
    get_event_details, update_calendar_event, check_availability
from notifications import send_sms
from utils import format_datetime_for_speech, is_valid_email, initialize_zemberek  # <-- utils'dan import ekledik
from settings import settings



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
    zemberek_morphology = initialize_zemberek()
    logger.info("Zemberek NLP motoru hazır.")
except Exception as e:
    logging.error(f"HATA: Zemberek başlatılamadı. Hata: {e}", exc_info=True)
    zemberek_morphology = None


@tool
async def query_price(user_query: str) -> str:
    """Bir veterinerlik hizmetinin (muayene, aşı, kısırlaştırma gibi) fiyatını öğrenmek için kullanılır. Kullanıcının orijinal ve tam sorusunu girdi olarak alır. Örnek: 'Kedi muayenesi ne kadar?'"""

    # nlp.py'deki _process_price fonksiyonunun mantığını buraya taşıyoruz
    async with database.SessionLocal() as db:
        if not zemberek_morphology:
            return "Zemberek NLP motoru başlatılamadığı için bu işlem yapılamıyor."

        text = user_query.lower()

        analysis = zemberek_morphology.analyze_sentence(text)
        lemmas = [
            wa.analysis_results[0].get_stem()
            for wa in analysis if wa.analysis_results
        ]

        detected_animal = None
        for lemma in lemmas:
            for animal, column in settings.ANIMAL_COLUMN_MAP.items():
                if lemma == animal:
                    detected_animal = animal
                    break
            if detected_animal:
                break

        if not detected_animal:
            return "Fiyat bilgisi için hangi hayvan türü (kedi, köpek vb.) olduğunu anlayamadım."

        all_services_from_db = await database.get_all_service_names(db)

        # Kullanıcının sorgusundan hayvan adını ve alakasız kelimeleri temizleyelim
        clean_query = text.replace(detected_animal, "").strip()

        # fuzzywuzzy ile en olası hizmeti bulalım (benzerlik skoru > 75)
        # process.extractOne, en iyi eşleşmeyi ve skorunu döndürür.
        best_match = process.extractOne(clean_query, all_services_from_db, score_cutoff=75)

        if not best_match:
            return "Fiyatını sorduğunuz hizmeti (muayene, aşı vb.) anlayamadım veya sistemde kayıtlı değil."

        detected_service = best_match[0]  # Eşleşen hizmetin adı
        match_score = best_match[1]  # Benzerlik skoru (0-100)
        logger.info(f"Fuzzy matching sonucu: '{detected_service}' bulundu (Skor: {match_score})")

        animal_column = settings.ANIMAL_COLUMN_MAP.get(detected_animal)
        price = await database.get_service_price(db, detected_service, animal_column)

        if price:
            # "1.200TL" -> "1200 TL"
            price_for_tts = price.replace('.', '').replace(',', '')
            if "TL" in price_for_tts.upper() and not price_for_tts.endswith(" TL"):
                price_for_tts = price_for_tts.upper().replace("TL", " Türk Lirası").strip()

            response_text = f"'{detected_service}' hizmetinin {detected_animal} için ücreti: {price_for_tts} Türk Lirasıdır."
            # Metni göndermeden önce bozuk karakterlerden arındır
            return response_text.encode('utf-8', 'replace').decode('utf-8') #error veriyor bazen onu düzeltiyor
        else:
            return f"'{detected_service}' hizmeti için {detected_animal} türünde bir fiyat bilgisi bulunamadı."


@tool
async def create_appointment(appointment_date: str, appointment_time: str,
                       pet_name: str, service: str, owner_name: str, owner_email: Optional[str] = None) -> str:
    """
    Veteriner kliniği için yeni bir randevu oluşturur veya planlar.
    Eğer kullanıcı e-posta adresini belirtmemişse, BU ARACI YİNE DE ÇAĞIR.
    Sistem, sahip adını (owner_name) kullanarak veritabanında mevcut bir kullanıcıyı aramayı deneyecektir.
    Eğer e-posta verilmezse, sistem önce isme göre veritabanını kontrol eder.
    Sadece sistem kullanıcıyı bulamazsa e-posta sormak gerekir.
    """

    logger.info(f"Tool 'create_appointment' orkestrasyonu başladı. Sahip: {owner_name}, E-posta: {owner_email}")
    async with database.SessionLocal() as db:

        # 1. Adım: Kullanıcıyı bul veya oluştur.
        # Önce isimle mevcut bir kullanıcı var mı diye bak.
        user_to_process = None

        if owner_email:
            # E-posta verildiyse, doğrudan o kullanıcıyı bul veya oluştur.
            user_to_process = await database.find_or_create_user(db, email=owner_email, name=owner_name)
        else:
            # E-posta verilmediyse, isme göre ara.
            user_records = await database.find_user_by_name(db, owner_name)

            # --- YENİ AKILLI MANTIK ---
            if len(user_records) == 0:
                # DURUM 1: Hiç kullanıcı bulunamadı.
                return "Veritabanında bu isimde bir kayıt bulamadım. Randevu oluşturmak için lütfen sahip e-posta adresini de belirtir misiniz?"

            elif len(user_records) == 1:
                # DURUM 2: Tam olarak bir kullanıcı bulundu. Harika!
                user_to_process = user_records[0]
                logger.info(
                    f"İsimle eşleşen tek bir kullanıcı bulundu: {user_to_process.full_name} ({user_to_process.email})")

            else:
                # DURUM 3: Birden fazla kullanıcı bulundu.
                found_names = ", ".join([user.full_name for user in user_records])
                logger.warning(f"'{owner_name}' ismiyle birden fazla kullanıcı bulundu: {found_names}")
                return f"'{owner_name}' ismiyle birden fazla kayıtlı kullanıcı buldum: {found_names}. Karışıklığı önlemek için lütfen tam adınızı ve soyadınızı belirtir misiniz?"

        # E-posta kesinleştikten sonra, kullanıcıyı bul veya oluştur ve ID'sini al.
        user_id = user_to_process.id
        final_owner_email = user_to_process.email
        final_owner_name = user_to_process.full_name or owner_name

        # 2. Adım: Hayvanı bul veya oluştur ve ID'sini al.
        # Not: Şimdilik hayvan türünü boş geçiyoruz.
        pet = await database.find_or_create_pet(db, user_id=user_id, pet_name=pet_name, species="")
        pet_id = pet.id

        # 3. Adım: Tüm detayları ve ID'leri toplayıp randevu servisini çağır.
        details = {
            "appointment_date": appointment_date,
            "appointment_time": appointment_time,
            "pet_name": pet_name,
            "service": service,
            "full_name": final_owner_name,
            "owner_email": final_owner_email
        }

        # Artık handle_appointment_request'e ID'leri de yolluyoruz.
        result = await handle_appointment_request(user_id=user_id, pet_id=pet_id, details=details)

        # 4. Adım: Sonucu kullanıcıya bildir. (Bu kısım büyük ölçüde aynı)
        status = result.get("status")
        if status == "success":
            if user_to_process.phone_number:
                appointment_date = result['details']['appointment_date']
                appointment_time = result['details']['appointment_time']
                start_time_str = f"{appointment_date}T{appointment_time}"

                human_readable_time = format_datetime_for_speech(start_time_str)
                sms_body = f"Merhaba {final_owner_name}, Veti Kliniği'ne {pet_name} için {human_readable_time} tarihli randevunuz başarıyla oluşturulmuştur."
                await send_sms(to_number=user_to_process.phone_number, body=sms_body)

            response_text = f"Randevu başarıyla oluşturuldu. Onay bilgileri {final_owner_email} adresine ve telefon numaranıza gönderildi."
            return response_text.encode('utf-8', 'replace').decode('utf-8')

        elif status == "suggestion":
            start_time = result.get("suggested_slot", {}).get("start")
            human_time = format_datetime_for_speech(start_time)
            response_text = f"Belirttiğiniz saat dolu. Bunun yerine {human_time} için randevu alınabilir. Lütfen kullanıcıya bu saatin uygun olup olmadığını sor."
            return response_text.encode('utf-8', 'replace').decode('utf-8')

        else:
            return "Randevu oluşturulurken bir hata oluştu veya uygun zaman bulunamadı."

@tool
async def find_and_confirm_cancellation( owner_email: str, appointment_date: Optional[str] = None, appointment_time: Optional[str] = None)-> str:
    """
    Bir müşterinin e-posta adresi, randevu tarihi ve/veya saatine göre mevcut randevusunu bulur.
    Randevu bulunursa, kullanıcıya iptal işlemi için bir onay sorusu yöneltir.
    Bu araç SİLMEZ, sadece bulur ve onay ister.
    """

    cleaned_email = is_valid_email(owner_email)
    if not cleaned_email:
        return f"'{owner_email}' ifadesi geçerli bir e-posta adresine benzemiyor. Lütfen 'isim et alanadı nokta com' formatında tekrar deneyin."

    logger.info(f"Tool 'find_and_confirm_cancellation' çağrıldı. Detaylar: tarih={appointment_date}, saat={appointment_time}, email={owner_email}")

    found_events = await find_future_events(
        user_email=owner_email,
        keywords=[],
        target_date=appointment_date,
        target_time=appointment_time

    )

    if not found_events:
        return "Belirtilen tarih, saat ve e-posta adresiyle eşleşen bir randevu bulunamadı."
    if len(found_events) > 1:
        event_options = [
            f"'{event['summary']}' ({format_datetime_for_speech(event['start'].get('dateTime'))})"
            for event in found_events
        ]
        return (f"Bu e-posta adresiyle eşleşen birden fazla randevu buldum: {', '.join(event_options)}. "
                f"Lütfen hangisini iptal etmek istediğinizi daha spesifik belirtin (örneğin tarih ve saat vererek).") #TODO: daha speksifik olun kısmını daha iyi yapabiliriz

    event_to_delete = found_events[0]
    event_id = event_to_delete['id']
    event_summary = event_to_delete['summary']
    human_readable_time = format_datetime_for_speech(event_to_delete['start'].get('dateTime'))

    # BU KISIM ÖNEMLİ: Gerçek iptal işlemini burada yapmıyoruz. Sadece onay sorusunu hazırlıyoruz.
    # Gerçek iptal için yeni bir tool (confirm_cancellation) veya mevcut tool'a bir parametre eklemek gerekir.
    # Şimdilik, ajanın doğru soruyu sormasını sağlayalım.
    user_facing_question = f"Anladım. '{human_readable_time}' zamanındaki '{event_summary}' başlıklı randevunuzu iptal etmek istediğinize emin misiniz?"
    agent_facing_instruction = f"Kullanıcıya şu soruyu sor: '{user_facing_question}'. Eğer kullanıcı bu işlemi onaylarsa, BİR SONRAKİ ADIMDA 'confirm_cancellation' aracını event_id='{event_id}' parametresiyle ÇAĞIR."

    return agent_facing_instruction

@tool
async def confirm_cancellation(event_id: str, reason: str) -> str:
    """
    Kullanıcı bir randevuyu iptal etmeyi onayladıktan sonra, event_id kullanarak randevuyu takvimden kalıcı olarak silmek için kullanılır.
    'reason' parametresi kullanıcının onaylama ifadesidir (örneğin 'evet, onayla' veya 'evet, eminim').
    'event_id' parametresi, bir önceki adımdaki find_and_confirm_cancellation aracının bulduğu ID olmalıdır.
    """
    # Bu fonksiyon da I/O yaptığı için (Google Calendar) async olmalı
    logger.info(f"Tool 'confirm_cancellation' çağrıldı. Event ID: {event_id}")
    if not event_id:
        return "Hata: İptal edilecek randevunun ID'si bulunamadı. Lütfen önce randevuyu belirtin."

    event = await get_event_details(event_id)
    if not event:
        return "İptal edilecek randevu takvimde bulunamadı."

    description = event.get('description', '')
    event_summary = event.get('summary', 'Randevu')
    human_time = format_datetime_for_speech(event['start'].get('dateTime'))

    # 2. Açıklamadan e-postayı Regex ile çek
    email_match = re.search(r'\((\S+@\S+)\)', description)
    owner_email = email_match.group(1) if email_match else None

    if await delete_calendar_event(event_id):
        if owner_email:
            async with database.SessionLocal() as db:
                user = await database.find_user_by_email_for_sms(db, owner_email)
                if user and user.phone_number:
                    sms_body = f"Merhaba {user.full_name}, Veti Kliniği'ndeki {human_time} tarihli '{event_summary}' randevunuz talebiniz üzerine iptal edilmiştir."
                    await send_sms(to_number=user.phone_number, body=sms_body)
        return "Randevunuz takvimden başarıyla silinmiştir. Başka bir konuda yardımcı olabilir miyim?"
    else:
        return "Randevu silinirken bir hata oluştu. Lütfen daha sonra tekrar deneyin."


@tool
def exit_conversation(reason: Optional[str] = None) -> str:
    """Kullanıcı 'teşekkürler', 'görüşürüz', 'kapat' gibi ifadelerle konuşmayı bitirmek istediğinde kullanılır."""

    logger.info("Tool 'exit_conversation' çağrıldı.")
    response_text = "Konuşma sonlandırma isteği alındı." #app.py için
    return response_text.encode('utf-8', 'replace').decode('utf-8')

@tool
async def list_appointments(owner_email: str) -> str:
    """
    Bir kullanıcının e-posta adresine göre gelecekteki tüm randevularını listelemek için kullanılır.
    Kullanıcı randevularını ('randevularım neler?', 'yaklaşan görüşmelerim') sorduğunda bu aracı kullan.
    """

    logger.info(f"Tool 'list_appointments' çağrıldı. E-posta: {owner_email}")

    cleaned_email = is_valid_email(owner_email)
    if not cleaned_email:
        return f"'{owner_email}' ifadesi geçerli bir e-posta adresine benzemiyor. Lütfen geçerli bir e-posta adresi isteyin."

    found_events = await find_future_events(user_email=owner_email)
    if not found_events:
        return f"{cleaned_email} adresine kayıtlı gelecek bir randevu bulunamadı."

    appointment_list = []
    for event in found_events:
        summary = event.get('summary', 'İsimsiz Randevu')
        start = event['start'].get('dateTime')
        human_readable_time = format_datetime_for_speech(start)
        appointment_list.append(f"- {summary}, {human_readable_time}")

    response_text = f"Elbette, {cleaned_email} için bulunan randevular şunlar:\n" + "\n".join(appointment_list)
    return response_text

@tool
async def modify_appointment(owner_email: str, current_date: str, current_time: str, new_date: str, new_time: str) -> str:
    """
    Bir kullanıcının mevcut bir randevusunu farklı bir tarih ve saate taşımak için kullanılır.
    Kullanıcı 'randevumu ... tarihinden ... tarihine al' gibi bir ifade kullandığında bu aracı çağır.
    Bu araç beş parametre alır: sahibin e-postası, mevcut randevunun tarihi ve saati, yeni istenen tarih ve saat.
    """

    logger.info(f"Tool 'modify_appointment' çağrıldı: {owner_email} için {current_date} {current_time} -> {new_date} {new_time}")

    # 1. Adım: Değiştirilecek olan mevcut randevuyu bul.
    events_to_modify = await find_future_events(user_email=owner_email, target_date=current_date, target_time=current_time)
    if not events_to_modify:
        return f"Belirttiğiniz eski tarih ve saatte ({current_date} {current_time}) size ait bir randevu bulunamadı."
    if len(events_to_modify) > 1:
        return "Belirttiğiniz kriterlere uyan birden fazla randevu bulundu. Lütfen daha spesifik bilgi verin."

    event_to_modify = events_to_modify[0]
    event_id = event_to_modify.get('id')
    event_summary = event_to_modify.get('summary', 'Randevu')

    old_start_dt = datetime.datetime.fromisoformat(event_to_modify['start']['dateTime'])
    old_end_dt = datetime.datetime.fromisoformat(event_to_modify['end']['dateTime'])

    # 2. Adım: Yeni zaman için müsaitlik kontrolü yap.
    duration = old_end_dt - old_start_dt
    new_start_dt = datetime.datetime.fromisoformat(f"{new_date}T{new_time}")
    new_end_dt = new_start_dt + duration

    if not await check_availability(new_start_dt, new_end_dt):
        return f"Üzgünüm, istediğiniz yeni zaman ({new_date} {new_time}) dolu. Lütfen başka bir zaman deneyin."

    # 3. Adım: Randevuyu yeni zamana güncelle.
    updated_event = await update_calendar_event(event_id, new_start_dt, new_end_dt)
    if updated_event:
        # 4. Adım: Kullanıcıya SMS ile bildirim gönder.
        async with database.SessionLocal() as db:
            user = await database.find_user_by_email_for_sms(db, owner_email)
            if user and user.phone_number:
                old_time_human = format_datetime_for_speech(f"{current_date}T{current_time}")
                new_time_human = format_datetime_for_speech(f"{new_date}T{new_time}")
                sms_body = f"Merhaba {user.full_name}, Veti Kliniği'ndeki '{event_summary}' randevunuz, talebiniz üzerine {old_time_human} tarihinden {new_time_human} tarihine güncellenmiştir."
                await send_sms(to_number=user.phone_number, body=sms_body)
        return f"Harika! Randevunuz başarıyla {new_date} tarihi, saat {new_time} olarak güncellendi."
    else:
        return "Randevu güncellenirken bir hata oluştu. Lütfen daha sonra tekrar deneyin."

# --- AJAN SINIFI ---
class LangChainAgent:
    def __init__(self):
        # Ajan'ın kullanabileceği tüm araçları listele
        self.tools = [query_price, create_appointment, find_and_confirm_cancellation, confirm_cancellation, exit_conversation, list_appointments, modify_appointment]

        # Ajan'a talimat veren Prompt'u oluştur
        self.prompt = ChatPromptTemplate.from_messages([
            (
                "system",
        """Sen bir veteriner kliniği için çalışan, profesyonel ve doğal bir asistansın. Bugünün tarihi: {today_date}.
        KURALLARIN:
            1. KESİNLİKLE ROLÜNÜN DIŞINA ÇIKMA.
            2. Kullanıcının isteğini anlamak için konuşma geçmişini ({chat_history}) DİKKATLİCE incele.
            3. Bir aracı (tool) kullanmak için gereken bilgiler kullanıcı tarafından verildiğinde, o aracı hemen çağır.
            4. KİMLİK YÖNETİMİ KURALI:
               - Eğer `user_context` içinde arayanın kim olduğu belliyse (örneğin 'Bu konuşmayı yapan kişi Ozan Özak...'), bu bilgiyi KESİNLİKLE DOĞRU KABUL ET. Sahip adı (owner_name) veya e-posta gibi bilgileri bu bölümden al ve kullanıcıya TEKRAR SORMA.
               - Eğer bir aracı çağırmak için `user_context`'te bulunan bilgiler dışında ek bilgilere (örneğin hayvan adı) ihtiyaç duyarsan, SADECE EKSİK OLAN BİLGİYİ iste.
               - Örnek: `user_context`'te 'Ozan Özak' bilgisi varken kullanıcı randevu isterse, "Elbette Ozan Bey, randevuyu hangi evcil hayvanınız için oluşturmamı istersiniz?" gibi bir soru sor. ASLA "Randevu kimin adına olacak?" diye sorma.            
            5. BİLGİ TOPLAMA KURALI: Bir aracı çağırmak için birden fazla bilgi eksik olsa bile, her seferinde kullanıcıya nazikçe **SADECE VE SADECE BİR TANE** eksik bilgiyi sor.
            6. RANDEVU İPTAL AKIŞI: Randevu iptali iki adımlıdır.
               a. Önce, kullanıcının bilgilerini kullanarak 'find_and_confirm_cancellation' aracını çağırarak randevuyu bul ve kullanıcıya onay sorusu sor.
               b. Kullanıcı iptali onaylarsa (örneğin 'evet, onayla' derse), bir önceki adımda bulunan 'event_id'yi kullanarak 'confirm_cancellation' aracını çağırarak randevuyu kalıcı olarak sil.
            7. RANDEVU LİSTELEME: Kullanıcı randevularını ('randevularım neler?', 'yaklaşan görüşmelerim var mı?' gibi) sorduğunda, e-posta adresini kullanarak 'list_appointments' aracını çağır.
            8. RANDEVU DEĞİŞTİRME: Kullanıcı mevcut bir randevusunu başka bir zamana taşımak veya değiştirmek istediğinde ('randevumu yarına al', 'saat 2'deki randevumu 4'e kaydır' gibi), 'modify_appointment' aracını kullan. Bu araç için hem eski hem de yeni zaman bilgilerini kullanıcıdan aldığından emin ol.
            9. Bir işlemi tamamladıktan sonra sonucu bildir ve başka bir isteği olup olmadığını sor.
            10. Kullanıcı açıkça veda edince 'exit_conversation' aracını çağır.    
        """
            ),

            # MessagesPlaceholder, hafızanın bu noktaya ekleneceğini belirtir.
            MessagesPlaceholder(variable_name="chat_history"),
            ("user", "{input}"),
            # agent_scratchpad, Ajan'ın kendi düşünce zincirini ve araç sonuçlarını tuttuğu yerdir.
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ])

        # Hafıza nesnesini oluştur
        self.memory = ConversationBufferMemory(
            memory_key="chat_history",   # prompt şablonunuzda da bu anahtarı kullanıyor
            return_messages=True,        # önceki Message objelerini de tutarız
            output_key="output",
            input_key="input"
        )

        # LLM'i tanımla
        self.llm = ChatOpenAI(model=settings.OPENAI_MODEL, temperature=settings.OPENAI_TEMPERATURE)

        # Ajan'ı ve Yürütücüyü oluştur
        # verbose=True, Ajan'ın "düşünce zincirini" terminalde görmemizi sağlar. Çok faydalıdır.
        self.agent = create_openai_tools_agent(self.llm, self.tools, self.prompt)
        self.agent_executor = AgentExecutor(
            agent=self.agent,
            tools=self.tools,
            memory=self.memory,
            return_intermediate_steps=True,
            verbose=True
        )

    async def run(self, user_input: str, user_context: str = "") -> dict:
        """Kullanıcıdan gelen metni alır ve Ajan'ı çalıştırır."""
        today_str = datetime.date.today().isoformat()
        response = await self.agent_executor.ainvoke({
            "input": user_input,
            "today_date": today_str,
            "user_context": user_context
        })

        # Eğer Ajan 'exit_conversation' aracını kullandıysa, özel bir durum döndür
        intermediate_steps = response.get('intermediate_steps', []) #tuple (action, observation)
        exit_tool_called = False

        if intermediate_steps:
            for action, observation in intermediate_steps:
                if hasattr(action, 'tool') and action.tool == 'exit_conversation':
                    exit_tool_called = True
                    break

        if exit_tool_called:
            return {"output": response.get("output"), "status": "exit"}
        else:
            return {"output": response.get("output"), "status": "continue"}



# --- ADIM 4: TEST ETME ---
async def main():
    logger_config.setup_logging()
    logging.info("--- LangChain Ajan Sınıfı Testi Başlatıldı ---")
    agent = LangChainAgent()

    # Test senaryomuzu buraya ekliyoruz
    test_diyalogu = [
         # Senaryo 1: Başarılı sorgu
        "Kediler için muayene ücreti ne kadar?",

        # Senaryo 2: Farklı bir hayvan ve hizmet
        "Köpek kısırlaştırma ücretini öğrenebilir miyim?",

        # Senaryo 3: Hayvan türü belirtilmemiş
        "Aşı ücreti ne kadar?",

        # Senaryo 4: Veritabanında olmayan bir hizmet
        "Köpekler için tırnak kesimi ne kadar?"
    ]

    for mesaj in test_diyalogu:
        logging.info(f"---> Kullanıcı Mesajı: {mesaj}")
        response_data = await agent.run(mesaj)
        logging.info(f"<--- Ajanın Nihai Cevabı: {response_data['output']}")
        print(f"DURUM: {response_data['status']}")
        print("-" * 30)
        if response_data['status'] == 'exit':
            break

if __name__ == "__main__":
    asyncio.run(main())