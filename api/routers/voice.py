import json
import logging
import os
import re
import time
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rate_limiting import limiter, VOICE_LIMIT
from agent import LangChainAgent
from context import user_call_context
from database import ConversationLog, find_clinic_by_twilio_number, find_user_by_phone, get_async_session
from langchain_core.messages import AIMessage, HumanMessage
from schemas import ClinicCtx

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Vapi Custom LLM"])

# ---- Logging controls (safe defaults for production) -------------------------
# NOTE: Vapi payload can contain highly sensitive info (SIP raw headers, emails, phones).
# Keep logging minimal by default; enable deep logs only when debugging.
LOG_VAPI_PAYLOAD = os.getenv("LOG_VAPI_PAYLOAD", "0") == "1"          # full payload (NOT recommended)
LOG_VAPI_MESSAGES = os.getenv("LOG_VAPI_MESSAGES", "0") == "1"        # messages transcript (recommended)
LOG_REDACT_PII = os.getenv("LOG_REDACT_PII", "1") != "0"              # redact emails/phones in logs
LOG_USER_INPUT_MAX = int(os.getenv("LOG_USER_INPUT_MAX", "200"))      # truncate user_input in summary logs


_EMAIL_RE = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b")
_E164_RE = re.compile(r"\+\d{10,15}")
_LONG_DIGITS_RE = re.compile(r"\b\d{10,16}\b")  # catch local-like numbers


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


def _extract_last_user_input(messages: list[dict]) -> str:
    """Get last user message content (more robust than messages[-1])."""
    if not messages:
        return ""
    for msg in reversed(messages):
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "").lower()
        if role == "user":
            return msg.get("content") or ""
    # fallback
    last = messages[-1] if isinstance(messages[-1], dict) else {}
    return last.get("content") or ""


# Agent'ı lazy loading ile yükle (import-time failure should not crash the app)
try:
    agent = LangChainAgent()
    logger.info("✅ LangChainAgent başarıyla yüklendi")
except Exception as e:
    logger.error(f"❌ LangChainAgent yüklenemedi: {e}", exc_info=True)
    agent = None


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
        content = msg.get("content") or ""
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
    
    # Extract call metadata with fallbacks for Vapi Web Call testing
    customer = call.get("customer") if isinstance(call.get("customer"), dict) else {}
    phone_number_obj = call.get("phone_number") if isinstance(call.get("phone_number"), dict) else {}

    caller_phone = customer.get("number")
    # Fallback for Web Call testing
    if not caller_phone:
        logger.warning("⚠️ Web Call detected: missing caller_phone. Using default test number.")
        caller_phone = "+905555555555"

    clinic_phone = phone_number_obj.get("number")
    # Fallback for Web Call testing
    if not clinic_phone:
        logger.warning("⚠️ Web Call detected: missing clinic_phone. Using default test number.")
        clinic_phone = "+908502425452"

    # Extract latest user input from messages[-1]
    messages = payload.get("messages") if isinstance(payload, dict) else None
    messages = messages if isinstance(messages, list) else []
    user_input = _extract_last_user_input(messages)

    requested_model = payload.get("model") if isinstance(payload, dict) else None
    requested_model = requested_model if isinstance(requested_model, str) and requested_model else "gpt-4o"
    stream = bool(payload.get("stream")) if isinstance(payload, dict) else False

    logger.info(
        "📞 Vapi call_id=%s caller_phone=%s clinic_phone=%s user_input=%s",
        call_id,
        _safe_preview(caller_phone or "", 64),
        _safe_preview(clinic_phone or "", 64),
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
                content = m.get("content") or ""
                if not content:
                    continue
                compact.append({"role": role, "content": _safe_preview(content, 500)})
            logger.info("🗣️ Vapi transcript (redacted=%s): %s", LOG_REDACT_PII, json.dumps(compact, ensure_ascii=False))
        except Exception as e:
            logger.warning("⚠️ Failed to log Vapi transcript: %s", e, exc_info=True)

    if agent is None:
        logger.error("❌ LangChainAgent not initialized; cannot serve Vapi request")
        return _fallback_openai_json(
            "Üzgünüm, şu anda teknik bir sorun yaşıyorum. Lütfen birazdan tekrar deneyin.",
            model=requested_model,
        )

    if not call_id or not isinstance(call_id, str):
        logger.error("❌ Missing/invalid call.id in Vapi payload")
        return _fallback_openai_json(
            "Üzgünüm, arama bilgilerinizi alamadım. Lütfen tekrar deneyin.",
            model=requested_model,
        )

    if not clinic_phone:
        logger.error("❌ Missing clinic phone number (call.phone_number.number) in Vapi payload")
        return _fallback_openai_json(
            "Üzgünüm, klinik bilgisi bulunamadı. Lütfen tekrar deneyin.",
            model=requested_model,
        )
    
    # Resolve clinic (tenant) by phone number
    clinic_model = None
    try:
        clinic_model = await find_clinic_by_twilio_number(db, clinic_phone)
    except Exception as e:
        logger.error(f"❌ Clinic lookup failed for clinic_phone={clinic_phone}: {e}", exc_info=True)

    if not clinic_model:
        logger.error("❌ No clinic found for clinic_phone=%s", clinic_phone)
        return _fallback_openai_json(
            "Üzgünüm, şu an size yardımcı olamıyorum. Lütfen birazdan tekrar deneyin.",
            model=requested_model,
        )

    clinic = ClinicCtx(
        id=str(clinic_model.id),
        name=clinic_model.name,
        slug=clinic_model.slug,
        phone_number=clinic_model.twilio_phone_number,
        working_hours_start=clinic_model.working_hours_start.hour,
        working_hours_end=clinic_model.working_hours_end.hour,
        appointment_duration_minutes=clinic_model.appointment_duration_minutes,
        timezone=clinic_model.timezone,
        calendar_id=clinic_model.google_calendar_id,
    )

    # Identify user (if possible)
    user = None
    try:
        user = await find_user_by_phone(db, caller_phone, clinic_id=int(clinic.id)) if caller_phone else None
    except Exception as e:
        logger.warning(f"⚠️ find_user_by_phone failed caller_phone={caller_phone} clinic_id={clinic.id}: {e}")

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
                long_term_memory = "\n".join([f"- {l.summary}" for l in logs if getattr(l, "summary", None)])
        except Exception as e:
            logger.warning(f"⚠️ ConversationLog query failed: {e}", exc_info=True)

    # ContextVar for tools
    ctx_token = user_call_context.set({"caller_phone": caller_phone, "call_sid": call_id})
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
        logger.info("🤖 Agent running (Vapi)...")
        result = await agent.run(
            user_input=user_input,
            clinic=clinic,
            chat_history=chat_history,
            long_term_memory=long_term_memory,
            user_context=json.dumps(user_context_payload, ensure_ascii=False),
        )
        agent_reply = (result or {}).get("output") or ""
        status = (result or {}).get("status") or "continue"
    except Exception as e:
        logger.error(f"❌ Agent execution failed: {e}", exc_info=True)
        agent_reply = "Üzgünüm, şu anda yanıt veremiyorum. Lütfen birazdan tekrar deneyin."
        status = "error"
    finally:
        user_call_context.reset(ctx_token)

    # NOTE: Redis history persistence was removed. Rely on Vapi-provided `messages` for continuity.

    # Emergency marker
    if status == "emergency" and agent_reply:
        agent_reply = f"{agent_reply} [TRANSFER_CALL]"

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

        logger.info("📤 Vapi outgoing response: streaming SSE (id=%s, chars=%s)", stream_id, len(agent_reply or ""))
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
        logger.info("📤 Vapi outgoing response: %s", json.dumps(response_payload, ensure_ascii=False))
    except Exception:
        logger.info("📤 Vapi outgoing response ready (failed to json.dumps)")

    return JSONResponse(content=response_payload)