import pytest
from tools.tool_schemas import AppointmentCreateInput, ModifyAppointmentInput, FindCancellationInput

def test_create_input_coerces_natural_language():
    data = AppointmentCreateInput(
        appointment_date="yarın",
        appointment_time="öğleden sonra 3",
        pet_name="Pamuk",
        service="Muayene",
        owner_email="test@example.com",
    )
    assert data.appointment_date.count("-") == 2  # YYYY-MM-DD
    assert data.appointment_time == "15:00"

def test_modify_input_coerces_natural_language():
    payload = ModifyAppointmentInput(
        owner_email="test@example.com",
        current_date="bugün",
        current_time="14.30",
        new_date="haftaya salı",
        new_time="2 buçuk",
    )
    assert payload.current_time == "14:30"
    assert payload.new_time == "02:30"
    assert payload.current_date.count("-") == 2
    assert payload.new_date.count("-") == 2

def test_find_cancellation_input_coerces_optional_fields():
    payload = FindCancellationInput(
        owner_email="test@example.com",
        appointment_date="17 ağustos",
        appointment_time="akşam 8",
    )
    assert payload.appointment_time == "20:00"
    assert payload.appointment_date.count("-") == 2
