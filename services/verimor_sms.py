import logging
import os
import re
from pathlib import Path
from typing import Optional, TypedDict

import httpx
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

VERIMOR_ENDPOINT = "https://sms.verimor.com.tr/v2/send.json"
_TURKISH_SMS_CHARS = set("çğıİöşüÇĞİÖŞÜ")
_UCS2_SINGLE_SEGMENT_LIMIT = 70

# Ensure .env is loaded even if the process cwd/import order differs (e.g., uvicorn reload).
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=_PROJECT_ROOT / ".env")


class VerimorSmsResult(TypedDict):
    success: bool
    accepted: bool
    provider: str
    destination: str | None
    campaign_id: str | None
    http_status: int | None
    error_message: str | None
    raw_response: str | None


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


def _result(
    *,
    success: bool,
    accepted: bool,
    destination: str | None,
    campaign_id: str | None = None,
    http_status: int | None = None,
    error_message: str | None = None,
    raw_response: str | None = None,
) -> VerimorSmsResult:
    return {
        "success": success,
        "accepted": accepted,
        "provider": "verimor",
        "destination": destination,
        "campaign_id": campaign_id,
        "http_status": http_status,
        "error_message": error_message,
        "raw_response": raw_response,
    }


def send_sms_result(phone: str, message: str) -> VerimorSmsResult:
    """
    Send SMS via Verimor.
    Reads credentials from env:
      - VERIMOR_USERNAME
      - VERIMOR_PASSWORD
      - VERIMOR_HEADER (source_addr)
    Returns structured result with acceptance / error details.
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
        return _result(
            success=False,
            accepted=False,
            destination=None,
            error_message=f"Missing credentials: {','.join(missing)}",
        )

    dest = _normalize_tr_phone(phone)
    if not dest:
        logger.warning("⚠️ Verimor SMS skipped: invalid phone format: %r", phone)
        return _result(
            success=False,
            accepted=False,
            destination=None,
            error_message=f"Invalid phone format: {phone!r}",
        )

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
            body = resp.text[:500]
            logger.error("❌ Verimor SMS HTTP %s: dest=%s body=%s", resp.status_code, dest, body)
            return _result(
                success=False,
                accepted=False,
                destination=dest,
                http_status=resp.status_code,
                error_message=body,
                raw_response=body,
            )

        # Response schema can vary; treat HTTP 200 as success unless it explicitly signals an error.
        try:
            data = resp.json()
        except Exception:
            campaign_id = resp.text.strip() or None
            logger.info("✅ Verimor SMS accepted: dest=%s campaign_id=%s", dest, campaign_id)
            return _result(
                success=True,
                accepted=True,
                destination=dest,
                campaign_id=campaign_id,
                http_status=resp.status_code,
                raw_response=resp.text[:500],
            )

        # Heuristic: if API returns an 'error' or 'errors' field, treat as failure.
        if isinstance(data, dict) and (data.get("error") or data.get("errors")):
            rendered = str(data)[:500]
            logger.error("❌ Verimor SMS API error response: dest=%s body=%s", dest, rendered)
            return _result(
                success=False,
                accepted=False,
                destination=dest,
                http_status=resp.status_code,
                error_message=rendered,
                raw_response=rendered,
            )

        campaign_id = None
        if isinstance(data, dict):
            campaign_id = (
                data.get("campaign_id")
                or data.get("campaignId")
                or data.get("id")
                or data.get("message_id")
            )
        logger.info("✅ Verimor SMS accepted: dest=%s campaign_id=%s", dest, campaign_id)
        return _result(
            success=True,
            accepted=True,
            destination=dest,
            campaign_id=str(campaign_id) if campaign_id is not None else None,
            http_status=resp.status_code,
            raw_response=str(data)[:500],
        )
    except Exception as e:
        logger.error("❌ Verimor SMS send failed: dest=%s error=%s", dest, e, exc_info=True)
        return _result(
            success=False,
            accepted=False,
            destination=dest,
            error_message=str(e),
        )


def send_sms(phone: str, message: str) -> bool:
    """
    Backward-compatible bool wrapper.
    """
    return send_sms_result(phone, message)["success"]
