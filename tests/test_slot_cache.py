# tests/test_slot_cache.py
import pytest
from datetime import datetime
from unittest.mock import MagicMock

# Test edilecek modüller ve fonksiyonlar
# Bu import yolları kendi projenizin yapısına göre farklılık gösterebilir
import slot_cache
import appointment_service
from settings import settings


# --- Test Kurulumu (Setup) ---

@pytest.fixture(autouse=True)
def clear_cache_before_each_test():
    """Her testten önce in-memory cache'i temizleyerek testlerin birbirini etkilemesini önler."""
    slot_cache.SLOT_CACHE.clear()
    yield  # Testin çalışmasına izin ver


@pytest.fixture
def mock_settings(monkeypatch):
    """Testler için settings objesindeki değerleri geçici olarak değiştirir."""
    monkeypatch.setattr(settings, "WORKING_HOURS_START", 9)
    # Testleri hızlandırmak için kısa bir çalışma aralığı belirliyoruz
    monkeypatch.setattr(settings, "WORKING_HOURS_END", 12)
    monkeypatch.setattr(settings, "DEFAULT_APPOINTMENT_DURATION_MINUTES", 30)
    monkeypatch.setattr(settings, "SLOT_CACHE_ENABLED", True)


# --- Test Senaryoları ---

@pytest.mark.asyncio
async def test_refresh_slots_populates_cache_correctly(mocker, mock_settings):
    """
    `refresh_available_slots_for_day` fonksiyonunun, dolu saatleri çıkarıp
    sadece müsait olanları doğru bir şekilde cache'e yazdığını test eder.
    """
    # 1. HAZIRLIK (Arrange): Google'dan saat 10:00 ve 11:30'da randevu döndüğünü simüle et
    test_day = "2025-08-22"
    booked_events = [
        {'start': {'dateTime': '2025-08-22T10:00:00+03:00'}},
        {'start': {'dateTime': '2025-08-22T11:30:00+03:00'}},
    ]
    # Gerçek Google API çağrısını taklit et (mock)
    mocker.patch('appointment_service.find_future_events', return_value=booked_events)

    # 2. EYLEM (Act): Cache'i doldurma fonksiyonunu çalıştır
    await appointment_service.refresh_available_slots_for_day(target_day=test_day)

    # 3. DOĞRULAMA (Assert): Cache'in içeriğini kontrol et
    cached_slots = slot_cache.get_cached_slots(test_day)

    assert cached_slots is not None
    # Beklenen müsait slotlar (9:00-12:00 arası, 30dk aralıklarla, 10:00 ve 11:30 hariç)
    expected_slots = ["09:00", "09:30", "10:30", "11:00"]
    assert cached_slots == expected_slots
    assert "10:00" not in cached_slots
    assert "11:30" not in cached_slots


@pytest.mark.asyncio
async def test_check_availability_uses_cache_when_hit(mocker, mock_settings):
    """
    `check_availability` fonksiyonunun, cache'de veri varken Google API'ye
    gitmeden, doğrudan cache'i kullandığını test eder.
    """
    # 1. HAZIRLIK: Cache'i manuel olarak doldur ve API çağrısını izle
    test_day = "2025-08-22"
    available_slots = ["09:00", "10:30"]
    slot_cache.set_cached_slots(test_day, available_slots)

    # Gerçek Google API çağrısı yapacak fonksiyonu "gözetle" (spy)
    spy_google_call = mocker.spy(appointment_service, "_list_events_async")

    # 2. EYLEM & DOĞRULAMA
    # Cache'de olan bir slotu kontrol et -> Müsait dönmeli
    is_available = await appointment_service.check_availability(
        start=datetime(2025, 8, 22, 9, 0),
        end=datetime(2025, 8, 22, 9, 30)
    )
    assert is_available is True

    # Cache'de olmayan bir slotu kontrol et -> Müsait değil dönmeli
    is_not_available = await appointment_service.check_availability(
        start=datetime(2025, 8, 22, 11, 0),
        end=datetime(2025, 8, 22, 11, 30)
    )
    assert is_not_available is False

    # En önemlisi: Google API'sinin hiç çağrılmadığını doğrula
    spy_google_call.assert_not_called()


@pytest.mark.asyncio
async def test_check_availability_falls_back_on_cache_miss(mocker, mock_settings):
    """
    `check_availability` fonksiyonunun, cache'de veri yokken (cache miss)
    Google API'ye sormaya geri döndüğünü test eder.
    """
    # 1. HAZIRLIK: Cache'in boş olduğundan emin ol ve API çağrısını taklit et
    test_day = "2025-08-22"
    # Google API'nin bu slot için "boş" (müsait) cevabı verdiğini simüle et
    mock_google_call = mocker.patch('appointment_service._list_events_async', return_value={'items': []})

    # 2. EYLEM: Müsait olması beklenen bir slotu kontrol et
    is_available = await appointment_service.check_availability(
        start=datetime(2025, 8, 22, 14, 0),
        end=datetime(2025, 8, 22, 14, 30)
    )

    # 3. DOĞRULAMA
    assert is_available is True
    # Google API'sinin çağrıldığını doğrula
    mock_google_call.assert_called_once()


def test_drop_slot_removes_from_cache(mock_settings):
    """
    `drop_slot` fonksiyonunun, bir randevu oluşturulduktan sonra ilgili slotu
    cache'den doğru bir şekilde kaldırdığını test eder.
    """
    # 1. HAZIRLIK: Cache'i doldur
    test_day = "2025-08-22"
    initial_slots = ["14:00", "14:30", "15:00"]
    slot_cache.set_cached_slots(test_day, initial_slots)

    # Kontrol: Slotun başlangıçta cache'de olduğundan emin ol
    assert "14:30" in slot_cache.get_cached_slots(test_day)

    # 2. EYLEM: 14:30 slotunu cache'den düşür
    slot_cache.drop_slot(day=test_day, hhmm="14:30")

    # 3. DOĞRULAMA: Slotun artık cache'de olmadığını kontrol et
    final_slots = slot_cache.get_cached_slots(test_day)
    assert "14:30" not in final_slots
    assert "14:00" in final_slots  # Diğer slotlar hala yerinde mi?