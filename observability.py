# observability.py
# -*- coding: utf-8 -*-
from __future__ import annotations
import json
import logging
import sys
from datetime import datetime, timezone
from collections import defaultdict
from typing import Dict, Tuple

# ---- JSON Formatter ---------------------------------------------------------
_DEFAULT_KEYS = {
    'name','msg','args','levelname','levelno','pathname','filename','module','exc_info',
    'exc_text','stack_info','lineno','funcName','created','msecs','relativeCreated',
    'thread','threadName','processName','process',
}

class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # extra alanları topla
        extras = {}
        for k, v in record.__dict__.items():
            if k not in _DEFAULT_KEYS and not k.startswith('_'):
                extras[k] = v
        if record.exc_info:
            extras["exc_type"] = getattr(record.exc_info[0], "__name__", str(record.exc_info[0]))
        base.update(extras)
        return json.dumps(base, ensure_ascii=False)

def configure_logging(level: int = logging.INFO):
    root = logging.getLogger()
    if root.handlers:  # bir kez konfigüre et
        return
    root.setLevel(level)
    h = logging.StreamHandler(stream=sys.stdout)
    h.setFormatter(JsonFormatter())
    root.addHandler(h)

# ---- Metrikler (çok hafif) --------------------------------------------------
# Anahtar: (metric_name, tuple(sorted(labels.items())))
_COUNTERS: Dict[Tuple[str, Tuple[Tuple[str,str], ...]], int] = defaultdict(int)
_DURATIONS: Dict[Tuple[str, Tuple[Tuple[str,str], ...]], Dict[str, float]] = defaultdict(lambda: {"count": 0, "sum": 0.0, "min": None, "max": None})

def _labels_key(labels: Dict[str, str] | None) -> Tuple[Tuple[str, str], ...]:
    if not labels:
        return tuple()
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))

def increment_metric(name: str, labels: Dict[str, str] | None = None, value: int = 1) -> None:
    _COUNTERS[(name, _labels_key(labels))] += value

def observe_duration(name: str, duration_ms: float, labels: Dict[str, str] | None = None) -> None:
    slot = _DURATIONS[(name, _labels_key(labels))]
    slot["count"] += 1
    slot["sum"] += float(duration_ms)
    slot["min"] = float(duration_ms) if slot["min"] is None else min(slot["min"], float(duration_ms))
    slot["max"] = float(duration_ms) if slot["max"] is None else max(slot["max"], float(duration_ms))

def get_metrics_snapshot() -> Dict[str, dict]:
    # test/diagnostic amaçlı
    counters = [
        {"name": name, "labels": dict(labels), "value": value}
        for (name, labels), value in _COUNTERS.items()
    ]
    durations = [
        {"name": name, "labels": dict(labels), **stats}
        for (name, labels), stats in _DURATIONS.items()
    ]
    return {"counters": counters, "durations": durations}

# ---- Kolay log yardımcıları -------------------------------------------------
def log_event(event: str, **fields):
    logging.getLogger("obs").info(event, extra={"event": event, **fields})

def log_tool_start(tool: str, **fields):
    log_event("tool_start", tool=tool, **fields)

def log_tool_end(tool: str, status: str, duration_ms: float, **fields):
    log_event("tool_end", tool=tool, status=status, duration_ms=round(duration_ms, 2), **fields)
