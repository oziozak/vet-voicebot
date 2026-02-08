# natural_datetime.py
# -*- coding: utf-8 -*-
"""
Türkçe doğal dil tarih/saat ifadelerini ISO formatına dönüştürür.
- Önce hafif normalizasyon (nokta->iki nokta, buçuk/çeyrek, öğlen/akşam vb.)
- Sonra dateparser varsa onunla parse
- Yoksa kural tabanlı sade fallback

Kamu API (stabil):
    coerce_date_tr(s: str, base_dt: datetime | None = None) -> str | None      # 'YYYY-MM-DD'
    coerce_time_tr(s: str, base_dt: datetime | None = None) -> str | None      # 'HH:MM'
    coerce_datetime_tr(s: str, base_dt: datetime | None = None) -> tuple[str | None, str | None]

Notlar:
- base_dt verilmezse Europe/Istanbul TZ'de "şimdi" kabul edilir.
- Ambiguity durumunda en yakın 30 dk slotuna yuvarlar.
- Gecelik saatler (00:00-04:59) için "gece" kelimesi yoksa aynı gün kabul edilir; "gece" varsa gerekirse +1 gün uygulanır.
"""

from __future__ import annotations
import re
from datetime import datetime, timedelta, date, time as dtime
from typing import Optional, Tuple

try:  # opsiyonel
    import dateparser  # type: ignore
except Exception:  # pragma: no cover
    dateparser = None  # type: ignore

try:
    from zoneinfo import ZoneInfo
except Exception:  # Python<3.9
    ZoneInfo = None  # type: ignore

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul") if ZoneInfo else None

MONTHS_TR = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4,
    "mayıs": 5, "mayis": 5, "haziran": 6, "temmuz": 7,
    "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9,
    "ekim": 10, "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12,
}

PM_TOKENS = ["akşam", "aksam", "öğleden sonra", "ogleden sonra", "pm", "akşamüstü", "aksamustu"]
AM_TOKENS = ["sabah", "öğleden önce", "ogleden once", "am", "öğlen", "oglen"]
NIGHT_TOKENS = ["gece"]

# --- yardımcılar ---

def _now_base(base_dt: Optional[datetime] = None) -> datetime:
    if base_dt is not None:
        return base_dt
    
    # Önce clinic context'ten timezone bilgisini almayı dene
    try:
        from context import clinic_context
        clinic = clinic_context.get()
        if clinic and hasattr(clinic, 'timezone'):
            try:
                tz = ZoneInfo(clinic.timezone) if ZoneInfo else None
                if tz:
                    return datetime.now(tz=tz)
            except:
                pass
    except:
        pass
    
    # Fallback: Istanbul TZ veya local time
    now = datetime.now(tz=ISTANBUL_TZ) if ISTANBUL_TZ else datetime.now()
    return now

_def_replacements = {
    "’": "'",
    "`": "'",
}

_typos = {
    "ogleden": "öğleden",
    "aksam": "akşam",
    "oglen": "öğlen",
    "once": "önce",
    "ustu": "üstü",
    "cumaertesi": "cumartesi",  # nadir typo örneği
}

_time_sep_pat = re.compile(r"\b(\d{1,2})[\.,\s](\d{2})\b")  # 14.30, 14 30, 14,30
_time_only_pat = re.compile(r"\b(\d{1,2})(?::(\d{1,2}))?\b")
_rel_hours_pat = re.compile(r"(\d{1,2})\s*saat\s*sonra")
_rel_mins_pat = re.compile(r"(\d{1,3})\s*(dk|dakika)\s*sonra")
_rel_days_pat = re.compile(r"(\d{1,2})\s*gün\s*sonra")

_half_tokens = ["buçuk", "bucuk"]
_quarter_past = ["çeyrek geçe", "ceyrek gece"]
_quarter_to = ["çeyrek kala", "ceyrek kala", "çeyrek var", "ceyrek var"]

_weekdays = [
    "pazartesi", "salı", "sali", "çarşamba", "carsamba", "perşembe", "persembe",
    "cuma", "cumartesi", "pazar",
]

NUM_WORDS = {
    "sıfır": 0, "sifir": 0,
    "bir": 1,
    "iki": 2,
    "üç": 3, "uc": 3,
    "dört": 4, "dort": 4,
    "beş": 5, "bes": 5,
    "altı": 6, "alti": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
    "on": 10,
    "on bir": 11, "onbir": 11,
    "on iki": 12, "oniki": 12,
}

def _words_to_numbers(s: str) -> str:
    # uzun eşleşmeleri öncele (ör. "on bir" before "on")
    """Metin içindeki sayısal kelimeleri (örn: 'iki') rakamlarla ('2') değiştirir."""
    # 'on bir' gibi daha uzun kelimelerin 'on' gibi daha kısa kelimelerden önce
    # değiştirilmesi için anahtarları uzunluklarına göre tersten sıralıyoruz.
    for word in sorted(NUM_WORDS.keys(), key=len, reverse=True):
        if word in s:
            s = s.replace(word, str(NUM_WORDS[word]))
    return s

def _basic_normalize(text: str) -> str:
    s = (text or "").strip().lower()
    for k, v in _def_replacements.items():
        s = s.replace(k, v)
    for k, v in _typos.items():
        s = s.replace(k, v)
    # "14.30" -> "14:30"; "14 30" -> "14:30"
    s = _time_sep_pat.sub(lambda m: f"{m.group(1)}:{m.group(2)}", s)
    return s

def _word_hour(s: str) -> Optional[int]:
    s = s.strip().lower()
    if "on iki" in s or "oniki" in s:
        return 12
    if "on bir" in s or "onbir" in s:
        return 11
    for w, v in NUM_WORDS.items():
        if re.search(rf"\b{w}\b", s):
            return v
    return None


def _apply_half_quarter(s: str) -> Optional[dtime]:
    # buçuk
    for token in _half_tokens:
        if token in s:
            m = _time_only_pat.search(s)
            h = int(m.group(1)) if m else _word_hour(s)
            if h is not None:
                return dtime(hour=h % 24, minute=30)

    # çeyrek geçe
    for token in _quarter_past:
        if token in s:
            m = _time_only_pat.search(s)
            h = int(m.group(1)) if m else _word_hour(s)
            if h is not None:
                return dtime(hour=h % 24, minute=15)

    # çeyrek kala / var => (h-1):45
    for token in _quarter_to:
        if token in s:
            m = _time_only_pat.search(s)
            h = int(m.group(1)) if m else _word_hour(s)
            if h is not None:
                h = (h - 1) % 24
                return dtime(hour=h, minute=45)

    return None



def _prefer_pm_if_tokens(h: int, s: str) -> int:
    if any(tok in s for tok in PM_TOKENS):
        if 1 <= h <= 11:
            return h + 12
    if any(tok in s for tok in AM_TOKENS):
        if h == 12:
            return 0
    return h


def _round_to_slot(minute: int, slot: int = 30) -> int:
    return int(round(minute / slot) * slot) % 60


# --- public API ---

def coerce_time_tr(s: str, base_dt: Optional[datetime] = None) -> Optional[str]:
    s0 = (s or "").strip()
    if not s0:
        return None

    s = _basic_normalize(s0)

    # ISO
    try:
        parsed = dtime.fromisoformat(s)
        return f"{parsed.hour:02d}:{parsed.minute:02d}"
    except Exception:
        pass

    base = _now_base(base_dt)

    # relative durations
    m = _rel_hours_pat.search(s)
    if m:
        dtm = (base + timedelta(hours=int(m.group(1)))).time()
        return f"{dtm.hour:02d}:{dtm.minute:02d}"
    m = _rel_mins_pat.search(s)
    if m:
        dtm = (base + timedelta(minutes=int(m.group(1)))).time()
        return f"{dtm.hour:02d}:{dtm.minute:02d}"

    # buçuk / çeyrek
    t = _apply_half_quarter(s)
    if t:
        h = _prefer_pm_if_tokens(t.hour, s)
        return f"{h:02d}:{t.minute:02d}"

    for cand in (s, s0):
        m = re.search(r"\b(\d{1,2})[:\.](\d{2})\b", cand)
        if m:
            h = int(m.group(1))
            mins = int(m.group(2))
            h = _prefer_pm_if_tokens(h, cand.lower())
            mins = _round_to_slot(mins, 5)
            return f"{h:02d}:{mins:02d}"

    # genel saat
    m = _time_only_pat.search(s)
    if m:
        h = int(m.group(1))
        mins = int(m.group(2)) if m.group(2) else 0
        h = _prefer_pm_if_tokens(h, s)
        mins = _round_to_slot(mins, 5)
        return f"{h:02d}:{mins:02d}"



    # dateparser fallback
    if dateparser:
        dp = dateparser.parse(
            s,
            languages=["tr"],
            settings={
                "TIMEZONE": "Europe/Istanbul",
                "RETURN_AS_TIMEZONE_AWARE": True,
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": _now_base(base_dt),
            },
        )
        if dp:
            return f"{dp.hour:02d}:{dp.minute:02d}"

    return None


def coerce_date_tr(s: str, base_dt: Optional[datetime] = None) -> Optional[str]:
    s0 = (s or "").strip()
    if not s0:
        return None
    # ISO ise bırak
    try:
        date.fromisoformat(s0)
        return s0
    except Exception:
        pass

    s = _basic_normalize(s0)

    # relative days: 3 gün sonra / yarın / bugün / öbür gün
    base = _now_base(base_dt)
    if "bugün" in s or "bugun" in s:
        d = base.date()
        return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"
    if "yarın" in s or "yarin" in s:
        d = (base + timedelta(days=1)).date()
        return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"
    if "öbür gün" in s or "obur gun" in s:
        d = (base + timedelta(days=2)).date()
        return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"

    m = _rel_days_pat.search(s)
    if m:
        d = (base + timedelta(days=int(m.group(1)))).date()
        return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"

    # 17 ağustos [2025]
    m = re.search(r"\b(\d{1,2})\s+([a-zçğıöşü]+)(?:\s+(\d{4}))?\b", s)
    if m:
        day = int(m.group(1))
        mon_name = m.group(2)
        year = int(m.group(3)) if m.group(3) else base.year
        mon = MONTHS_TR.get(mon_name)
        if mon:
            try:
                cand = date(year, mon, day)
            except Exception:
                return None
            # geçmişe düştüyse gelecek yıl
            if cand < base.date() and m.group(3) is None:
                cand = date(year + 1, mon, day)
            return f"{cand.year:04d}-{cand.month:02d}-{cand.day:02d}"

    # hafta günü + opsiyonel "haftaya"
    for idx, wd in enumerate(_weekdays):
        if wd in s:
            # base haftanın günü: Monday=0
            base_wd = (base.weekday())
            # TR dizinini normalize et: pazartesi=0 ... pazar=6
            # bizim listemizde de öyle (pazar=6)
            # ama Türkçe varyantları (sali, carsamba) zaten normalize edildi
            target_idx = [0,1,2,3,4,5,6][idx if idx < 7 else idx % 7]
            days_ahead = (target_idx - base_wd) % 7
            if "haftaya" in s or "gelecek" in s:
                days_ahead = days_ahead + (7 if days_ahead == 0 else 7)
            elif days_ahead == 0:  # bugün aynı gün söylenmişse geleceği tercih et
                days_ahead = 7
            cand = (base + timedelta(days=days_ahead)).date()
            return f"{cand.year:04d}-{cand.month:02d}-{cand.day:02d}"

    # dateparser fallback
    if dateparser:
        dp = dateparser.parse(
            s,
            languages=["tr"],
            settings={
                "TIMEZONE": "Europe/Istanbul",
                "RETURN_AS_TIMEZONE_AWARE": True,
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": _now_base(base_dt),
            },
        )
        if dp:
            return f"{dp.year:04d}-{dp.month:02d}-{dp.day:02d}"

    return None


def coerce_datetime_tr(s: str, base_dt: Optional[datetime] = None) -> Tuple[Optional[str], Optional[str]]:
    s_norm = _basic_normalize(s or "")

    d = coerce_date_tr(s_norm, base_dt)
    t = coerce_time_tr(s_norm, base_dt)
    if d or t:
        return d, t

    if dateparser:
        dp = dateparser.parse(
            s_norm,
            languages=["tr"],
            settings={
                "TIMEZONE": "Europe/Istanbul",
                "RETURN_AS_TIMEZONE_AWARE": True,
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": _now_base(base_dt),
            },
        )
        if dp:
            return (
                f"{dp.year:04d}-{dp.month:02d}-{dp.day:02d}",
                f"{dp.hour:02d}:{dp.minute:02d}",
            )

    return None, None


# ---------------------------------------------------------------
# tool_schemas.py ENTEGRASYON PATCH
# (Bu bloğu gerçek projede tool_schemas.py içine UYGUN YERDE entegre edin.)
# ---------------------------------------------------------------

"""
# tool_schemas.py içinde üst kısma ekleyin:
try:
    from .natural_datetime import coerce_date_tr, coerce_time_tr  # package içi
except Exception:  # script modunda
    from natural_datetime import coerce_date_tr, coerce_time_tr

# sonra AppointmentCreateInput, ModifyAppointmentInput ve FindCancellationInput
# validator'larını şu şekilde güncelleyin (örn. AppointmentCreateInput):

@fv("appointment_date", mode="before")
def _date_iso(cls, v: str) -> str:
    v = (v or "").strip()
    # doğal dil → ISO
    coerced = coerce_date_tr(v)
    if coerced:
        return coerced
    # ISO değilse yine de son çare mevcut kontrol
    dt.date.fromisoformat(v)
    return v

@fv("appointment_time", mode="before")
def _time_iso(cls, v: str) -> str:
    v = (v or "").strip()
    coerced = coerce_time_tr(v)
    if coerced:
        return coerced
    dt.time.fromisoformat(v)
    return v

# Benzer şekilde ModifyAppointmentInput ve FindCancellationInput içindeki
# tarih/saat alanları için de aynı pattern'i uygulayın.
"""
