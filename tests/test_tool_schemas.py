import pytest

from tools.tool_schemas import AppointmentCreateInput


def test_appointment_create_allows_none_pet_name():
    data = AppointmentCreateInput(
        appointment_date="2025-10-20",
        appointment_time="14:00",
        pet_name=None,
        service="Sac Kesimi",
        owner_name="Test User",
    )
    assert data.pet_name is None


def test_appointment_create_accepts_missing_optional_fields():
    data = AppointmentCreateInput(
        appointment_date="2025-10-20",
        appointment_time="14:00",
        pet_name=None,
        service="Aşı",
    )
    assert data.owner_email is None
    assert data.owner_phone is None
