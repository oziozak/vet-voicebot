# tests/test_book_appointment_natural.py
from datetime import datetime
import pytest

import pytest
from unittest.mock import ANY  # ANY, mock'larda bazı parametreleri önemsemediğimizi belirtir
from tools.appointments import create_appointment
from database import User, Pet # Mock'lar için sahte nesneler


# --- natural_datetime RELATIVE_BASE freeze ---
try:
    import natural_datetime as nd
except Exception:
    import tools.natural_datetime as nd  # projede tools/ altında ise

IST_BASE = datetime(2025, 8, 18, 15, 0)  # konuşma anı: 2025-08-18 15:00
@pytest.fixture(autouse=True)
def freeze_now_base(monkeypatch):
    monkeypatch.setattr(nd, "_now_base", lambda _=None: IST_BASE)
    yield

# --- appointments modülünü esnekçe yükle ---
def _load_appointments():
    import importlib, importlib.util, sys
    from pathlib import Path

    # 1) Paket import denemeleri (sırayla)
    candidates = [
        "appointments",
        "tools.appointments",
        "src.appointments",
        "app",  # bazı projelerde create_appointment burada olabilir
    ]
    for modname in candidates:
        try:
            mod = importlib.import_module(modname)
            # create_appointment gerçekten var mı?
            if getattr(mod, "create_appointment", None):
                return mod
        except Exception:
            pass

    # 2) Dosyadan yükleme: birkaç olası yol
    here = Path(__file__).resolve()
    roots_to_try = [
        here.parents[1],         # proje kökü (…/tests/..)
        here.parents[2] if len(here.parents) > 2 else here.parents[1],
        here.parents[0],         # bazen tests/ başka bir alt klasörde olur
    ]
    file_candidates = [
        "appointments.py",
        "tools/appointments.py",
        "src/appointments.py",
        "app.py",  # fallback: create_appointment app.py içinde olabilir
    ]
    for root in roots_to_try:
        for rel in file_candidates:
            cand = (root / rel).resolve()
            if cand.exists():
                spec = importlib.util.spec_from_file_location("appointments", cand)
                mod = importlib.util.module_from_spec(spec)
                assert spec and spec.loader
                spec.loader.exec_module(mod)  # type: ignore
                sys.modules["appointments"] = mod
                # app.py’den yüklendiyse de create_appointment var mı bak
                if getattr(mod, "create_appointment", None):
                    return mod

    raise ImportError("appointments modülü bulunamadı (paket + dosya konumları denendi).")

def test_schema_coerces_natural_datetime():
    # schema seviyesi: ISO'ya çevriliyor mu?
    from tools.tool_schemas import AppointmentCreateInput
    payload = AppointmentCreateInput(
        appointment_date="yarın",               # → 2025-08-19
        appointment_time="öğleden sonra 3",     # → 15:00
        pet_name="Pamuk",
        service="Muayene",
        owner_email="test@example.com",
    )
    assert payload.appointment_date == "2025-08-19"
    assert payload.appointment_time == "15:00"


@pytest.mark.asyncio
# Gerekli mock'ları oluşturmak için 'mocker' fixture'ını kullanıyoruz
async def test_create_appointment_with_natural_language(mocker):
    """
    Entegrasyon Testi: create_appointment aracının, doğal dil tarih/saat
    ifadelerini doğru bir şekilde ISO formatına çevirip, doğru servisleri
    bu temizlenmiş veriyle çağırdığını ve kullanıcıya doğru mesajı
    döndürdüğünü doğrular.
    """
    # 1. HAZIRLIK (Arrange): Dış bağımlılıkları taklit et (mock)

    # Veritabanından dönecek sahte nesneler
    fake_user = User(id=1, full_name="Test User", email="owner@example.com")
    fake_pet = Pet(id=1, pet_name="Misket", owner=fake_user)

    # Taklit edilecek veritabanı ve servis fonksiyonları
    mocker.patch('tools.appointments.database.find_or_create_user', return_value=fake_user)
    mocker.patch('tools.appointments.database.find_or_create_pet', return_value=fake_pet)

    # EN ÖNEMLİ MOCK: Takvim servisine doğru, temizlenmiş veriyle gidildiğini
    # test edeceğimiz fonksiyonu taklit ediyoruz.
    mock_handle_appointment = mocker.patch(
        'tools.appointments.svc.handle_appointment_request',
        return_value={"status": "success"}  # Başarılı bir sonuç döndüğünü varsay
    )

    # 2. EYLEM (Act): Test edilecek aracı çağır

    # LangChain aracını çağırmanın doğru yolu .ainvoke() metodudur
    # ve argüman olarak bir SÖZLÜK (dict) alır.
    result_message = await create_appointment.ainvoke({
        "appointment_date": "yarın",
        "appointment_time": "14.30",
        "pet_name": "Misket",
        "service": "Aşı",
        "owner_email": "owner@example.com",
    })

    # 3. DOĞRULAMA (Assert): Beklenen sonuçları kontrol et

    # A) Kullanıcıya doğru mesaj döndü mü?
    assert "Randevu başarıyla oluşturuldu" in result_message

    # B) Takvim servisi DOĞRU ve DÖNÜŞTÜRÜLMÜŞ verilerle çağrıldı mı?
    # Bu, "yarın" ve "14.30" ifadelerinin doğru çevrildiğini kanıtlar.
    mock_handle_appointment.assert_called_once()  # Sadece bir kez çağrıldığını doğrula

    # Fonksiyonun hangi argümanlarla çağrıldığını al
    call_args = mock_handle_appointment.call_args[1]  # kwargs

    # Çağrılan argümanlar içindeki 'details' sözlüğünü kontrol et
    assert call_args['details']['appointment_date'] == "2025-08-19"  # "yarın" -> 19'u oldu mu?
    assert call_args['details']['appointment_time'] == "14:30"  # "14.30" -> 14:30 oldu mu?
