"""
Basit slot cache:
- Saatlik (APScheduler) yenilenir
- appointment_service içinden okunur
- Randevu create olduğunda ilgili slot invalid edilir / düşürülür
"""

# slot_cache.py dosyasının yeni ve sade hali

from __future__ import annotations
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field
import time
import logging
from settings import settings

logger = logging.getLogger(__name__)

# ---- Tipler ----
CacheKey = Tuple[str, str]   # (clinic_id, "YYYY-MM-DD")
Slots = List[str]

@dataclass
class CacheItem:
    slots: Slots = field(default_factory=list)
    ts: float = field(default_factory=time.time)

# Basit bellek içi cache
SLOT_CACHE: Dict[CacheKey, CacheItem] = {}

# ---- API ----
def get_cached_slots(clinic_id: str, day_iso: str) -> Optional[Slots]:
    """
    Cache'te varsa kopyasını döner, yoksa None.
    """
    if not settings.SLOT_CACHE_ENABLED:
        return None
    item = SLOT_CACHE.get((clinic_id, day_iso))
    if not item:
        return None
    # Kopya döneriz ki dışarıda mutate edilmesin
    return list(item.slots)

def set_cached_slots(clinic_id: str, day_iso: str, slots: Slots) -> None:
    """
    Belirtilen klinik+gün için slot listesini yazar.
    """
    if not settings.SLOT_CACHE_ENABLED:
        return
    SLOT_CACHE[(clinic_id, day_iso)] = CacheItem(slots=list(slots))

def drop_slot(clinic_id: str, day_iso: str, hhmm: str) -> None:
    """
    Cache'teki tek bir slotu düşer (randevu oluşturma vb. sonrası).
    """
    if not settings.SLOT_CACHE_ENABLED:
        return
    key = (clinic_id, day_iso)
    item = SLOT_CACHE.get(key)
    if not item:
        return
    if hhmm in item.slots:
        item.slots.remove(hhmm)
        item.ts = time.time()
        logger.info(f"Cache drop: clinic={clinic_id} day={day_iso} slot={hhmm}")

def add_slot(clinic_id: str, day_iso: str, hhmm: str) -> None:
    """
    Cache'teki slot listesine yeni bir slot ekler (randevu silme vb. sonrası).
    """
    if not settings.SLOT_CACHE_ENABLED:
        return
    key = (clinic_id, day_iso)
    item = SLOT_CACHE.get(key)
    if not item:
        return
    if hhmm not in item.slots:
        item.slots.append(hhmm)
        item.slots.sort()  # Saatleri sıralı tut
        item.ts = time.time()
        logger.info(f"Cache add: clinic={clinic_id} day={day_iso} slot={hhmm}")


# ---- Yardımcılar (opsiyonel/test) ----
def clear_clinic_day(clinic_id: str, day_iso: str) -> None:
    SLOT_CACHE.pop((clinic_id, day_iso), None)


def clear_all() -> None:
    SLOT_CACHE.clear()