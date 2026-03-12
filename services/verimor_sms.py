import logging
import os
import re
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

VERIMOR_ENDPOINT = "https://sms.verimor.com.tr/v2/send.json"
_TURKISH_SMS_CHARS = set("çğıİöşüÇĞİÖŞÜ")
_UCS2_SINGLE_SEGMENT_LIMIT = 70

# Ensure .env is loaded even if the process cwd/import order differs (e.g., uvicorn reload).
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=_PROJECT_ROOT / ".env")


def _normalize_tr_phone(raw: str | None) -> Optional[str]:
    """
    Normalize Turkish phone number for Verimor:
    - digits only
    - must start with '90'
    Examples:
      '+90 555 123 45 67' -> '905551234567'
      '0555 123 45 67'    -> '905551234567'
      '5551234567'        -> '905551234567'
    """
    if not raw:
        return None
    digits = re.sub(r"\D+", "", str(raw))
    if not digits:
        return None

    # Already with country code
    if digits.startswith("90") and len(digits) == 12:
        return digits

    # Local format starting with 0 (11 digits) -> prepend 90, drop leading 0
    if digits.startswith("0") and len(digits) == 11:
        digits = "90" + digits[1:]
        return digits if len(digits) == 12 else None

    # 10-digit GSM without 0 (e.g., 5551234567)
    if len(digits) == 10 and digits.startswith("5"):
        return "90" + digits

    # Fallback: if it starts with 90 but length differs, reject
    if digits.startswith("90"):
        return None

    return None


def _select_datacoding(message: str) -> int:
    if any(char in _TURKISH_SMS_CHARS for char in message or ""):
        return 1
    return 0


def _warn_if_multisegment_sms(message: str, datacoding: int) -> None:
    # UCS-2 is required for Turkish-specific characters and reduces the
    # single-segment SMS limit from 160 chars to 70 chars.
    if datacoding == 1 and len(message or "") > _UCS2_SINGLE_SEGMENT_LIMIT:
        logger.warning(
            "Turkish SMS exceeds %s chars and may be sent as multi-part UCS-2 SMS (higher cost): length=%s",
            _UCS2_SINGLE_SEGMENT_LIMIT,
            len(message or ""),
        )


def send_sms(phone: str, message: str) -> bool:
    """
    Send SMS via Verimor.
    Reads credentials from env:
      - VERIMOR_USERNAME
      - VERIMOR_PASSWORD
      - VERIMOR_HEADER (source_addr)
    Returns True on success, False otherwise.
    """
    username = os.getenv("VERIMOR_USERNAME")
    password = os.getenv("VERIMOR_PASSWORD")
    source_addr = os.getenv("VERIMOR_HEADER")

    if not username or not password or not source_addr:
        missing = []
        if not username:
            missing.append("VERIMOR_USERNAME")
        if not password:
            missing.append("VERIMOR_PASSWORD")
        if not source_addr:
            missing.append("VERIMOR_HEADER")
        logger.error("❌ Verimor credentials missing: %s", ",".join(missing))
        return False

    dest = _normalize_tr_phone(phone)
    if not dest:
        logger.warning("⚠️ Verimor SMS skipped: invalid phone format: %r", phone)
        return False

    datacoding = _select_datacoding(message)
    _warn_if_multisegment_sms(message, datacoding)

    payload = {
        "username": username,
        "password": password,
        "source_addr": source_addr,
        "datacoding": datacoding,
        "messages": [{"msg": message, "dest": dest}],
    }

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(VERIMOR_ENDPOINT, json=payload)
        if resp.status_code != 200:
            logger.error("❌ Verimor SMS HTTP %s: %s", resp.status_code, resp.text[:500])
            return False

        # Response schema can vary; treat HTTP 200 as success unless it explicitly signals an error.
        try:
            data = resp.json()
        except Exception:
            logger.info("✅ Verimor SMS sent (HTTP 200, non-JSON response).")
            return True

        # Heuristic: if API returns an 'error' or 'errors' field, treat as failure.
        if isinstance(data, dict) and (data.get("error") or data.get("errors")):
            logger.error("❌ Verimor SMS API error response: %s", str(data)[:500])
            return False

        logger.info("✅ Verimor SMS sent: dest=%s", dest)
        return True
    except Exception as e:
        logger.error("❌ Verimor SMS send failed: %s", e, exc_info=True)
        return False
