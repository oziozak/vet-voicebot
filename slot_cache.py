"""
Basit slot cache:
- Saatlik (APScheduler) yenilenir
- appointment_service içinden okunur
- Randevu create olduğunda ilgili slot invalid edilir / düşürülür
"""

# slot_cache.py dosyasının yeni ve sade hali

from __future__ import annotations
from typing import Dict, List
from dataclasses import dataclass, field
import time
import logging
from settings import settings

logger = logging.getLogger(__name__)

SlotKey = str
Slots = List[str]

@dataclass
class CacheItem:
    slots: Slots = field(default_factory=list)
    ts: float = 0.0

SLOT_CACHE: Dict[SlotKey, CacheItem] = {}
DEFAULT_TTL = 60 * 70  # 70 dakika

def _expired(item: CacheItem, ttl: int) -> bool:
    return (time.time() - item.ts) > ttl

def get_cached_slots(day: SlotKey, ttl: int = DEFAULT_TTL) -> Slots | None:
    if not settings.SLOT_CACHE_ENABLED: return None
    item = SLOT_CACHE.get(day)
    if not item or _expired(item, ttl):
        SLOT_CACHE.pop(day, None)
        return None
    return list(item.slots)

def set_cached_slots(day: SlotKey, slots: Slots) -> None:
    if not settings.SLOT_CACHE_ENABLED: return
    SLOT_CACHE[day] = CacheItem(slots=list(slots), ts=time.time())

def drop_slot(day: SlotKey, hhmm: str) -> None:
    if not settings.SLOT_CACHE_ENABLED: return
    item = SLOT_CACHE.get(day)
    if not item: return
    if hhmm in item.slots:
        item.slots.remove(hhmm)
        item.ts = time.time()
        logger.info(f"Cache'den düşüldü: Gün={day}, Slot={hhmm}")