import uuid

import pytest

from services.token_utils import (
    InvalidTokenError,
    sign_rebooking_token,
    verify_rebooking_token,
)
from settings import settings


def test_sign_and_verify_rebooking_token_roundtrip(monkeypatch):
    monkeypatch.setattr(settings, "REBOOKING_SECRET", "test-rebooking-secret")

    jti = str(uuid.uuid4())
    patient_user_id = str(uuid.uuid4())
    token = sign_rebooking_token(
        jti=jti,
        patient_user_id=patient_user_id,
        clinic_id=42,
        appointment_id=9001,
        expires_hours=1,
    )

    claims = verify_rebooking_token(token)

    assert claims["jti"] == jti
    assert claims["sub"] == patient_user_id
    assert claims["clinic_id"] == 42
    assert claims["appointment_id"] == 9001
    assert "exp" in claims


def test_verify_rebooking_token_rejects_wrong_signature(monkeypatch):
    monkeypatch.setattr(settings, "REBOOKING_SECRET", "signing-secret")
    token = sign_rebooking_token(
        jti=str(uuid.uuid4()),
        patient_user_id=str(uuid.uuid4()),
        clinic_id=7,
        appointment_id=101,
    )

    monkeypatch.setattr(settings, "REBOOKING_SECRET", "different-secret")
    with pytest.raises(InvalidTokenError):
        verify_rebooking_token(token)


def test_verify_rebooking_token_rejects_malformed_token(monkeypatch):
    monkeypatch.setattr(settings, "REBOOKING_SECRET", "test-rebooking-secret")

    with pytest.raises(InvalidTokenError):
        verify_rebooking_token("this-is-not-a-jwt")


def test_verify_rebooking_token_rejects_expired_token(monkeypatch):
    monkeypatch.setattr(settings, "REBOOKING_SECRET", "test-rebooking-secret")
    token = sign_rebooking_token(
        jti=str(uuid.uuid4()),
        patient_user_id=str(uuid.uuid4()),
        clinic_id=12,
        appointment_id=345,
        expires_hours=-1,
    )

    with pytest.raises(InvalidTokenError):
        verify_rebooking_token(token)


def test_verify_rebooking_token_allows_expired_when_requested(monkeypatch):
    monkeypatch.setattr(settings, "REBOOKING_SECRET", "test-rebooking-secret")
    token = sign_rebooking_token(
        jti="expired-jti-allowed",
        patient_user_id="user-123",
        clinic_id=1,
        appointment_id=42,
        expires_hours=-1,
    )

    claims = verify_rebooking_token(token, allow_expired=True)

    assert claims["jti"] == "expired-jti-allowed"
    assert claims["appointment_id"] == 42
