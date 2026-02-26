"""
Signed rebooking token utilities.

Uses python-jose (already a transitive dependency via FastAPI-Users) to
sign and verify short-lived JWT tokens embedded in SMS rebooking links.
"""
import datetime

from jose import JWTError, jwt

from settings import settings

ALGORITHM = "HS256"


class InvalidTokenError(Exception):
    """Raised when a rebooking token fails signature verification or is otherwise invalid."""


def sign_rebooking_token(
    *,
    jti: str,
    patient_user_id: str,
    clinic_id: int,
    appointment_id: int,
    expires_hours: int = 72,
) -> str:
    """Return a signed JWT string to embed in an SMS rebooking link."""
    payload = {
        "jti": jti,
        "sub": patient_user_id,
        "clinic_id": clinic_id,
        "appointment_id": appointment_id,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=expires_hours),
    }
    return jwt.encode(payload, settings.REBOOKING_SECRET, algorithm=ALGORITHM)


def verify_rebooking_token(token: str) -> dict:
    """
    Decode and verify a signed rebooking token.

    Returns the claims dict on success.
    Raises InvalidTokenError on any failure (expired, wrong signature, malformed).
    """
    try:
        return jwt.decode(token, settings.REBOOKING_SECRET, algorithms=[ALGORITHM])
    except JWTError as e:
        raise InvalidTokenError(str(e)) from e
