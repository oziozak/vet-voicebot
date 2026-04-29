import asyncio
import hashlib
import json
import logging
import os
import re
import time
import uuid
from typing import Dict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rate_limiting import limiter, VOICE_LIMIT
from agent import LangChainAgent
from context import user_call_context
from database import ConversationLog, find_clinic_by_phone_number, find_user_by_phone, get_async_session
from langchain_core.messages import AIMessage, HumanMessage
from schemas import ClinicCtx
from settings import settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Vapi Custom LLM"])

# ---- Per-call-id lock to prevent concurrent processing of same call ----------
_call_locks: Dict[str, asyncio.Lock] = {}
_call_lock_access = asyncio.Lock()  # Protects access to _call_locks dict
_call_response_cache: Dict[str, tuple[float, str, str]] = {}
_call_last_response_cache: Dict[str, tuple[float, str, str]] = {}
_CALL_RESPONSE_CACHE_TTL_SECONDS = 30
_CALL_LAST_RESPONSE_CACHE_TTL_SECONDS = 20
_CALL_LOCK_WAIT_TIMEOUT_SECONDS = float(os.getenv("VAPI_CALL_LOCK_WAIT_TIMEOUT_SECONDS", "6"))

# ---- Logging controls (safe defaults for production) -------------------------
# NOTE: Vapi payload can contain highly sensitive info (SIP raw headers, emails, phones).
# Keep logging minimal by default; enable deep logs only when debugging.
LOG_VAPI_PAYLOAD = os.getenv("LOG_VAPI_PAYLOAD", "0") == "1"          # full payload (NOT recommended)
LOG_VAPI_MESSAGES = os.getenv("LOG_VAPI_MESSAGES", "0") == "1"        # messages transcript (recommended)
LOG_REDACT_PII = os.getenv("LOG_REDACT_PII", "1") != "0"              # redact emails/phones in logs
LOG_USER_INPUT_MAX = int(os.getenv("LOG_USER_INPUT_MAX", "200"))      # truncate user_input in summary logs
LOG_VAPI_RESPONSE_TEXT = os.getenv("LOG_VAPI_RESPONSE_TEXT", "1") == "1"
LOG_VAPI_RESPONSE_MAX = int(os.getenv("LOG_VAPI_RESPONSE_MAX", "700"))



_EMAIL_RE = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b")
_E164_RE = re.compile(r"\+\d{10,15}")
_LONG_DIGITS_RE = re.compile(r"\b\d{10,16}\b")  # catch local-like numbers
_CONFIRMATION_ONLY_WORDS = {
    "evet",
    "tamam",
    "dogru",
    "doğru",
    "onay",
    "onayliyorum",
    "onaylıyorum",
    "olur",
    "ok",
}


def _redact_pii(text: str) -> str:
    if not LOG_REDACT_PII or not text:
        return text
    s = text
    s = _EMAIL_RE.sub("<redacted_email>", s)
    s = _E164_RE.sub("<redacted_phone>", s)
    s = _LONG_DIGITS_RE.sub("<redacted_number>", s)
    return s


def _safe_preview(text: str, max_len: int) -> str:
    if text is None:
        return ""
    t = str(text)
    t = _redact_pii(t)
    if max_len is not None and max_len > 0 and len(t) > max_len:
        return t[:max_len] + "..."
    return t


def _elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _is_confirmation_only_input(user_input: str | None) -> bool:
    if not user_input:
        return False
    normalized = user_input.casefold().replace("ı", "i")
    tokens = re.findall(r"[a-zçğıöşü0-9]+", normalized)
    if not tokens:
        return False
    if len(tokens) > 5:
        return False
    return all(token in _CONFIRMATION_ONLY_WORDS for token in tokens)


def _parse_vapi_phone_number_id_map() -> dict[str, str]:
    """
    Map Vapi phoneNumberId values to clinic phone numbers.

    Supported env formats:
    - VAPI_PHONE_NUMBER_ID_MAP='{"pn_123":"+902121234567"}'
    - VAPI_PHONE_NUMBER_ID_MAP='pn_123=+902121234567,pn_456=+908502425452'
    """
    raw = (
        os.getenv("VAPI_PHONE_NUMBER_ID_MAP", "")
        or os.getenv("VAPI_PHONE_NUMBER_MAP", "")
        or ""
    ).strip()
    if not raw:
        return {}

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None

    if isinstance(parsed, dict):
        return {
            str(k).strip(): str(v).strip()
            for k, v in parsed.items()
            if str(k).strip() and str(v).strip()
        }

    mapping: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        separator = "=" if "=" in item else ":"
        if separator not in item:
            continue
        key, value = item.split(separator, 1)
        key = key.strip()
        value = value.strip()
        if key and value:
            mapping[key] = value
    return mapping


def _normalize_phone_candidate(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple, set)):
        return None
    candidate = str(value).strip()
    if not candidate:
        return None
    if _E164_RE.fullmatch(candidate):
        return candidate
    digits = re.sub(r"\D", "", candidate)
    if len(digits) >= 10:
        return f"+{digits}"
    return None


def _get_nested_dict(obj: dict, *path: str) -> dict:
    current = obj
    for key in path:
        current = current.get(key) if isinstance(current, dict) else None
        if not isinstance(current, dict):
            return {}
    return current


def _extract_clinic_phone_from_provider_details(call: dict) -> tuple[str | None, str | None]:
    details = call.get("phoneCallProviderDetails")
    if not isinstance(details, dict):
        return None, None

    candidate_paths = [
        ("to",),
        ("toNumber",),
        ("calledNumber",),
        ("destinationNumber",),
        ("destination",),
        ("callee",),
        ("to", "number"),
        ("to", "phoneNumber"),
        ("destination", "number"),
        ("destination", "phoneNumber"),
        ("callee", "number"),
        ("callee", "phoneNumber"),
    ]
    for path in candidate_paths:
        current = details
        for key in path:
            current = current.get(key) if isinstance(current, dict) else None
            if current is None:
                break
        phone = _normalize_phone_candidate(current)
        if phone:
            return phone, "phoneCallProviderDetails." + ".".join(path)
    return None, None


def _extract_clinic_phone_from_assistant_overrides(call: dict) -> tuple[str | None, str | None]:
    variable_values = _get_nested_dict(call, "assistantOverrides", "variableValues")
    for key in ("clinic_phone", "clinicPhone", "clinic_number", "clinicNumber", "called_number", "calledNumber"):
        phone = _normalize_phone_candidate(variable_values.get(key))
        if phone:
            return phone, f"assistantOverrides.variableValues.{key}"
    return None, None


def _resolve_clinic_phone_from_vapi_call(call: dict) -> tuple[str | None, str]:
    phone_number_obj = call.get("phoneNumber") if isinstance(call.get("phoneNumber"), dict) else {}
    if phone_number_obj:
        phone = _normalize_phone_candidate(phone_number_obj.get("number"))
        if phone:
            return phone, "phoneNumber.number"

    phone_number_obj = call.get("phone_number") if isinstance(call.get("phone_number"), dict) else {}
    if phone_number_obj:
        phone = _normalize_phone_candidate(phone_number_obj.get("number"))
        if phone:
            return phone, "phone_number.number"

    phone_number_id = call.get("phoneNumberId")
    if isinstance(phone_number_id, str) and phone_number_id:
        mapped_phone = _parse_vapi_phone_number_id_map().get(phone_number_id)
        mapped_phone = _normalize_phone_candidate(mapped_phone)
        if mapped_phone:
            return mapped_phone, "phoneNumberId_map"

    phone, source = _extract_clinic_phone_from_assistant_overrides(call)
    if phone:
        return phone, source or "assistantOverrides"

    phone, source = _extract_clinic_phone_from_provider_details(call)
    if phone:
        return phone, source or "phoneCallProviderDetails"

    return None, "missing"


def _request_cache_key(call_id: str, messages: list[dict]) -> str:
    compact = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        compact.append(
            {
                "role": (msg.get("role") or "").lower(),
                "content": _coerce_message_content(msg.get("content")),
            }
        )
    digest = hashlib.sha256(json.dumps(compact, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return f"{call_id}:{digest}"


def _get_cached_agent_result(cache_key: str) -> tuple[str, str] | None:
    item = _call_response_cache.get(cache_key)
    if not item:
        return None
    created_at, agent_reply, status = item
    if time.monotonic() - created_at > _CALL_RESPONSE_CACHE_TTL_SECONDS:
        _call_response_cache.pop(cache_key, None)
        return None
    return agent_reply, status


def _get_last_call_agent_result(call_id: str) -> tuple[str, str] | None:
    item = _call_last_response_cache.get(call_id)
    if not item:
        return None
    created_at, agent_reply, status = item
    if time.monotonic() - created_at > _CALL_LAST_RESPONSE_CACHE_TTL_SECONDS:
        _call_last_response_cache.pop(call_id, None)
        return None
    return agent_reply, status


def _set_cached_agent_result(cache_key: str, agent_reply: str, status: str) -> None:
    now = time.monotonic()
    stale_keys = [
        key
        for key, (created_at, _, _) in _call_response_cache.items()
        if now - created_at > _CALL_RESPONSE_CACHE_TTL_SECONDS
    ]
    for key in stale_keys:
        _call_response_cache.pop(key, None)
    _call_response_cache[cache_key] = (now, agent_reply, status)


def _set_last_call_agent_result(call_id: str, agent_reply: str, status: str) -> None:
    now = time.monotonic()
    stale_call_ids = [
        key
        for key, (created_at, _, _) in _call_last_response_cache.items()
        if now - created_at > _CALL_LAST_RESPONSE_CACHE_TTL_SECONDS
    ]
    for key in stale_call_ids:
        _call_last_response_cache.pop(key, None)
    _call_last_response_cache[call_id] = (now, agent_reply, status)


def _coerce_message_content(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue
            if not isinstance(item, dict):
                continue
            item_type = (item.get("type") or "").lower()
            if item_type in {"text", "input_text", "output_text"}:
                text_value = item.get("text")
                if isinstance(text_value, str) and text_value:
                    parts.append(text_value)
        return "\n".join(part for part in parts if part)
    return str(content)


def _extract_last_user_input(messages: list[dict]) -> str:
    """Get last user message content (more robust than messages[-1])."""
    if not messages:
        return ""
    for msg in reversed(messages):
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "").lower()
        if role == "user":
            return _coerce_message_content(msg.get("content"))
    # fallback
    last = messages[-1] if isinstance(messages[-1], dict) else {}
    return _coerce_message_content(last.get("content"))


# Backward-compatible cache shims for tests/legacy paths.
def cache_get_value(call_sid: str, key: str):
    return None


def cache_set_value(call_sid: str, key: str, value):
    return True


def cache_get_speech(call_sid: str):
    return ""


async def _get_call_lock(call_id: str) -> asyncio.Lock:
    """Get or create a lock for the given call_id."""
    async with _call_lock_access:
        if call_id not in _call_locks:
            _call_locks[call_id] = asyncio.Lock()
        return _call_locks[call_id]


async def _cleanup_call_lock(call_id: str):
    """Remove lock for call_id if no longer held."""
    async with _call_lock_access:
        lock = _call_locks.get(call_id)
        if lock and not lock.locked():
            _call_locks.pop(call_id, None)


# Agent cache per business_type (lazy-loaded on first request)
_agents: dict[str, LangChainAgent] = {}

def _get_agent(business_type: str = "vet") -> LangChainAgent | None:
    """Get or create a LangChainAgent for the given business type."""
    if business_type not in _agents:
        try:
            _agents[business_type] = LangChainAgent(business_type=business_type)
            logger.info("✅ LangChainAgent (%s) başarıyla yüklendi", business_type)
        except Exception as e:
            logger.error("❌ LangChainAgent (%s) yüklenemedi: %s", business_type, e, exc_info=True)
            return None
    return _agents[business_type]

# Pre-load the default vet agent at startup
agent = _get_agent("vet")


def _openai_chat_completion_payload(content: str, model: str | None = None) -> dict:
    now = int(time.time())
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": now,
        "model": model or "gpt-4o",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


def _openai_tool_call_payload(
    function_name: str,
    arguments: dict | None = None,
    model: str | None = None,
    content: str | None = None,
) -> dict:
    now = int(time.time())
    tool_call_id = f"call_{uuid.uuid4().hex}"
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": now,
        "model": model or "gpt-4o",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": [
                        {
                            "id": tool_call_id,
                            "type": "function",
                            "function": {
                                "name": function_name,
                                "arguments": json.dumps(arguments or {}, ensure_ascii=False),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
    }


def _fallback_openai_json(message: str, model: str | None = None) -> JSONResponse:
    payload = _openai_chat_completion_payload(message, model=model)
    return JSONResponse(content=payload)


def _sse_format(data_obj: dict) -> str:
    # OpenAI streaming uses "data: <json>\n\n"
    return f"data: {json.dumps(data_obj, ensure_ascii=False)}\n\n"


def _chat_history_from_vapi_messages(messages: list[dict]) -> list:
    """
    Build LangChain chat_history from Vapi/OpenAI-style messages.
    We intentionally ignore tool/function/system messages here.
    """
    chat_history: list = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "").lower()
        content = _coerce_message_content(msg.get("content"))
        if not content:
            continue
        if role == "user":
            chat_history.append(HumanMessage(content=content))
        elif role == "assistant":
            chat_history.append(AIMessage(content=content))
    return chat_history


@router.post("/api/vapi/chat/completions")
@limiter.limit(VOICE_LIMIT)
async def vapi_chat_completions(request: Request, db: AsyncSession = Depends(get_async_session)):
    """
    Vapi.ai Custom LLM endpoint (OpenAI-compatible JSON).
    - Input: Vapi sends OpenAI-like payload with `messages` + `call` metadata.
    - Output: OpenAI Chat Completions-like JSON with `choices[0].message.content`.
    
    Rate limited to prevent abuse (each call costs money via OpenAI/Twilio).
    """
    request_t0 = time.perf_counter()
    try:
        payload = await request.json()
    except Exception as e:
        logger.error(f"❌ Vapi payload JSON parse failed: {e}", exc_info=True)
        return _fallback_openai_json("Üzgünüm, isteğinizi şu an işleyemiyorum. Lütfen tekrar deneyin.")

    # Detailed logging: incoming payload
    try:
        if LOG_VAPI_PAYLOAD:
            logger.info("📥 Vapi incoming payload: %s", json.dumps(payload, ensure_ascii=False))
        else:
            # Keep a small breadcrumb that a request arrived; avoid SIP/raw dumps by default
            msg_count = len(payload.get("messages") or []) if isinstance(payload, dict) else 0
            logger.info("📥 Vapi incoming request received (messages_count=%s)", msg_count)
    except Exception:
        logger.info("📥 Vapi incoming payload received (failed to json.dumps)")

    # Extract call metadata
    call = payload.get("call") if isinstance(payload, dict) else None
    call = call if isinstance(call, dict) else {}
    call_id = call.get("id")
    requested_model = payload.get("model") if isinstance(payload, dict) else None
    requested_model = requested_model if isinstance(requested_model, str) and requested_model else "gpt-4o"
    stream = bool(payload.get("stream")) if isinstance(payload, dict) else False

    # Extract call metadata with fallbacks for Vapi Web Call testing.
    # Real Vapi phone calls may send phoneNumberId without embedding phoneNumber.number.
    customer = call.get("customer") if isinstance(call.get("customer"), dict) else {}
    phone_number_id = call.get("phoneNumberId") if isinstance(call.get("phoneNumberId"), str) else None

    caller_phone = customer.get("number")
    caller_phone_source = "customer.number" if caller_phone else "missing"
    # Vapi phone calls put caller ID in 'name' field, not 'number'
    if not caller_phone:
        name_value = customer.get("name", "")
        # Check if name looks like a phone number (digits only, possibly with +)
        if name_value and name_value.replace("+", "").isdigit() and len(name_value) >= 10:
            caller_phone = "+" + name_value.lstrip("+")
            caller_phone_source = "customer.name"
            logger.info(
                "📞 Caller phone extracted from customer.name call_id=%s caller_phone=%s",
                call_id,
                _safe_preview(caller_phone, 20),
            )
    # Fallback for Web Call testing (browser-based, no phone number)
    if not caller_phone:
        if settings.STRICT_TENANT_RESOLUTION:
            logger.warning("⚠️ STRICT MODE: caller_phone missing, setting to None (SMS will be skipped) call_id=%s", call_id)
            caller_phone = None
            caller_phone_source = "strict_missing"
        else:
            logger.warning("⚠️ Web Call detected: missing caller_phone. Using default test number. call_id=%s", call_id)
            caller_phone = "+905555555555"
            caller_phone_source = "test_fallback"

    clinic_phone, clinic_phone_source = _resolve_clinic_phone_from_vapi_call(call)
    # Fallback for Web Call testing
    if not clinic_phone:
        if settings.STRICT_TENANT_RESOLUTION:
            logger.error(
                "❌ STRICT MODE: clinic_phone missing, rejecting request call_id=%s phone_number_id=%s duration_ms=%.1f",
                call_id,
                phone_number_id or "missing",
                _elapsed_ms(request_t0),
            )
            return _fallback_openai_json(
                "Üzgünüm, salon bilgisi bulunamadı. Lütfen tekrar deneyin.",
                model=requested_model,
            )
        if phone_number_id:
            logger.warning(
                "⚠️ Vapi phoneNumberId has no clinic mapping. Using default test number. call_id=%s phone_number_id=%s",
                call_id,
                phone_number_id,
            )
        else:
            logger.warning("⚠️ Web Call detected: missing clinic_phone. Using default test number. call_id=%s", call_id)
        clinic_phone = "+908502425452"
        clinic_phone_source = "test_fallback"

    logger.info(
        "🔎 Vapi metadata call_id=%s model=%s stream=%s phone_number_id=%s call_keys=%s customer_keys=%s clinic_phone_source=%s caller_phone_source=%s has_monitor=%s",
        call_id,
        requested_model,
        stream,
        phone_number_id or "missing",
        sorted(call.keys()),
        sorted(customer.keys()),
        clinic_phone_source,
        caller_phone_source,
        bool(call.get("monitor")),
    )

    # Extract latest user input from messages[-1]
    messages = payload.get("messages") if isinstance(payload, dict) else None
    messages = messages if isinstance(messages, list) else []
    user_input = _extract_last_user_input(messages)

    logger.info(
        "📞 Vapi call_id=%s caller_phone=%s clinic_phone=%s user_input=%s",
        call_id,
        _safe_preview(caller_phone or "", 64),
        _safe_preview(clinic_phone or "", 64),
        _safe_preview(user_input, LOG_USER_INPUT_MAX),
    )
    logger.info(
        "🧑 Caller utterance preview call_id=%s text=%s",
        call_id,
        _safe_preview(user_input, LOG_USER_INPUT_MAX),
    )
    logger.info("🧾 Vapi messages_count=%s (stream=%s)", len(messages), stream)

    # Optional: transcript-style logs (PII-redacted by default)
    if LOG_VAPI_MESSAGES and messages:
        try:
            compact = []
            for m in messages:
                if not isinstance(m, dict):
                    continue
                role = (m.get("role") or "").lower()
                content = _coerce_message_content(m.get("content"))
                if not content:
                    continue
                compact.append({"role": role, "content": _safe_preview(content, 500)})
            logger.info("🗣️ Vapi transcript (redacted=%s): %s", LOG_REDACT_PII, json.dumps(compact, ensure_ascii=False))
        except Exception as e:
            logger.warning("⚠️ Failed to log Vapi transcript: %s", e, exc_info=True)

    if not call_id or not isinstance(call_id, str):
        logger.error("❌ Missing/invalid call.id in Vapi payload duration_ms=%.1f", _elapsed_ms(request_t0))
        return _fallback_openai_json(
            "Üzgünüm, arama bilgilerinizi alamadım. Lütfen tekrar deneyin.",
            model=requested_model,
        )

    if not clinic_phone:
        logger.error("❌ Missing clinic phone number in Vapi payload call_id=%s duration_ms=%.1f", call_id, _elapsed_ms(request_t0))
        return _fallback_openai_json(
            "Üzgünüm, klinik bilgisi bulunamadı. Lütfen tekrar deneyin.",
            model=requested_model,
        )
    
    # Resolve clinic (tenant) by phone number
    clinic_model = None
    clinic_lookup_t0 = time.perf_counter()
    try:
        clinic_model = await find_clinic_by_phone_number(db, clinic_phone)
    except Exception as e:
        logger.error(
            "❌ Clinic lookup failed call_id=%s clinic_phone=%s error=%s duration_ms=%.1f",
            call_id,
            _safe_preview(clinic_phone, 32),
            e,
            _elapsed_ms(clinic_lookup_t0),
            exc_info=True,
        )

    if not clinic_model:
        logger.error(
            "❌ No clinic found call_id=%s clinic_phone=%s lookup_duration_ms=%.1f total_duration_ms=%.1f",
            call_id,
            _safe_preview(clinic_phone, 32),
            _elapsed_ms(clinic_lookup_t0),
            _elapsed_ms(request_t0),
        )
        return _fallback_openai_json(
            "Üzgünüm, şu an size yardımcı olamıyorum. Lütfen birazdan tekrar deneyin.",
            model=requested_model,
        )

    clinic = ClinicCtx(
        id=str(clinic_model.id),
        name=clinic_model.name,
        slug=clinic_model.slug,
        phone_number=clinic_model.phone_number,
        working_hours_start=clinic_model.working_hours_start.hour,
        working_hours_end=clinic_model.working_hours_end.hour,
        appointment_duration_minutes=clinic_model.appointment_duration_minutes,
        timezone=clinic_model.timezone,
        calendar_id=clinic_model.google_calendar_id,
        business_type=clinic_model.business_type,
    )

    # Store emergency phone for potential transfer
    emergency_phone = getattr(clinic_model, "emergency_phone_number", None)

    # Resolve agent for this clinic's business type
    business_type = getattr(clinic_model, "business_type", "vet") or "vet"
    logger.info(
        "🏥 Voice clinic resolved call_id=%s clinic_id=%s slug=%s business_type=%s timezone=%s appointment_duration=%s lookup_duration_ms=%.1f",
        call_id,
        clinic.id,
        clinic.slug,
        business_type,
        clinic.timezone,
        clinic.appointment_duration_minutes,
        _elapsed_ms(clinic_lookup_t0),
    )
    if business_type == "university_vet" and not settings.UNIVERSITY_FLOW_ENABLED:
        logger.warning(
            "🚫 University voice flow disabled by feature flag call_id=%s clinic_id=%s slug=%s total_duration_ms=%.1f",
            call_id,
            clinic.id,
            clinic.slug,
            _elapsed_ms(request_t0),
        )
        return _fallback_openai_json(
            "Üniversite randevu hattı şu anda aktif değil. Lütfen daha sonra tekrar deneyin.",
            model=requested_model,
        )

    call_agent = _get_agent(business_type)
    if call_agent is None:
        logger.error(
            "❌ LangChainAgent not available call_id=%s business_type=%s clinic_id=%s total_duration_ms=%.1f",
            call_id,
            business_type,
            clinic.id,
            _elapsed_ms(request_t0),
        )
        return _fallback_openai_json(
            "Üzgünüm, şu anda teknik bir sorun yaşıyorum. Lütfen birazdan tekrar deneyin.",
            model=requested_model,
        )

    # Identify user (if possible)
    user = None
    user_lookup_t0 = time.perf_counter()
    try:
        user = await find_user_by_phone(db, caller_phone, clinic_id=int(clinic.id)) if caller_phone else None
    except Exception as e:
        logger.warning(
            "⚠️ find_user_by_phone failed call_id=%s caller_phone=%s clinic_id=%s error=%s duration_ms=%.1f",
            call_id,
            _safe_preview(caller_phone or "", 32),
            clinic.id,
            e,
            _elapsed_ms(user_lookup_t0),
        )
    logger.info(
        "👤 Voice user lookup call_id=%s clinic_id=%s has_caller_phone=%s known_customer=%s duration_ms=%.1f",
        call_id,
        clinic.id,
        bool(caller_phone),
        bool(user is not None),
        _elapsed_ms(user_lookup_t0),
    )

    # Short-term memory:
    # Vapi usually sends full conversation history in `messages`.
    # We intentionally do NOT rely on Redis for history anymore.
    vapi_has_history = len(messages) > 1
    if vapi_has_history:
        # We skip the last message because that's the current user_input we already extracted.
        chat_history = _chat_history_from_vapi_messages(messages[:-1])
    else:
        # Keep going, but note: without history the agent may lose context on barge-in/interruption.
        logger.warning(
            "⚠️ Vapi provided no usable history (messages_count=%s). Redis history is disabled; proceeding with empty chat_history.",
            len(messages),
        )
        chat_history = []

    # Long-term memory: last 3 ConversationLog summaries
    long_term_memory = ""
    memory_summary_count = 0
    if user is not None:
        try:
            stmt = (
                select(ConversationLog)
                .where(
                    ConversationLog.user_id == user.id,
                    ConversationLog.clinic_id == int(clinic.id),
                )
                .order_by(ConversationLog.created_at.desc())
                .limit(3)
            )
            res = await db.execute(stmt)
            logs = res.unique().scalars().all()
            if logs:
                summaries = [f"- {l.summary}" for l in logs if getattr(l, "summary", None)]
                memory_summary_count = len(summaries)
                long_term_memory = "\n".join(summaries)
        except Exception as e:
            logger.warning(f"⚠️ ConversationLog query failed: {e}", exc_info=True)

    logger.info(
        "💬 Voice context call_id=%s messages_count=%s chat_history_messages=%s memory_summaries=%s user_input_chars=%s",
        call_id,
        len(messages),
        len(chat_history),
        memory_summary_count,
        len(user_input or ""),
    )

    # Acquire per-call-id lock to prevent concurrent processing of duplicate requests.
    # Cache is keyed by call_id + exact Vapi message transcript so later turns still run normally.
    request_cache_key = _request_cache_key(call_id, messages)
    call_lock = await _get_call_lock(call_id) if call_id else None
    lock_acquired = False
    waited_for_lock = False

    if not call_lock:
        lock_acquired = True
    else:
        if call_lock.locked():
            waited_for_lock = True
            logger.info("⏳ Call %s already processing, waiting for lock...", call_id)
            try:
                await asyncio.wait_for(call_lock.acquire(), timeout=_CALL_LOCK_WAIT_TIMEOUT_SECONDS)
                lock_acquired = True
            except asyncio.TimeoutError:
                logger.warning(
                    "⏱️ Call lock wait timed out call_id=%s timeout_seconds=%.1f messages_count=%s user_input=%s",
                    call_id,
                    _CALL_LOCK_WAIT_TIMEOUT_SECONDS,
                    len(messages),
                    _safe_preview(user_input, LOG_USER_INPUT_MAX),
                )
                agent_reply = "İşleminizi kontrol ediyorum, lütfen bir saniye bekleyin."
                status = "continue"
        else:
            await call_lock.acquire()
            lock_acquired = True

    if lock_acquired:
        try:
            cached_result = _get_cached_agent_result(request_cache_key)
            handled_by_cache = False
            if cached_result:
                agent_reply, status = cached_result
                handled_by_cache = True
                logger.info(
                    "♻️ Reusing cached Vapi agent result call_id=%s status=%s reply_chars=%s",
                    call_id,
                    status,
                    len(agent_reply or ""),
                )
            elif waited_for_lock and _is_confirmation_only_input(user_input):
                last_result = _get_last_call_agent_result(call_id)
                if last_result:
                    agent_reply, status = last_result
                    _set_cached_agent_result(request_cache_key, agent_reply, status)
                    handled_by_cache = True
                    logger.info(
                        "♻️ Reusing fresh prior Vapi result for overlapping confirmation call_id=%s status=%s reply_chars=%s user_input=%s",
                        call_id,
                        status,
                        len(agent_reply or ""),
                        _safe_preview(user_input, LOG_USER_INPUT_MAX),
                    )
                else:
                    cached_result = None
            if not handled_by_cache:
                # ContextVar for tools
                ctx_token = user_call_context.set(
                    {
                        "caller_phone": caller_phone,
                        "call_sid": call_id,
                        "owner_name": getattr(user, "full_name", None) if user is not None else None,
                        "owner_email": getattr(user, "email", None) if user is not None else None,
                    }
                )
                try:
                    # Provide structured user context to the agent (critical for owner_phone rule in prompt).
                    # This prevents the agent from inventing phone numbers and reduces need for email capture.
                    user_context_payload = {
                        "owner": {
                            "phone": caller_phone,
                            "full_name": getattr(user, "full_name", None) if user is not None else None,
                            "email": getattr(user, "email", None) if user is not None else None,
                        },
                        "is_known_customer": bool(user is not None),
                    }
                    agent_t0 = time.perf_counter()
                    logger.info(
                        "🤖 Agent running (Vapi) call_id=%s business_type=%s clinic_id=%s known_customer=%s chat_history_messages=%s",
                        call_id,
                        business_type,
                        clinic.id,
                        bool(user is not None),
                        len(chat_history),
                    )
                    result = await call_agent.run(
                        user_input=user_input,
                        clinic=clinic,
                        chat_history=chat_history,
                        long_term_memory=long_term_memory,
                        user_context=json.dumps(user_context_payload, ensure_ascii=False),
                    )
                    agent_reply = (result or {}).get("output") or ""
                    status = (result or {}).get("status") or "continue"
                    _set_cached_agent_result(request_cache_key, agent_reply, status)
                    if call_id:
                        _set_last_call_agent_result(call_id, agent_reply, status)
                    logger.info(
                        "🤖 Agent completed (Vapi) call_id=%s status=%s reply_chars=%s duration_ms=%.1f",
                        call_id,
                        status,
                        len(agent_reply),
                        _elapsed_ms(agent_t0),
                    )
                except Exception as e:
                    logger.error(
                        "❌ Agent execution failed call_id=%s business_type=%s clinic_id=%s error=%s total_duration_ms=%.1f",
                        call_id,
                        business_type,
                        clinic.id,
                        e,
                        _elapsed_ms(request_t0),
                        exc_info=True,
                    )
                    agent_reply = "Üzgünüm, şu anda yanıt veremiyorum. Lütfen birazdan tekrar deneyin."
                    status = "error"
                finally:
                    user_call_context.reset(ctx_token)
            elif call_id:
                _set_last_call_agent_result(call_id, agent_reply, status)
        finally:
            if call_lock:
                call_lock.release()
                # Schedule cleanup asynchronously to avoid blocking the response
                asyncio.create_task(_cleanup_call_lock(call_id))
    else:
        cached_result = _get_cached_agent_result(request_cache_key)
        if cached_result:
            agent_reply, status = cached_result
            logger.info(
                "♻️ Reusing cached Vapi agent result without lock call_id=%s status=%s reply_chars=%s",
                call_id,
                status,
                len(agent_reply or ""),
            )
        elif call_id and _is_confirmation_only_input(user_input):
            last_result = _get_last_call_agent_result(call_id)
            if last_result:
                agent_reply, status = last_result
                _set_cached_agent_result(request_cache_key, agent_reply, status)
                logger.info(
                    "♻️ Reusing fresh prior Vapi result after lock timeout call_id=%s status=%s reply_chars=%s",
                    call_id,
                    status,
                    len(agent_reply or ""),
                )

    # NOTE: Redis history persistence was removed. Rely on Vapi-provided `messages` for continuity.

    if LOG_VAPI_RESPONSE_TEXT:
        logger.info(
            "🗣️ Agent reply preview call_id=%s status=%s response=%s",
            call_id,
            status,
            _safe_preview(agent_reply or "", LOG_VAPI_RESPONSE_MAX),
        )

    # Safety net: beauty salons should never trigger emergency transfers
    if status == "emergency" and business_type == "beauty":
        logger.info("🛡️ Emergency status suppressed for beauty call_id=%s clinic_id=%s", call_id, clinic.id)
        status = "continue"

    # Emergency: Handle call transfer to veterinarian (OpenAI-compatible tool_calls for Vapi)
    if status == "emergency":
        emergency_message = agent_reply or "Sizi hemen veteriner hekime bağlıyorum. Lütfen hatta kalın."

        logger.warning(
            "🚨 Emergency detected call_id=%s clinic=%s emergency_phone=%s",
            call_id,
            clinic.id,
            _safe_preview(emergency_phone, 32) if emergency_phone else "from_vapi_config",
        )

        transfer_args: dict = {}
        if emergency_phone:
            if _E164_RE.fullmatch(emergency_phone):
                transfer_args["destination"] = {"type": "number", "number": emergency_phone}
            else:
                logger.warning("⚠️ Emergency phone is not valid E.164: %s", _safe_preview(emergency_phone, 32))

        tool_call_id = f"call_{uuid.uuid4().hex}"
        tool_call = {
            "index": 0,
            "id": tool_call_id,
            "type": "function",
            "function": {
                "name": "transferCall",
                "arguments": json.dumps(transfer_args or {}, ensure_ascii=False),
            },
        }
        function_call_payload = _openai_tool_call_payload(
            function_name="transferCall",
            arguments=transfer_args,
            model=requested_model,
            content=emergency_message,
        )
        if LOG_VAPI_PAYLOAD:
            logger.info("📤 Vapi transferCall response: %s", json.dumps(function_call_payload, ensure_ascii=False))
        else:
            logger.info(
                "📤 Vapi transferCall response ready call_id=%s has_destination=%s total_duration_ms=%.1f",
                call_id,
                bool(transfer_args.get("destination")),
                _elapsed_ms(request_t0),
            )

        if stream:
            async def event_gen():
                stream_id = f"chatcmpl-{uuid.uuid4().hex}"
                created = int(time.time())
                # Establish assistant role
                yield _sse_format(
                    {
                        "id": stream_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": requested_model,
                        "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
                    }
                )
                if emergency_message:
                    yield _sse_format(
                        {
                            "id": stream_id,
                            "object": "chat.completion.chunk",
                            "created": created,
                            "model": requested_model,
                            "choices": [{"index": 0, "delta": {"content": emergency_message}, "finish_reason": None}],
                        }
                    )
                # Stream tool call in OpenAI-compatible format
                yield _sse_format(
                    {
                        "id": stream_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": requested_model,
                        "choices": [{"index": 0, "delta": {"tool_calls": [tool_call]}, "finish_reason": None}],
                    }
                )
                # Finalize with tool_calls finish_reason
                yield _sse_format(
                    {
                        "id": stream_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": requested_model,
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
                    }
                )
                yield "data: [DONE]\n\n"

            return StreamingResponse(event_gen(), media_type="text/event-stream")

        return JSONResponse(content=function_call_payload)

    # If Vapi requests streaming, return OpenAI-compatible SSE (even if we stream as a single chunk).
    if stream:
        stream_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())

        async def event_gen():
            # First chunk: establish assistant role
            yield _sse_format(
                {
                    "id": stream_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": requested_model,
                    "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
                }
            )
            # Second chunk: full content (single chunk streaming)
            yield _sse_format(
                {
                    "id": stream_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": requested_model,
                    "choices": [{"index": 0, "delta": {"content": agent_reply}, "finish_reason": None}],
                }
            )
            # Final chunk: finish
            yield _sse_format(
                {
                    "id": stream_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": requested_model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
            )
            yield "data: [DONE]\n\n"

        logger.info(
            "📤 Vapi outgoing response: streaming SSE call_id=%s id=%s status=%s chars=%s total_duration_ms=%.1f",
            call_id,
            stream_id,
            status,
            len(agent_reply or ""),
            _elapsed_ms(request_t0),
        )
        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )

    # Non-streaming OpenAI-style response
    response_payload = _openai_chat_completion_payload(agent_reply, model=requested_model)

    # Detailed logging: outgoing payload
    try:
        if LOG_VAPI_PAYLOAD:
            logger.info("📤 Vapi outgoing response: %s", json.dumps(response_payload, ensure_ascii=False))
        else:
            logger.info(
                "📤 Vapi outgoing response ready call_id=%s status=%s finish_reason=stop chars=%s total_duration_ms=%.1f",
                call_id,
                status,
                len(agent_reply or ""),
                _elapsed_ms(request_t0),
            )
    except Exception:
        logger.info("📤 Vapi outgoing response ready call_id=%s (failed to json.dumps)", call_id)

    return JSONResponse(content=response_payload)
