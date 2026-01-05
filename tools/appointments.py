from pydantic import ValidationError
import database
import logging
from services import appointment_service as svc
from services import google_calendar_client as calendar_client
import datetime
import asyncio
from langchain.tools import tool
from typing import Optional
from utils import format_datetime_for_speech
from .tool_schemas import (ModifyAppointmentInput, AppointmentCreateInput, CancellationInput)
from context import clinic_context, user_call_context
from sqlalchemy import delete
from database import remove_idempotent_key
from slot_cache import add_slot, drop_slot
from schemas import ClinicCtx
from services.verimor_sms import send_sms as verimor_send_sms
logger = logging.getLogger(__name__)


@tool(args_schema=AppointmentCreateInput)
async def create_appointment(
    appointment_date: str,
    appointment_time: str,
    pet_name: str,
    service: str,
    owner_name: str | None = None,
    owner_email: str | None = None,
    owner_phone: str | None = None,
) -> str:
    """
    Veteriner kliniği için yeni bir randevu oluşturur veya planlar.
    Eğer kullanıcı e-posta adresini belirtmemişse, BU ARACI YİNE DE ÇAĞIR.
    Sistem, sahip adını (owner_name) kullanarak veritabanında mevcut bir kullanıcıyı aramayı deneyecektir.
    """
    clinic = clinic_context.get()
    call_context = user_call_context.get()
    # Prefer explicit tool arg; fallback to call context (multi-tenant safe).
    if not owner_phone: owner_phone = call_context.get("caller_phone") if call_context else None

    logger.info(
        f"Tool 'create_appointment' orkestrasyonu başladı. Sahip: {owner_name}, E-posta: {owner_email}, Telefon: {owner_phone}")

    async with database.SessionLocal() as db:
        # Default clinic için clinic_id'yi None olarak geç
        clinic_id_for_user = None if clinic.id == 'default' else int(clinic.id)
        
        user_obj = None
        # 1. Öncelik: Telefon numarasıyla kullanıcıyı bul
        if owner_phone:
            user_obj = await database.find_user_by_phone(db, phone_number=owner_phone, clinic_id=clinic_id_for_user)
            if user_obj:
                logger.info(f"Mevcut kullanıcı telefon numarasından bulundu: {user_obj.id}")

        # 2. Öncelik: E-posta ile kullanıcıyı bul veya oluştur
        if not user_obj and owner_email:
            user_obj = await database.find_or_create_user(db=db, email=owner_email, name=owner_name, phone=owner_phone,clinic_id=clinic_id_for_user)
            logger.info(f"Kullanıcı e-posta ile bulundu veya YENİ OLUŞTURULDU: {user_obj.id}")

        # 3. Son Çare: Sadece isimle ara (eğer hala kullanıcı bulunamadıysa)
        if not user_obj and owner_name:
            candidates = await database.find_user_by_name(db, owner_name, clinic_id=clinic_id_for_user)
            if len(candidates) == 1:
                user_obj = candidates[0]
                logger.info(f"Kullanıcı sadece isminden bulundu: {user_obj.id}")
            elif len(candidates) > 1:
                return "Bu isimle kayıtlı birden fazla kişi var. Lütfen e-posta veya telefon numarası ile tekrar deneyin."

        if not user_obj:
            logger.warning("Kullanıcı kimliği tespit edilemedi. Agent'a yeniden sorması için yönlendiriliyor.")
            return "Randevuyu kaydedebilmem için sizi sistemde bulamadım. Lütfen adınızı ve e-posta adresinizi paylaşır mısınız?"

        pet = await database.find_or_create_pet(db, user_id=user_obj.id, clinic_id=clinic_id_for_user, pet_name=pet_name, species="")
        final_owner_name = user_obj.full_name or owner_name
        final_owner_email = user_obj.email or owner_email

        details = {
            "appointment_date": appointment_date,
            "appointment_time": appointment_time,
            "pet_name": pet_name,
            "service": service,
            "full_name": final_owner_name,
            "owner_email": final_owner_email
        }

        result = await svc.handle_appointment_request(clinic=clinic, user_id=user_obj.id, pet_id=pet.id,
                                                      details=details)
        status = result.get("status")

        if status == "success":
            # Verimor SMS (non-blocking) — appointment is already saved in DB by appointment_service
            if owner_phone:
                try:
                    clinic_name = getattr(clinic, "name", None) or "İstanbul Veteriner Kliniği"
                    sms_text = (
                        f"Sayın {pet_name} sahibi, {appointment_date} {appointment_time} "
                        f"tarihindeki randevunuz oluşturulmuştur. {clinic_name}."
                    )
                    asyncio.create_task(asyncio.to_thread(verimor_send_sms, owner_phone, sms_text))
                except Exception as e:
                    logger.error("❌ Verimor SMS fire-and-forget failed: %s", e, exc_info=True)
            return f"Randevu başarıyla oluşturuldu. Onay {final_owner_email or 'bilgileri'} adresine gönderildi."
        if status == "duplicate":
            return f"Bu randevu zaten mevcut. {final_owner_email or 'E-posta adresinize'} daha önce onay bilgisi gönderilmişti."
        if status == "suggestion":
            alt_start = result.get("suggested_slot", {}).get("start")
            human = format_datetime_for_speech(alt_start)
            return f"Belirttiğiniz saat dolu. {human} uygun. Uyar mı?"

        return "Randevu oluşturulurken bir sorun oluştu, lütfen tekrar deneyin."


@tool
async def find_and_confirm_cancellation(owner_email: str, appointment_date: Optional[str] = None,
                                        appointment_time: Optional[str] = None) -> str:
    """
    Bir müşterinin bilgilerine göre mevcut randevusunu bulur ve iptal için bir onay sorusu döndürür.
    Bu araç SİLMEZ, sadece bulur ve onay sorusu hazırlar.
    """
    clinic = clinic_context.get()
    logger.info(
        f"Tool 'find_and_confirm_cancellation' çağrıldı. Detaylar: tarih={appointment_date}, saat={appointment_time}, email={owner_email}")

    found_events = await svc.find_future_events(
        clinic=clinic,
        user_email=owner_email,
        target_date=appointment_date,
        target_time=appointment_time
    )

    if not found_events:
        return "Belirtilen bilgilerle eşleşen bir randevu bulunamadı."

    if len(found_events) > 1:
        event_options = [f"'{event['summary']}' ({format_datetime_for_speech(event['start'].get('dateTime'))})" for
                         event in found_events]
        return (f"Bu e-posta adresiyle eşleşen birden fazla randevu buldum: {', '.join(event_options)}. "
                f"Lütfen hangisini iptal etmek istediğinizi daha spesifik belirtin (örneğin tarih ve saat vererek).")

    event_to_delete = found_events[0]

    # Agent'a sadece ve sadece kullanıcıya soracağı soruyu döndürüyoruz.
    user_facing_question = f"Anladım. '{format_datetime_for_speech(event_to_delete['start'].get('dateTime'))}' zamanındaki '{event_to_delete['summary']}' başlıklı randevunuzu iptal etmek istediğinize emin misiniz?"
    return user_facing_question


@tool(args_schema=CancellationInput)
async def confirm_cancellation(
    owner_email: str,
    reason: str,
    appointment_date: Optional[str] = None,
    appointment_time: Optional[str] = None,
    event_id: Optional[str] = None,
) -> str:
    """
    Kullanıcı bir randevuyu iptal etmeyi onayladıktan sonra, randevuyu takvimden kalıcı olarak silmek için kullanılır.
    Bu araç, iptal edilecek randevuyu (event_id verilmediyse) tekrar bularak siler.
    'reason' parametresi kullanıcının onaylama ifadesidir (örneğin 'evet, onayla').
    """
    clinic = clinic_context.get()

    owner_email = (owner_email or "").strip().lower()
    if not owner_email:
        return "Randevunuzu iptal edebilmem için e-posta adresinizi paylaşır mısınız?"

    # If caller didn't provide event_id, re-find deterministically using the same criteria.
    if not event_id:
        found_events = await svc.find_future_events(
            clinic=clinic,
            user_email=owner_email,
            target_date=appointment_date,
            target_time=appointment_time,
        )
        if not found_events:
            return "İptal edilecek randevu bulunamadı. Lütfen tarih/saat veya e-posta bilgisini kontrol edin."
        if len(found_events) > 1:
            return "Birden fazla randevu buldum. Lütfen iptal etmek istediğiniz randevunun tarih ve saatini söyleyin."
        event_id = found_events[0].get("id")

    logger.info("Tool 'confirm_cancellation' çağrıldı. Event ID: %s (email=%s)", event_id, owner_email)

    if not event_id:
        return "İptal edilecek randevu bulunamadı. Lütfen işlemi baştan başlatın."

    # Google Calendar'dan silme işlemi
    if await calendar_client.delete_calendar_event(clinic=clinic, event_id=event_id):
        # Kendi veritabanımızdan da sil
        try:
            async with database.SessionLocal() as db:
                # Önce randevuyu bul
                from sqlalchemy.future import select
                appointment_stmt = select(database.Appointment).where(
                    database.Appointment.google_calendar_event_id == event_id,
                    database.Appointment.clinic_id == int(clinic.id)
                )
                appointment_result = await db.execute(appointment_stmt)
                appointment = appointment_result.unique().scalar_one_or_none()
                
                if appointment:
                    # Randevuyu sil
                    stmt = (
                        delete(database.Appointment)
                        .where(
                            database.Appointment.google_calendar_event_id == event_id,
                            database.Appointment.clinic_id == int(clinic.id)
                        )
                    )
                    await db.execute(stmt)
                    await db.commit()
                    logger.info(f"Randevu (Event ID: {event_id}) yerel veritabanından da silindi.")
                    
                    # İdempotency key'ini de sil
                    idempotency_key = f"{clinic.id}:{appointment.user_id}:{appointment.pet_id}:{appointment.service_name}:{appointment.start_time.isoformat()}"
                    await remove_idempotent_key(db, idempotency_key)
                    logger.info(f"İdempotency key silindi: {idempotency_key}")
                    
                    # Slot cache'e slot ekle (randevu silindi, slot müsait oldu)
                    slot_time = appointment.start_time.strftime("%H:%M")
                    day_iso = appointment.start_time.strftime("%Y-%m-%d")
                    add_slot(str(clinic.id), day_iso, slot_time)
        except Exception as e:
            logger.error(f"Randevu Google'dan silindi ANCAK yerel DB'den silinemedi: {e}")
        
        return "Randevunuz başarıyla iptal edildi. Başka bir konuda yardımcı olabilir miyim?"
    else:
        return "Randevu silinirken bir hata oluştu veya randevu zaten silinmiş olabilir."

# Diğer araçlar (list_appointments, modify_appointment) aynı kalabilir.
# Aşağıdaki kodları değiştirmeden olduğu gibi bırakın.

@tool
async def list_appointments(owner_email: str | None = None, owner_phone: str | None = None) -> str:
    """
    Bir kullanıcının e-posta adresine göre gelecekteki tüm randevularını listelemek için kullanılır.
    Kullanıcı randevularını ('randevularım neler?', 'yaklaşan görüşmelerim') sorduğunda bu aracı kullan.
    """
    clinic = clinic_context.get()
    logger.info(f"Tool 'list_appointments' çağrıldı. E-posta: {owner_email}")

    async with database.SessionLocal() as db:
        if not owner_email and owner_phone:
            user = await database.find_user_by_phone(db, owner_phone, clinic_id=int(clinic.id))
            if user and user.email:
                owner_email = user.email

        if not owner_email:
            return "Randevularınızı listeleyebilmem için e-posta adresinizi paylaşır mısınız?"

        found_events = await svc.find_future_events(clinic=clinic, user_email=owner_email)

        if not found_events:
            return f"{owner_email} adresine kayıtlı gelecek bir randevu bulunamadı."

        lines = [f"- {ev.get('summary', 'Randevu')}, {format_datetime_for_speech(ev['start'].get('dateTime'))}" for ev in found_events]
        return "Elbette, yaklaşan randevularınız:\n" + "\n".join(lines)

@tool(args_schema=ModifyAppointmentInput)
async def modify_appointment(
    owner_email: str | None = None,
    current_date: str | None = None, 
    current_time: str | None = None, 
    new_date: str | None = None, 
    new_time: str | None = None,
    specific_event_id: str | None = None
) -> str:
    """
    Bir kullanıcının mevcut bir randevusunu farklı bir tarih ve saate taşımak için kullanılır.
    
    Kullanım 1 (İlk arama): owner_email + (current_date/current_time) + (new_date/new_time) verin.
        - Tek randevu bulunursa direkt değiştirir
        - Birden fazla bulunursa ID'li liste döndürür
    
    Kullanım 2 (Seçim sonrası): specific_event_id + (new_date/new_time) verin.
        - Direkt o randevuyu değiştirir
    """
    clinic = clinic_context.get()
    call_context = user_call_context.get()
    
    # Telefon numarasından owner_email'i bulmaya çalış (eğer verilmemişse)
    if not owner_email and call_context:
        caller_phone = call_context.get("caller_phone")
        if caller_phone:
            async with database.SessionLocal() as db:
                clinic_id_for_user = None if clinic.id == 'default' else int(clinic.id)
                user = await database.find_user_by_phone(db, caller_phone, clinic_id=clinic_id_for_user)
                if user:
                    owner_email = user.email
                    logger.info(f"📧 Telefon numarasından e-posta bulundu: {owner_email}")
    
    if not owner_email:
        return "Randevunuzu değiştirmek için e-posta adresinize ihtiyacım var. Lütfen e-posta adresinizi paylaşır mısınız?"
    
    logger.info(f"🔄 modify_appointment: email={owner_email}, current={current_date} {current_time}, new={new_date} {new_time}, event_id={specific_event_id}")

    # Senaryo 2: Belirli bir event_id ile direkt güncelleme
    if specific_event_id:
        if not new_date or not new_time:
            return "Randevuyu değiştirmek için yeni tarih ve saat bilgisine ihtiyacım var."
        
        logger.info(f"🎯 Belirli event ID ile güncelleme: {specific_event_id}")
        return await _update_single_appointment(
            clinic=clinic,
            event_id=specific_event_id,
            owner_email=owner_email,
            new_date=new_date,
            new_time=new_time
        )
    
    # Senaryo 1: Orijinal randevuyu bul
    if not current_date:
        return "Hangi randevunuzu değiştirmek istediğinizi belirtmelisiniz. Lütfen randevunuzun tarihini (ve varsa saatini) söyler misiniz?"
    
    if not new_date or not new_time:
        return "Randevunuzu hangi tarihe ve saate almak istersiniz?"
    
    # Orijinal randevuları ara
    # NOT: current_time None olabilir, o zaman sadece tarihe göre arar
    events_to_modify = await svc.find_future_events(
        clinic=clinic, 
        user_email=owner_email, 
        target_date=current_date, 
        target_time=current_time if current_time else None
    )
    
    if not events_to_modify:
        date_time_str = f"{current_date} {current_time}" if current_time else current_date
        return f"Belirttiğiniz tarihte ({date_time_str}) size ait bir randevu bulunamadı. Randevularınızı listelememi ister misiniz?"
    
    if len(events_to_modify) > 1:
        # Birden fazla randevu bulundu - LISTE DÖNDÜR
        logger.info(f"🔢 Birden fazla randevu bulundu: {len(events_to_modify)}")
        
        # Agent'a yapılandırılmış bilgi döndür
        options_text = "Bu kriterlere uyan birden fazla randevu buldum:\n"
        for idx, event in enumerate(events_to_modify, 1):
            event_time = format_datetime_for_speech(event['start'].get('dateTime'))
            options_text += f"{idx}. {event.get('summary', 'Randevu')} - {event_time} (ID: {event['id']})\n"
        
        options_text += "\nHangisini değiştirmek istersiniz? Numara veya randevu detayı söyleyebilirsiniz."
        return options_text
    
    # Tek randevu bulundu - Direkt değiştir
    event_to_modify = events_to_modify[0]
    event_id = event_to_modify.get('id')
    
    logger.info(f"✅ Tek randevu bulundu, güncelleniyor: {event_id}")
    return await _update_single_appointment(
        clinic=clinic,
        event_id=event_id,
        owner_email=owner_email,
        new_date=new_date,
        new_time=new_time
    )


async def _update_single_appointment(
    clinic: ClinicCtx,
    event_id: str,
    owner_email: str,
    new_date: str,
    new_time: str
) -> str:
    """
    Tek bir randevuyu günceller (internal helper function)
    """
    logger.info(f"🔄 _update_single_appointment: event_id={event_id}, new={new_date} {new_time}")
    
    # Event'i Google Calendar'dan al
    try:
        # Event bilgilerini al
        all_events = await svc.find_future_events(clinic=clinic, user_email=owner_email)
        event_to_modify = None
        for evt in all_events:
            if evt.get('id') == event_id:
                event_to_modify = evt
                break
        
        if not event_to_modify:
            logger.error(f"❌ Event bulunamadı: {event_id}")
            return "Üzgünüm, belirtilen randevu bulunamadı. Lütfen tekrar deneyin."
        
        event_summary = event_to_modify.get('summary', 'Randevunuz')
        old_start_dt = datetime.datetime.fromisoformat(event_to_modify['start']['dateTime'])
        old_end_dt = datetime.datetime.fromisoformat(event_to_modify['end']['dateTime'])
        duration = old_end_dt - old_start_dt
        
        # Yeni zaman dilimini hesapla
        import pytz
        tz = pytz.timezone(clinic.timezone)
        new_start_dt = datetime.datetime.fromisoformat(f"{new_date}T{new_time}")
        if new_start_dt.tzinfo is None:
            new_start_dt = tz.localize(new_start_dt)
        new_end_dt = new_start_dt + duration

        # Yeni zamanın müsaitliğini kontrol et
        if not await svc.check_availability(clinic=clinic, start=new_start_dt, end=new_end_dt, verbose=True):
            logger.info(f"❌ Yeni zaman dolu, alternatif slot aranıyor...")
            
            # Alternatif slot bul
            alternative = await svc.find_next_available_slot(
                clinic=clinic, 
                start=new_start_dt, 
                duration_minutes=int(duration.total_seconds() / 60)
            )
            
            if alternative:
                alt_start, alt_end = alternative
                human_alt_time = format_datetime_for_speech(alt_start.isoformat())
                return (f"Üzgünüm, istediğiniz yeni zaman ({new_date} {new_time}) dolu. "
                       f"Ancak {human_alt_time} uygun. Bu saat uyar mı?")
            else:
                return f"Üzgünüm, istediğiniz yeni zaman ({new_date} {new_time}) dolu ve yakın zamanda uygun slot bulunamadı. Lütfen başka bir zaman deneyin."

        # Google Calendar'da randevuyu güncelle
        logger.info(f"✅ Yeni zaman müsait, randevu güncelleniyor...")
        updated_event = await calendar_client.update_calendar_event(clinic, event_id, new_start_dt, new_end_dt)
        
        if not updated_event:
            logger.error(f"❌ Google Calendar güncelleme başarısız!")
            return "Randevu güncellenirken bir hata oluştu. Lütfen daha sonra tekrar deneyin."

        # Veritabanındaki randevuyu güncelle
        try:
            async with database.SessionLocal() as db:
                from sqlalchemy.future import select
                
                # Randevuyu bul
                appointment_stmt = select(database.Appointment).where(
                    database.Appointment.google_calendar_event_id == event_id,
                    database.Appointment.clinic_id == int(clinic.id)
                )
                appointment_result = await db.execute(appointment_stmt)
                appointment = appointment_result.unique().scalar_one_or_none()
                
                if appointment:
                    # Eski slotu cache'e ekle (artık müsait)
                    old_slot_time = old_start_dt.strftime("%H:%M")
                    old_day_iso = old_start_dt.strftime("%Y-%m-%d")
                    add_slot(str(clinic.id), old_day_iso, old_slot_time)
                    
                    # Yeni slotu cache'den çıkar (artık dolu)
                    new_slot_time = new_start_dt.strftime("%H:%M")
                    new_day_iso = new_start_dt.strftime("%Y-%m-%d")
                    drop_slot(str(clinic.id), new_day_iso, new_slot_time)
                    
                    # Randevuyu güncelle
                    appointment.start_time = new_start_dt
                    appointment.end_time = new_end_dt
                    await db.commit()
                    logger.info(f"✅ Randevu veritabanında güncellendi: {appointment.id}")
                else:
                    logger.warning(f"⚠️ Google Calendar randevusu güncellendi ama yerel DB'de bulunamadı: {event_id}")
        except Exception as db_error:
            logger.error(f"❌ Veritabanı güncelleme hatası: {db_error}", exc_info=True)
            # Google Calendar güncellemesi başarılı olduğu için devam et

        # Kullanıcıya bildirim gönder (SMS ve E-posta)
        try:
            human_new_time = format_datetime_for_speech(new_start_dt.isoformat())
            
            # SMS gönder
            from notifications import sms_to_owner
            sms_body = (f"Randevunuz güncellendi! '{event_summary}' randevunuz "
                       f"{human_new_time} olarak değiştirildi. VetiAsistan")
            await sms_to_owner(owner_email, sms_body, int(clinic.id))
            logger.info(f"📱 SMS bildirimi gönderildi")
            
            # E-posta gönder (direkt await ile)
            from email_utils import send_appointment_email
            try:
                await send_appointment_email(
                    clinic=clinic,
                    recipient_email=owner_email,
                    summary=f"Güncellendi: {event_summary}",
                    start_time_str=human_new_time,
                    event_link=updated_event.get("htmlLink", "")
                )
                logger.info(f"📧 E-posta bildirimi gönderildi")
            except Exception as email_error:
                logger.error(f"❌ E-posta gönderme hatası: {email_error}", exc_info=True)
                # E-posta hatası ana işlemi etkilemesin ama log'a yazalım
        except Exception as notif_error:
            logger.error(f"⚠️ Bildirim gönderme hatası: {notif_error}", exc_info=True)
            # Bildirim hatası ana işlemi etkilemesin

        # Başarı mesajı döndür
        return f"Harika! '{event_summary}' randevunuz başarıyla {human_new_time} olarak güncellendi. Onay SMS'i ve e-postası gönderildi."
        
    except Exception as e:
        logger.error(f"❌ Randevu güncelleme genel hatası: {e}", exc_info=True)
        return f"Randevu güncellenirken bir hata oluştu: {str(e)}"