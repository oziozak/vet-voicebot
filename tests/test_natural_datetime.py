# tests/test_natural_datetime.py

import pytest
from datetime import datetime, timezone, timedelta

from tools.natural_datetime import coerce_date_tr, coerce_time_tr, coerce_datetime_tr

# Test için sabit bir "şimdi" zamanı tanımlıyoruz
BASE = datetime(2025, 8, 18, 15, 0, tzinfo=timezone.utc)

@pytest.mark.parametrize("text,expected", [
    ("14.30", "14:30"),
    ("14 30", "14:30"),
    ("iki buçuk", "02:30"),
    ("akşam 8", "20:00"),
    ("öğleden sonra 3", "15:00"),
    # Düzeltme: Base time'a göre beklenen sonucu ekliyoruz
    ("3 saat sonra", "18:00"),
    ("saat 11", "11:00"),
    ("17:05", "17:05"),
])
def test_coerce_time_tr(text, expected):
    out = coerce_time_tr(text, base_dt=BASE)
    assert out == expected

@pytest.mark.parametrize("text,expected", [
    ("bugün", "2025-08-18"),
    ("yarın", "2025-08-19"),
    ("3 gün sonra", "2025-08-21"),
    # Düzeltme: 17 Ağustos 2025 geçtiği için 2026'yı bekleriz
    ("17 ağustos", "2026-08-17"),
    # Düzeltme: Base (Pazartesi) gününe göre bir sonraki Salı'yı bekleriz
    ("haftaya salı", "2025-08-26"),
    ("salı", "2025-08-19"), # En yakın gelecek salı
])
def test_coerce_date_tr(text, expected):
    out = coerce_date_tr(text, base_dt=BASE)
    assert out == expected

def test_coerce_datetime_tr_mixed():
    d, t = coerce_datetime_tr("20 ağustos saat 14.30", base_dt=BASE)
    assert d == "2025-08-20"
    assert t == "14:30"

def test_coerce_datetime_tr_fallback():
    # dateparser'ın olmadığı senaryoyu simüle etmek zor ama
    # fallback'in çalıştığını kontrol edebiliriz
    d, t = coerce_datetime_tr("yarın akşam 8", base_dt=BASE)
    assert d == "2025-08-19"
    assert t == "20:00"