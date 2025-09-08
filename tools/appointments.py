from pydantic import ValidationError
import database
import re
import logging
from services import appointment_service as svc
from services import google_calendar_client as calendar_client
import datetime
from langchain.tools import tool
from typing import Optional
from utils import format_datetime_for_speech, is_valid_email
from .tool_schemas import (AppointmentCreateInput,
                            ModifyAppointmentInput,
                            FindCancellationInput,
                            CancellationInput,
                            ListAppointmentsInput,
                          )
from time import perf_counter
from observability import (
    increment_metric,
    observe_duration,
    log_tool_start,
    log_tool_end,
)
from context import clinic_context

logger = logging.getLogger(__name__)

@tool
async def create_appointment(
    appointment_date: str,
    appointment_time: str,
    pet_name: str,
    service: str,
    owner_name: str | None = None,
    owner_email: str | None = None,
    owner_phone: str | None = None,  ) -> str:
    """
    Veteriner kliniği için yeni bir randevu oluşturur veya planlar.
    Eğer kullanıcı e-posta adresini belirtmemişse, BU ARACI YİNE DE ÇAĞIR.
    Sistem, sahip adını (owner_name) kullanarak veritabanında mevcut bir kullanıcıyı aramayı deneyecektir.
    Eğer e-posta verilmezse, sistem önce isme göre veritabanını kontrol eder.
    Sadece sistem kullanıcıyı bulamazsa e-posta sormak gerekir.
    """
    clinic = clinic_context.get()

    logger.info(f"Tool 'create_appointment' orkestrasyonu başladı. Sahip: {owner_name}, E-posta: {owner_email}, Telefon: {owner_phone}")
    increment_metric("tool_calls", {"tool": "create_appointment"})
    log_tool_start("create_appointment", owner_email=(owner_email or "")[:64])
    _t0 = perf_counter()

    async with database.SessionLocal() as db:

        # 1. Adım: Kullanıcıyı bul veya oluştur.
        # Önce isimle mevcut bir kullanıcı var mı diye bak.
        user_obj = None

        # 1) Phone -> 2) Email -> 3) Name sırası
        if owner_phone:
            user_obj = await database.find_user_by_phone(db, phone_number=owner_phone)
            if not user_obj:  # Telefonla kullanıcı bulunamazsa, yeni kullanıcı oluşturmak için e-posta sor.
                return "Bu telefon numarasıyla kayıtlı bir kullanıcı bulamadım. Yeni randevu için e-posta adresinizi paylaşır mısınız?"

        elif owner_email:
            user_obj = await database.find_or_create_user(db=db, email=owner_email, name=owner_name, phone=owner_phone)

        elif owner_name:
            candidates = await database.find_user_by_name(db, owner_name)
            if not candidates:
                return "Bu isimle kayıtlı kullanıcı bulunamadı. Lütfen e-posta veya telefon numaranızı belirtin."
            if len(candidates) > 1:
                return f"Aynı isimde birden fazla kullanıcı var. Lütfen randevuyu netleştirmek için e-posta veya telefon numaranızı belirtin."
            user_obj = candidates[0]
            # Adım 4: Hiçbir bilgi verilmediyse veya bulunamadıysa.

        if not user_obj:
            return "Randevu oluşturabilmek için lütfen adınızı, e-postanızı veya telefon numaranızı belirtin."

        # Eksik metadata’yı dolduralım
        final_owner_email = user_obj.email or owner_email
        final_owner_name = user_obj.full_name or owner_name or "Misafir"
        if not user_obj.email and owner_email:
            # email ekleyelim
            user_obj = await database.find_or_create_user(db, email=owner_email, name=final_owner_name,
                                                          phone=owner_phone)

        # 2. Adım: Hayvanı bul veya oluştur ve ID'sini al.
        # Not: Şimdilik hayvan türünü boş geçiyoruz.
        pet = await database.find_or_create_pet(db, user_id=user_obj.id, pet_name=pet_name, species="")

        try:
            payload = AppointmentCreateInput(
                appointment_date = appointment_date,
                appointment_time = appointment_time,
                pet_name = pet_name,
                service = service,
                owner_name = owner_name,
                owner_email = owner_email,
                owner_phone = owner_phone,
                  )
        except Exception:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "create_appointment", "status": "invalid"})
            log_tool_end("create_appointment", status="invalid", duration_ms=dur, reason="bad_input")
            return "Tarih/saat formatı geçersiz olabilir (YYYY-AA-GG ve SS:DD). Lütfen kontrol edip tekrar dener misiniz?"


        # 3. Adım: Tüm detayları ve ID'leri toplayıp randevu servisini çağır.
        details = {
            "appointment_date": payload.appointment_date,
            "appointment_time": payload.appointment_time,
            "pet_name": payload.pet_name,
            "service": payload.service,
            "full_name": final_owner_name,
            "owner_email": final_owner_email
        }

        # Artık handle_appointment_request'e ID'leri de yolluyoruz.
        result = await svc.handle_appointment_request(clinic=clinic, user_id=user_obj.id, pet_id=pet.id, details=details)

        # 4. Adım: Sonucu kullanıcıya bildir. (Bu kısım büyük ölçüde aynı)
        status = result.get("status")
        dur = (perf_counter() - _t0) * 1000
        if status == "success":
            final_owner_email = details.get("owner_email") or "belirtilmedi"
            observe_duration("tool_duration_ms", dur, {"tool": "create_appointment", "status": "success"})
            log_tool_end("create_appointment", status="success", duration_ms=dur, owner_email=final_owner_email)
            return f"Randevu başarıyla oluşturuldu. Onay {final_owner_email} adresine gönderildi."

        if status == "suggestion":
            alt_start = result.get("suggested_slot", {}).get("start")
            human = format_datetime_for_speech(alt_start)
            return f"Belirttiğiniz saat dolu. {human} uygun. Uyar mı?"

        observe_duration("tool_duration_ms", dur, {"tool": "create_appointment", "status": "error"})
        log_tool_end("create_appointment", status="error", duration_ms=dur)
        return "Randevu oluşturulurken bir sorun oluştu, lütfen tekrar deneyin."


@tool
async def find_and_confirm_cancellation(owner_email: str, appointment_date: Optional[str] = None, appointment_time: Optional[str] = None)-> str:
    """
    Bir müşterinin e-posta adresi, randevu tarihi ve/veya saatine göre mevcut randevusunu bulur.
    Randevu bulunursa, kullanıcıya iptal işlemi için bir onay sorusu yöneltir.
    Bu araç SİLMEZ, sadece bulur ve onay ister.
    """
    clinic = clinic_context.get()
    increment_metric("tool_calls", {"tool": "find_and_confirm_cancellation"})
    log_tool_start(
        "find_and_confirm_cancellation",
        owner_email=(owner_email or "")[:64],
        date=(appointment_date or ""),
        time=(appointment_time or "")
    )
    _t0 = perf_counter()

    try:
        payload = FindCancellationInput(
            owner_email=owner_email,
            appointment_date=appointment_date,
            appointment_time=appointment_time,
        )
        owner_email = payload.owner_email
        appointment_date = payload.appointment_date
        appointment_time = payload.appointment_time
    except ValidationError:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "find_and_confirm_cancellation", "status": "invalid"})
        log_tool_end("find_and_confirm_cancellation", status="invalid", duration_ms=dur, reason="bad_input")
        return f"'{owner_email}' ifadesi geçerli bir e-posta adresine benzemiyor veya tarih/saat formatı hatalı. Tarih için YYYY-AA-GG, saat için SS:DD formatını deneyin."

    cleaned_email = is_valid_email(owner_email)
    if not cleaned_email:
        return f"'{owner_email}' ifadesi geçerli bir e-posta adresine benzemiyor. Lütfen 'isim et alanadı nokta com' formatında tekrar deneyin."

    logger.info(f"Tool 'find_and_confirm_cancellation' çağrıldı. Detaylar: tarih={appointment_date}, saat={appointment_time}, email={owner_email}")

    found_events = await svc.find_future_events(
        clinic=clinic,
        user_email=owner_email,
        target_date=appointment_date,
        target_time=appointment_time

    )

    if not found_events:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "find_and_confirm_cancellation", "status": "empty"})
        log_tool_end("find_and_confirm_cancellation", status="empty", duration_ms=dur, matches=0)
        return "Belirtilen tarih, saat ve e-posta adresiyle eşleşen bir randevu bulunamadı."
    if len(found_events) > 1:
        event_options = [
            f"'{event['summary']}' ({format_datetime_for_speech(event['start'].get('dateTime'))})"
            for event in found_events
        ]
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "find_and_confirm_cancellation", "status": "ambiguous"})
        log_tool_end("find_and_confirm_cancellation", status="ambiguous", duration_ms=dur, matches=len(found_events))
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

    dur = (perf_counter() - _t0) * 1000
    observe_duration("tool_duration_ms", dur, {"tool": "find_and_confirm_cancellation", "status": "success"})
    log_tool_end("find_and_confirm_cancellation", status="success", duration_ms=dur, event_id=event_id)
    return agent_facing_instruction

@tool
async def confirm_cancellation( event_id: str, reason: str) -> str:
    """
    Kullanıcı bir randevuyu iptal etmeyi onayladıktan sonra, event_id kullanarak randevuyu takvimden kalıcı olarak silmek için kullanılır.
    'reason' parametresi kullanıcının onaylama ifadesidir (örneğin 'evet, onayla' veya 'evet, eminim').
    'event_id' parametresi, bir önceki adımdaki find_and_confirm_cancellation aracının bulduğu ID olmalıdır.
    """
    clinic = clinic_context.get()
    increment_metric("tool_calls", {"tool": "confirm_cancellation"})
    log_tool_start("confirm_cancellation", event_id=(event_id or "")[:64])
    _t0 = perf_counter()

    # Bu fonksiyon da I/O yaptığı için (Google Calendar) async olmalı
    logger.info(f"Tool 'confirm_cancellation' çağrıldı. Event ID: {event_id}")
    try:
        _ = CancellationInput(event_id=event_id, reason=reason)
    except ValidationError:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "confirm_cancellation", "status": "invalid"})
        log_tool_end("confirm_cancellation", status="invalid", duration_ms=dur, reason="bad_input")
        return "Randevu ID’si ve onay ifadesi gerekiyor."

    if not event_id:
        return "Hata: İptal edilecek randevunun ID'si bulunamadı. Lütfen önce randevuyu belirtin."

    event = await calendar_client.get_event_details(clinic=clinic ,event_id=event_id)
    if not event:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "confirm_cancellation", "status": "not_found"})
        log_tool_end("confirm_cancellation", status="not_found", duration_ms=dur)
        return "İptal edilecek randevu takvimde bulunamadı."

    description = event.get('description', '')
    event_summary = event.get('summary', 'Randevu')
    human_time = format_datetime_for_speech(event['start'].get('dateTime'))

    # 2. Açıklamadan e-postayı Regex ile çek
    email_match = re.search(r'\((\S+@\S+)\)', description)
    owner_email = email_match.group(1) if email_match else None

    dur = (perf_counter() - _t0) * 1000
    if await calendar_client.delete_calendar_event(clinic=clinic, event_id=event_id):
        observe_duration("tool_duration_ms", dur, {"tool": "confirm_cancellation", "status": "success"})
        log_tool_end("confirm_cancellation", status="success", duration_ms=dur, owner_email=(owner_email or ""))
        return "Randevunuz takvimden başarıyla silinmiştir. Başka bir konuda yardımcı olabilir miyim?"
    else:
        observe_duration("tool_duration_ms", dur, {"tool": "confirm_cancellation", "status": "error"})
        log_tool_end("confirm_cancellation", status="error", duration_ms=dur)
        return "Randevu silinirken bir hata oluştu. Lütfen daha sonra tekrar deneyin."

@tool
async def list_appointments(owner_email: str | None = None, owner_phone: str | None = None) -> str:
    """
    Bir kullanıcının e-posta adresine göre gelecekteki tüm randevularını listelemek için kullanılır.
    Kullanıcı randevularını ('randevularım neler?', 'yaklaşan görüşmelerim') sorduğunda bu aracı kullan.
    """
    clinic = clinic_context.get()
    increment_metric("tool_calls", {"tool": "list_appointments"})
    log_tool_start("list_appointments", owner_email=(owner_email or "")[:64])
    _t0 = perf_counter()
    logger.info(f"Tool 'list_appointments' çağrıldı. E-posta: {owner_email}")

    async with database.SessionLocal() as db:

        if owner_email:
            try:
                data = ListAppointmentsInput(owner_email=owner_email)
                owner_email = data.owner_email
            except Exception:
                dur = (perf_counter() - _t0) * 1000
                observe_duration("tool_duration_ms", dur, {"tool": "list_appointments", "status": "invalid"})
                log_tool_end("list_appointments", status="invalid", duration_ms=dur, reason="bad_email")
                return "E-posta adresini doğru formatta girer misiniz"

        if not owner_email and owner_phone:
            user = await database.find_user_by_phone(db, owner_phone)
            if user and user.email:
                owner_email = user.email

        if not owner_email:
            return "Randevularınızı listeleyebilmem için e-posta adresinizi paylaşır mısınız?"
        cleaned_email = is_valid_email(owner_email)

        if not cleaned_email:
            return f"'{owner_email}' geçerli bir e-posta değil. Lütfen doğru e-posta verin."

        found_events = await svc.find_future_events(clinic=clinic, user_email=cleaned_email)

        if not found_events:
            dur = (perf_counter() - _t0) * 1000
            observe_duration("tool_duration_ms", dur, {"tool": "list_appointments", "status": "empty"})
            log_tool_end("list_appointments", status="empty", duration_ms=dur, found=0)
            return f"{cleaned_email} adresine kayıtlı gelecek bir randevu bulunamadı."

        lines = []
        for ev in found_events:
            summary = ev.get('summary', 'Randevu')
            start = ev['start'].get('dateTime')
            human = format_datetime_for_speech(start)
            lines.append(f"- {summary}, {human}")

        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "list_appointments", "status": "success"})
        log_tool_end("list_appointments", status="success", duration_ms=dur, found=len(found_events))
        return "Elbette, yaklaşan randevularınız:\n" + "\n".join(lines)

@tool
async def modify_appointment(owner_email: str, current_date: str, current_time: str, new_date: str, new_time: str) -> str:
    """
    Bir kullanıcının mevcut bir randevusunu farklı bir tarih ve saate taşımak için kullanılır.
    Kullanıcı 'randevumu ... tarihinden ... tarihine al' gibi bir ifade kullandığında bu aracı çağır.
    Bu araç beş parametre alır: sahibin e-postası, mevcut randevunun tarihi ve saati, yeni istenen tarih ve saat.
    """
    clinic = clinic_context.get()
    increment_metric("tool_calls", {"tool": "modify_appointment"})
    log_tool_start("modify_appointment", owner_email=(owner_email or "")[:64])
    _t0 = perf_counter()

    logger.info(f"Tool 'modify_appointment' çağrıldı: {owner_email} için {current_date} {current_time} -> {new_date} {new_time}")
    try:
        payload = ModifyAppointmentInput(
            owner_email = owner_email,
            current_date = current_date,
            current_time = current_time,
            new_date = new_date,
            new_time = new_time,
        )
        owner_email = payload.owner_email
        current_date, current_time = payload.current_date, payload.current_time
        new_date, new_time = payload.new_date, payload.new_time
    except Exception:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "modify_appointment", "status": "invalid"})
        log_tool_end("modify_appointment", status="invalid", duration_ms=dur, reason="bad_input")
        return "Tarih/saat veya e-posta formatı hatalı. Lütfen kontrol edelim."

    # 1. Adım: Değiştirilecek olan mevcut randevuyu bul.
    events_to_modify = await svc.find_future_events(clinic=clinic, user_email=owner_email, target_date=current_date, target_time=current_time)
    if not events_to_modify:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "modify_appointment", "status": "not_found"})
        log_tool_end("modify_appointment", status="not_found", duration_ms=dur)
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

    if not await svc.check_availability(clinic=clinic, start=new_start_dt, end=new_end_dt):
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "modify_appointment", "status": "unavailable"})
        log_tool_end("modify_appointment", status="unavailable", duration_ms=dur)
        return f"Üzgünüm, istediğiniz yeni zaman ({new_date} {new_time}) dolu. Lütfen başka bir zaman deneyin."

    # 3. Adım: Randevuyu yeni zamana güncelle.
    updated_event = await calendar_client.update_calendar_event(clinic, event_id, new_start_dt, new_end_dt)
    if updated_event:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "modify_appointment", "status": "success"})
        log_tool_end("modify_appointment", status="success", duration_ms=dur)
        return f"Harika! Randevunuz başarıyla {new_date} tarihi, saat {new_time} olarak güncellendi."
    else:
        dur = (perf_counter() - _t0) * 1000
        observe_duration("tool_duration_ms", dur, {"tool": "modify_appointment", "status": "error"})
        log_tool_end("modify_appointment", status="error", duration_ms=dur)
        return "Randevu güncellenirken bir hata oluştu. Lütfen daha sonra tekrar deneyin."