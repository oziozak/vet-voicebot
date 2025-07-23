import logging
import config
from calendar_integration import  (confirm_suggested_event, find_future_events, delete_calendar_event,
                                    extract_data_from_text, handle_appointment_request)
from utils import format_datetime_for_speech, is_valid_email
from zemberek import TurkishMorphology

#"nlp" adında bir logger oluşturur.
logger = logging.getLogger(__name__)

class Conversation:
    def __init__(self, db_module, openai_client):
        """
        Konuşma yöneticisini başlatır.
        Tüm bağımlılıkları (veritabanı, AI istemcisi) ve durumu (hafıza) içinde tutar.
        """
        logger.info("⏳ Zemberek NLP motoru başlatılıyor...")
        self.morphology = TurkishMorphology.create_with_defaults()
        logger.info("✅ Zemberek NLP motoru hazır.")

        self.db = db_module
        self.openai_client = openai_client

        # Konuşma durumunu ve hafızasını sınıf içinde tutuyoruz
        self.status = None
        self.context = {}

        # Hayvan adını veritabanı sütununa çeviren harita
        self.animal_columns = config.NLP["ANIMAL_COLUMN_MAP"]

    def handle(self, transcript: str) -> tuple[str, str | None]:
        """
        Ana yönlendirici. Gelen metni alır, durumu kontrol eder ve doğru işlemi yapar.
        """
        response, new_status, new_context = "", None, {}

        # 1. Mevcut bir konuşma akışı var mı?
        if self.status == 'waiting_for_confirmation':
            response, new_status, new_context = self._process_confirmation(transcript, self.context.get('suggestion'))

        elif self.status == 'waiting_for_cancellation_confirmation':
            response, new_status, new_context = self._process_cancellation_confirmation(transcript, self.context)

        elif self.status in ['waiting_for_email', 'waiting_for_pet_info', 'waiting_for_service']:
            # Kullanıcı eksik bilgiyi (e-posta, hayvan adı veya hizmet) sağladı.
            # Bu yeni bilgiyi eski context ile birleştirip işlemi yeniden dene.
            logger.debug(f"DEBUG: '{self.status}' durumu için gelen cevap işleniyor: {transcript}")

            # Sadece yeni söylenen bilgiyi analiz et
            newly_provided_details = extract_data_from_text(transcript).get('details', {})

            # Eğer kullanıcı sadece "kontrol" gibi tek kelime söylediyse, 'service' alanına ata
            if self.status == 'waiting_for_service' and not newly_provided_details.get('service'):
                newly_provided_details['service'] = transcript.strip()

            combined_details = self.context.copy()
            combined_details.update(newly_provided_details)

            # İşlemi tam bilgilerle yeniden başlat
            response, new_status, new_context = self._process_appointment(details=combined_details,
                                                                          context=self.context)

        elif self.status == 'waiting_for_email_for_cancellation':
            # Kullanıcı e-postasını söylediğinde, eski context'i yeni bilgiyle birleştir
            email_details = extract_data_from_text(transcript).get('details', {})
            combined_details = self.context.copy()
            combined_details.update(email_details)
            response, new_status, new_context = self._process_cancellation(details=combined_details,
                                                                           context=self.context)

        # 2. Yeni bir konuşma başlıyorsa, niyeti anla
        else:
            data = extract_data_from_text(transcript)
            if not data:
                return self._fallback("Üzgünüm, isteğinizi işlerken bir sorun oluştu."), None

            intent = data.get("intent", "general_chat")
            details = data.get("details", {})
            logger.info(f"🔍 Algılanan Niyet: {intent}")

            if intent == 'exit':
                response, new_status, new_context = self._process_exit()
            elif intent == 'price_query':
                response, new_status, new_context = self._process_price(transcript)
            elif intent == 'appointment_request':
                response, new_status, new_context = self._process_appointment(details=details, context={'original_transcript': transcript})
            elif intent == 'cancel_appointment':
                response, new_status, new_context = self._process_cancellation(details=details, context={'original_transcript': transcript})
            else:  # general_chat
                response = self._get_dynamic_response(transcript)

        # Durumu ve hafızayı güncelle
        self.status = new_status
        self.context = new_context or {}

        final_response = response or self._fallback("Üzgünüm, tam olarak anlayamadım.")
        return final_response, self.status

    def _get_dynamic_response(self, prompt: str) -> str:
        system_prompt = (
            "Sen bir veteriner kliniği asistanısın. Yanıtların kısa, öz, kibar ve profesyonel olsun."
        )
        try:
            response = self.openai_client.chat.completions.create(
                model=config.OPENAI.get('MODEL'),
                messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}],
                max_tokens=100
            )
            reply = response.choices[0].message.content.strip()
            logger.info(f"🧠 GPT Yanıtı: {reply}")
            return reply
        except Exception as e:
            logger.info(f"GPT yanıtı alınırken hata: {e}")
            return "Üzgünüm, şu anda size yardımcı olamıyorum."

    def _fallback(self, message: str) -> str:
        return self._get_dynamic_response(message)

    def _process_exit(self):
        response = self._get_dynamic_response("Kullanıcı veda ediyor. Kibarca karşılık ver.")
        return response, 'exit', {}

    def _process_price(self, transcript: str):
        text = transcript.lower()
        animal_root_map = {
            "kedi": ["kedi"], "köpek": ["köpek", "köpeğ"], "kuş": ["kuş"],
            "sürüngen": ["sürüngen"], "kemirgen": ["kemirgen"], "egzotik": ["egzotik"]
        }
        analysis = self.morphology.analyze_sentence(text)

        lemmas = [
        wa.analysis_results[0].get_stem()
        for wa in analysis
        if wa.analysis_results
        ]

        detected_animal = next(
            (canonical for lemma in lemmas for canonical, variations in animal_root_map.items() if lemma in variations),
            None)
        if not detected_animal:
            return self._get_dynamic_response(
                f"Kullanıcı '{transcript}' dedi ama hangi hayvan için fiyat istediğini belirtmedi. Lütfen hangi hayvan için fiyat sorduğunu belirtmesini iste."), None, self.context

        all_services_from_db = self.db.get_all_service_names()
        detected_service = next((svc for svc in all_services_from_db if svc.lower() in text), None)
        if not detected_service:
            detected_service = next((svc for lemma in lemmas for svc in all_services_from_db if lemma == svc.lower()),
                                    None)

        if not detected_service:
            return self._get_dynamic_response(
                f"Kullanıcı '{transcript}' dedi ama bir hizmet adı bulamadım. Nazikçe hizmeti tekrar sormasını veya yardımcı olamayacağını belirt."), None, self.context

        animal_column = self.animal_columns.get(detected_animal)
        price = self.db.get_service_price(detected_service, animal_column)

        if price:
            prompt = f"'{detected_service}' hizmetinin {detected_animal} için ücreti {price}. Bu bilgiyi kullanıcıya kibarca söyle."
        else:
            prompt = f"'{detected_service}' hizmeti {detected_animal} için mevcut değil veya bir fiyat belirtilmemiş. Bu durumu kullanıcıya nazikçe açıkla."
        return self._get_dynamic_response(prompt), None, self.context

    def _process_appointment(self, details: dict, context: dict = None):
        # Artık metni analiz etmeye gerek yok, bilgiler hazır.
        service = details.get('service')
        if not service or service.lower() in ['randevu', 'randevusu']:
            updated_context = details
            if context:  # original_transcript'i koru
                updated_context['original_transcript'] = context.get('original_transcript')
            response = "Elbette, randevunuzu planlayabilirim. Bu randevu ne içindi acaba? (Örneğin: muayene, aşı, kontrol)"
            return response, 'waiting_for_service', updated_context

        # Adım 2: Tüm bilgiler tamsa, takvim akışını SADECE BİR KEZ çağır.
        # handle_appointment_request'e user_text=None gönderiyoruz çünkü tüm bilgiler zaten details'in içinde.
        result = handle_appointment_request(details=details)
        status = result.get("status")
        new_details = result.get("details", {})
        updated_context = new_details.copy()
        if context:
            updated_context['original_transcript'] = context.get('original_transcript')


        if status == "missing_email" or status == "invalid_email":
            # invalid_email da bu blokta ele alınabilir
            return (
                "E-posta adresinizi öğrenebilir miyim?",
                "waiting_for_email",
                updated_context
            )

        if status == "missing_pet_info":
            return (
                "Tabii, yardımcı olurum. Bu randevu hangi hayvanınız içindi?",
                "waiting_for_pet_info",
                updated_context
            )

        # 6) Tamamlandıysa
        if status == "success":
            human_readable_time = format_datetime_for_speech(
                new_details.get("appointment_date") + "T" + new_details.get("appointment_time"))

            pet_name = new_details.get("pet_name", "evcil hayvanınız")

            prompt = (
                f"Kullanıcının {pet_name} için {human_readable_time} tarihli randevusunun başarıyla oluşturulduğunu onayla. "
                f"Başka bir konuda yardımcı olup olamayacağını sor."
            )

            reply = self._get_dynamic_response(prompt)
            return reply, None, {}

        # 7) Saat dolu -> öneri
        if status == "suggestion":
            slot = result["suggested_slot"]
            human_time = format_datetime_for_speech(slot["start"])
            return (
                f"Belirttiğiniz saat dolu. Size bunun yerine {human_time} için bir randevu önerebilirim, uygun mudur?",
                "waiting_for_confirmation",
                {"suggestion": result, "original_transcript": context.get('original_transcript')}
            )

        # 8) Bütünüyle doluysa veya hata
        if status == "unavailable":
            reply = self._get_dynamic_response(
                "Kontrol ettim ancak belirttiğiniz zaman aralığında hiç uygun saat bulunmuyor."
            )
            return reply, None, {}
        # error fallback
        reply = self._get_dynamic_response(
            "Üzgünüm, randevu oluşturulurken bir sorun oluştu. Lütfen tekrar deneyin."
        )
        return reply, None, updated_context

    def _process_cancellation(self, details: dict, context: dict = None):
        user_email = details.get('owner_email')

        original_transcript = context.get('original_transcript', '') if context else ''

        if not user_email or not is_valid_email(user_email):
            new_context = details.copy()
            new_context['original_transcript'] = original_transcript

            response = self._get_dynamic_response(
                "Elbette, randevunuzu iptal etmenize yardımcı olabilirim. Güvenlik için, sisteme kayıtlı olan e-posta adresinizi söyleyebilir misiniz?")
            return response, 'waiting_for_email_for_cancellation', new_context

        appointment_date = details.get('appointment_date') if details else None
        appointment_time = details.get('appointment_time') if details else None

        analysis = self.morphology.analyze_sentence(original_transcript.lower())
        lemmas = [
            wa.analysis_results[0].get_stem()
            for wa in analysis
            if wa.analysis_results
        ]


        stop_words = {"iptal", "etmek", "istemek", "randevu", "silmek", "yarın", "bugün", "saat"}
        search_keywords = [lemma for lemma in lemmas if lemma not in stop_words]

        found_events = find_future_events(
            user_email=user_email,
            keywords=search_keywords,
            target_date=appointment_date,
            target_time=appointment_time
        )
        if not found_events:
            return self._get_dynamic_response(
                "Belirttiğiniz kriterlere ve e-posta adresinize uygun bir gelecek randevusu bulamadım."), None, {}

        if len(found_events) == 1:
            event = found_events[0]
            event_summary = event['summary']
            event_start_iso = event['start'].get('dateTime', event['start'].get('date'))
            human_readable_time = format_datetime_for_speech(event_start_iso)
            response = (
                f"Anladım. '{human_readable_time}' zamanındaki '{event_summary}' başlıklı randevunuzu iptal etmek istediğinize emin misiniz?")
            return response, 'waiting_for_cancellation_confirmation', {'event_to_delete': event}
        else:
            return self._get_dynamic_response(
                "İsteğinizle eşleşen birden fazla randevu buldum. Lütfen daha spesifik bilgi verin."), None, {}

    def _process_confirmation(self, transcript: str, suggestion):
        intent = self._get_confirmation_intent(transcript)
        logger.info(f"🔍 Onay Niyeti: {intent}")

        if intent == "onay":
            result = confirm_suggested_event(suggestion)
            response = self._get_dynamic_response("Kullanıcı önerilen randevuyu kabul etti. Kibarca onayla.")
            return response, None, {}
        elif intent == "red":
            response = self._get_dynamic_response(
                "Kullanıcı önerilen randevuyu reddetti. Başka bir isteği olup olmadığını sor.")
            return response, None, {}
        else:  # belirsiz
            response = self._get_dynamic_response(
                "Kullanıcıdan net bir 'evet' veya 'hayır' cevabı alamadım. Lütfen önerilen saatin uygun olup olmadığını tekrar sor.")
            return response, 'waiting_for_confirmation', {'suggestion': suggestion}

    def _process_cancellation_confirmation(self, transcript: str, context: dict):
        intent = self._get_confirmation_intent(transcript)
        logger.info(f"🔍 İptal Onay Niyeti: {intent}")
        event_to_delete = context.get('event_to_delete')
        if not event_to_delete:
            return self._get_dynamic_response(
                "Bir hata oluştu, hangi randevunun iptal edileceği bilgisini kaybettim."), None, {}

        if intent == 'onay':
            success = delete_calendar_event(event_to_delete.get('id'))
            prompt = "Randevunuz başarıyla iptal edilmiştir." if success else "Randevuyu silerken bir hata oluştu."
            response = self._get_dynamic_response(prompt)
            return response, None, {}
        elif intent == 'red':
            response = self._get_dynamic_response("Anlaşıldı, iptal işlemi durduruldu.")
            return response, None, {}
        else:
            response = self._get_dynamic_response(
                "Lütfen randevuyu iptal etmek isteyip istemediğinizi net bir şekilde belirtin.")
            return response, 'waiting_for_cancellation_confirmation', context