import asyncio
import datetime
import json
import logging

from sqlalchemy import select

from database import PendingNotification, SessionLocal
from services.verimor_sms import send_sms as verimor_send_sms

logger = logging.getLogger(__name__)

MAX_SMS_ATTEMPTS = 3


def _now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def enqueue_sms_notification(*, event_type: str, to_number: str, body: str) -> None:
    payload = {"to_number": to_number, "body": body}
    async with SessionLocal() as db:
        row = PendingNotification(
            channel="sms",
            event_type=event_type,
            payload_json=json.dumps(payload, ensure_ascii=False),
            attempts=0,
            next_retry_at=_now_utc(),
            status="pending",
        )
        db.add(row)
        await db.commit()


async def process_pending_sms_notifications(batch_size: int = 50) -> int:
    """
    Retry pending/failed SMS notifications. Returns count of processed rows.
    """
    processed = 0
    now = _now_utc()
    async with SessionLocal() as db:
        result = await db.execute(
            select(PendingNotification)
            .where(
                PendingNotification.channel == "sms",
                PendingNotification.status.in_(["pending", "failed"]),
                PendingNotification.next_retry_at <= now,
                PendingNotification.attempts < MAX_SMS_ATTEMPTS,
            )
            .order_by(PendingNotification.next_retry_at.asc())
            .limit(batch_size)
        )
        rows = result.scalars().all()
        for row in rows:
            processed += 1
            try:
                payload = json.loads(row.payload_json)
                to_number = payload.get("to_number")
                body = payload.get("body")
                ok = await asyncio.to_thread(verimor_send_sms, to_number, body)
            except Exception:
                ok = False

            row.attempts = int(row.attempts or 0) + 1
            row.updated_at = now
            if ok:
                row.status = "sent"
                row.next_retry_at = now
            else:
                if row.attempts >= MAX_SMS_ATTEMPTS:
                    row.status = "failed"
                else:
                    row.status = "pending"
                    row.next_retry_at = now + datetime.timedelta(minutes=2 ** (row.attempts - 1))

        if processed:
            await db.commit()
    if processed:
        logger.info("notification_worker processed %s sms rows", processed)
    return processed
