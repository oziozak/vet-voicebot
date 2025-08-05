import pytest
from pytest_mock import mocker
from unittest.mock import ANY, MagicMock
from agent import list_appointments, create_appointment, confirm_cancellation, modify_appointment, query_price
from database import User, Pet

# Test fonksiyonlarımızın async çalışabilmesi için @pytest.mark.asyncio kullanıyoruz
@pytest.mark.asyncio
async def test_list_appointments_success(mocker):
    """
    list_appointments aracının, randevular bulunduğunda başarılı bir şekilde
    metin döndürdüğünü test eder.
    """

    # 1. HAZIRLIK (Arrange): Sahte verilerimizi ve "taklit" objemizi hazırlıyoruz.
    fake_email = "test@example.com"

    # Google Calendar'dan gelmiş gibi davranacak sahte randevu verisi
    fake_events_from_google = [
        {'summary': 'Pamuk - Kontrol Randevusu', 'start': {'dateTime': '2025-08-10T10:00:00+03:00'}},
        {'summary': 'Fıstık - Aşı Randevusu', 'start': {'dateTime': '2025-08-11T14:30:00+03:00'}},
    ]

    # MOCKING: agent.py dosyasının içindeki 'find_future_events' fonksiyonunu taklit et.
    # Bu fonksiyon çağrıldığında, gerçekten Google'a gitmek yerine bizim sahte listemizi döndürsün.
    mock_find_events = mocker.patch('agent.find_future_events', return_value=fake_events_from_google)

    # 2. EYLEM (Act): Test etmek istediğimiz asıl fonksiyonu çağırıyoruz.
    # Not: LangChain'in @tool'larını test ederken .coroutine() ile çağırmak gerekir.
    result_text = await list_appointments.coroutine(owner_email=fake_email)

    # 3. DOĞRULAMA (Assert): Sonuçların beklediğimiz gibi olup olmadığını kontrol ediyoruz.

    # Taklit ettiğimiz fonksiyonun doğru parametrelerle çağrıldığından emin ol
    mock_find_events.assert_called_once_with(user_email=fake_email)

    # Dönen metnin içinde sahte randevu başlıklarının geçtiğinden emin ol
    assert "Pamuk - Kontrol Randevusu" in result_text
    assert "Fıstık - Aşı Randevusu" in result_text
    assert "bulunamadı" not in result_text  # "Randevu bulunamadı" demediğinden emin ol


@pytest.mark.asyncio
async def test_list_appointments_no_events_found(mocker):
    """
    list_appointments aracının, hiç randevu bulunamadığında doğru mesajı
    döndürdüğünü test eder.
    """
    # 1. HAZIRLIK: Bu sefer, Google'dan boş bir liste dönmüş gibi davranacağız.
    fake_email = "kimse@example.com"
    mock_find_events = mocker.patch('agent.find_future_events', return_value=[])

    # 2. EYLEM: Fonksiyonu çağır
    result_text = await list_appointments.coroutine(owner_email=fake_email)

    # 3. DOĞRULAMA: Dönen metnin "bulunamadı" mesajı içerdiğinden emin ol
    assert "bulunamadı" in result_text
    mock_find_events.assert_called_once_with(user_email=fake_email)


@pytest.mark.asyncio
async def test_create_appointment_success(mocker):
    """
    create_appointment aracının, yeni bir kullanıcı için randevu oluşturma akışını
    başarıyla tamamladığını test eder.
    """
    # 1. HAZIRLIK: Gerekli tüm sahte verileri ve mock'ları hazırlıyoruz.
    fake_user = User(id=1, full_name="Ali Veli", email="ali@veli.com", phone_number="+905345629972")
    fake_pet = Pet(id=1, pet_name="Karabaş", owner=fake_user)

    # Test için kullanılacak randevu detayları
    appointment_details = {
        "appointment_date": "2025-08-15",
        "appointment_time": "14:00",
        "owner_email": fake_user.email
    }

    # Taklit edilecek fonksiyonları ve onların sahte dönüş değerlerini belirliyoruz.
    mocker.patch('agent.database.find_or_create_user', return_value=fake_user)
    mocker.patch('agent.database.find_or_create_pet', return_value=fake_pet)

    # --- DEĞİŞİKLİK BURADA ---
    # Mock'un dönüş değerine, kodun ihtiyaç duyduğu 'appointment_date' ve 'appointment_time'ı ekliyoruz.
    mocker.patch('agent.handle_appointment_request',
                 return_value={"status": "success", "details": appointment_details})
    # --- DEĞİŞİKLİK SONU ---

    mock_send_sms = mocker.patch('agent.send_sms')  # SMS gönderimini taklit et

    # 2. EYLEM: create_appointment aracını test verileriyle çağırıyoruz.
    result_text = await create_appointment.coroutine(
        owner_name="Ali Veli",
        owner_email="ali@veli.com",
        pet_name="Karabaş",
        appointment_date="2025-08-15",
        appointment_time="14:00",
        service="muayene"
    )

    # 3. DOĞRULAMA: Beklenen sonuçları kontrol ediyoruz.
    assert "Randevu başarıyla oluşturuldu" in result_text

    mock_send_sms.assert_called_once()

    sent_args, sent_kwargs = mock_send_sms.call_args
    assert sent_kwargs.get("to_number") == "+905345629972"
    # SMS metninin doğru oluşturulduğunu da kontrol edebiliriz
    assert "15 Ağustos Cuma, saat 14:00" in sent_kwargs.get("body")


@pytest.mark.asyncio
async def test_confirm_cancellation_success(mocker):
    """
    confirm_cancellation aracının, bir randevuyu başarıyla iptal edip
    doğru SMS'i göndermeye çalıştığını test eder.
    """
    # 1. HAZIRLIK: Sahte verilerimizi ve taklit edilecek fonksiyonları hazırlıyoruz.
    fake_event_id = "test_event_12345"
    fake_email = "iptal@example.com"
    fake_user = User(id=2, full_name="Ayşe Yılmaz", email=fake_email, phone_number="+905557891234")

    # get_event_details'in döndüreceği sahte Google Calendar etkinliği
    fake_event_from_google = {
        'id': fake_event_id,
        'summary': 'Leo - Tırnak Kesimi',
        'description': f'Sahip: Ayşe Yılmaz ({fake_email})',
        'start': {'dateTime': '2025-08-20T16:00:00+03:00'}
    }

    # Dış servisleri ve veritabanı fonksiyonlarını taklit ediyoruz (mocking)
    mocker.patch('agent.get_event_details', return_value=fake_event_from_google)
    mock_delete_event = mocker.patch('agent.delete_calendar_event',
                                     return_value=True)  # Silme işleminin başarılı olduğunu varsay
    mocker.patch('agent.database.find_user_by_email_for_sms', return_value=fake_user)
    mock_send_sms = mocker.patch('agent.send_sms')  # SMS gönderimini taklit et

    # 2. EYLEM: confirm_cancellation aracını çağırıyoruz.
    result_text = await confirm_cancellation.coroutine(
        event_id=fake_event_id,
        reason="evet, lütfen iptal edin"  # reason parametresi şu an kullanılmıyor ama yine de gönderelim
    )

    # 3. DOĞRULAMA: Beklenen sonuçları kontrol ediyoruz.
    assert "Randevunuz takvimden başarıyla silinmiştir" in result_text

    # Google Calendar'dan doğru etkinliğin silinmeye çalışıldığından emin ol
    mock_delete_event.assert_called_once_with(fake_event_id)

    # SMS gönderme fonksiyonunun çağrıldığından emin ol
    mock_send_sms.assert_called_once()

    # SMS'in doğru numaraya ve doğru içerikle gönderildiğini kontrol et
    sent_args, sent_kwargs = mock_send_sms.call_args
    assert sent_kwargs.get("to_number") == "+905557891234"
    sms_body = sent_kwargs.get("body", "")
    assert "Ayşe Yılmaz" in sms_body
    assert "Leo - Tırnak Kesimi" in sms_body
    assert "iptal edilmiştir" in sms_body


@pytest.mark.asyncio
async def test_modify_appointment_success(mocker):
    """
    modify_appointment aracının, mevcut bir randevuyu başarıyla güncellediğini,
    doğru fonksiyonları çağırdığını ve bildirim gönderdiğini test eder.
    """
    # 1. HAZIRLIK: Gerekli tüm sahte verileri ve mock'ları hazırlıyoruz.
    fake_email = "degistir@example.com"
    fake_event_id = "event_to_modify_123"
    fake_user = User(id=3, full_name="Zeynep Kaya", email=fake_email, phone_number="+905551112233")

    # Değiştirilecek olan eski randevunun sahte verisi
    fake_event_to_modify = {
        'id': fake_event_id,
        'summary': 'Gölge - Yıllık Kontrol',
        'description': f'Sahip: Zeynep Kaya ({fake_email})',
        'start': {'dateTime': '2025-08-25T11:00:00+03:00'},
        'end': {'dateTime': '2025-08-25T11:30:00+03:00'}
    }

    # Dış servisleri ve veritabanını taklit ediyoruz
    mocker.patch('agent.find_future_events', return_value=[fake_event_to_modify])
    mocker.patch('agent.check_availability', return_value=True)  # Yeni zamanın müsait olduğunu varsay
    mock_update_event = mocker.patch('agent.update_calendar_event', return_value={'htmlLink': 'fake_link'})
    mocker.patch('agent.database.find_user_by_email_for_sms', return_value=fake_user)
    mock_send_sms = mocker.patch('agent.send_sms')

    # 2. EYLEM: Aracı çağırıyoruz
    result_text = await modify_appointment.coroutine(
        owner_email=fake_email,
        current_date="2025-08-25",
        current_time="11:00",
        new_date="2025-08-26",
        new_time="16:00"
    )

    # 3. DOĞRULAMA: Beklentilerimizi kontrol ediyoruz
    assert "Harika! Randevunuz başarıyla 2025-08-26 tarihi, saat 16:00 olarak güncellendi." in result_text

    # Google Calendar'da doğru etkinliğin güncellendiğinden emin ol
    mock_update_event.assert_called_once()

    # SMS gönderiminin doğru numara ile yapıldığından emin ol
    mock_send_sms.assert_called_once()
    sent_args, sent_kwargs = mock_send_sms.call_args
    assert sent_kwargs.get("to_number") == "+905551112233"
    assert "tarihine güncellenmiştir" in sent_kwargs.get("body")


@pytest.mark.asyncio
async def test_query_price_success(mocker):
    """
    query_price aracının, bir sorgu için doğru hayvanı ve hizmeti tespit edip
    veritabanından doğru fiyatı sorguladığını test eder.
    """
    # 1. HAZIRLIK: Veritabanından dönecek sahte verileri hazırlıyoruz.
    fake_services = ["Muayene", "Kısırlaştırma Operasyonu", "Karma Aşı"]
    fake_price = "750 TL"

    mock_analysis_result = MagicMock()
    mock_analysis_result.analysis_results[0].get_stem.return_value = 'köpek'

    mock_zemberek = mocker.patch('agent.zemberek_morphology')
    mock_zemberek.analyze_sentence.return_value = [mock_analysis_result]

    # Veritabanı fonksiyonlarını taklit ediyoruz
    mocker.patch('agent.database.get_all_service_names', return_value=fake_services)
    mock_get_price = mocker.patch('agent.database.get_service_price', return_value=fake_price)
    mocker.patch('agent.process.extractOne', return_value=('Karma Aşı', 90))

    # 2. EYLEM: Aracı çağırıyoruz
    result_text = await query_price.coroutine(user_query="Köpekler için karma aşı ne kadar acaba?")

    # 3. DOĞRULAMA: Beklentilerimizi kontrol ediyoruz
    # Veritabanından doğru fiyatın sorgulandığından emin ol
    # mocker.ANY, db session objesini önemsemediğimizi belirtir.
    mock_get_price.assert_called_once_with(mocker.ANY, 'Karma Aşı', 'price_for_dogs')

    # Sonucun dönen sahte fiyatı içerdiğinden emin ol
    assert fake_price in result_text
    assert "Karma Aşı" in result_text
    assert "köpek" in result_text