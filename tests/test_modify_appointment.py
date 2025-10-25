"""
Test suite for modify_appointment functionality
"""
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch, MagicMock
from tools.appointments import modify_appointment
from schemas import ClinicCtx


@pytest.fixture
def mock_clinic():
    """Mock clinic context"""
    return ClinicCtx(
        id="1",
        name="Test Veteriner Kliniği",
        slug="test-clinic",
        calendar_id="test@calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        slot_minutes=30,
        appointment_duration_minutes=30
    )


@pytest.fixture
def sample_event():
    """Sample Google Calendar event"""
    start_time = datetime.now() + timedelta(days=1)
    end_time = start_time + timedelta(minutes=30)
    
    return {
        'id': 'test-event-123',
        'summary': 'Pamuk - Kontrol Randevusu',
        'description': 'Sahip: Ozan Özak (test@example.com)\nHayvan: Pamuk',
        'start': {'dateTime': start_time.isoformat()},
        'end': {'dateTime': end_time.isoformat()}
    }


class TestModifyAppointment:
    """Test cases for modify_appointment tool"""
    
    @pytest.mark.asyncio
    async def test_successful_modification(self, mock_clinic, sample_event):
        """Test successful appointment modification"""
        
        old_date = "2025-10-26"
        old_time = "11:00"
        new_date = "2025-10-26"
        new_time = "14:00"
        owner_email = "test@example.com"
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event])), \
             patch('tools.appointments.svc.check_availability', new=AsyncMock(return_value=True)), \
             patch('tools.appointments.calendar_client.update_calendar_event', new=AsyncMock(return_value=sample_event)), \
             patch('tools.appointments.database.SessionLocal') as mock_session, \
             patch('tools.appointments.sms_to_owner', new=AsyncMock()), \
             patch('tools.appointments.asyncio.create_task'):
            
            mock_context.get.return_value = mock_clinic
            
            # Mock database session
            mock_db = AsyncMock()
            mock_session.return_value.__aenter__.return_value = mock_db
            mock_appointment = MagicMock()
            mock_result = MagicMock()
            mock_result.unique.return_value.scalar_one_or_none.return_value = mock_appointment
            mock_db.execute.return_value = mock_result
            
            result = await modify_appointment(
                owner_email=owner_email,
                current_date=old_date,
                current_time=old_time,
                new_date=new_date,
                new_time=new_time
            )
            
            assert "başarıyla" in result.lower()
            assert "14:00" in result or "14.00" in result
    
    
    @pytest.mark.asyncio
    async def test_appointment_not_found(self, mock_clinic):
        """Test when original appointment is not found"""
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[])):
            
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="2025-10-26",
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "bulunamadı" in result.lower()
    
    
    @pytest.mark.asyncio
    async def test_multiple_appointments_found(self, mock_clinic, sample_event):
        """Test when multiple appointments match the criteria"""
        
        event2 = sample_event.copy()
        event2['id'] = 'test-event-456'
        event2['summary'] = 'Boncuk - Aşı Randevusu'
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event, event2])):
            
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="2025-10-26",
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "birden fazla" in result.lower()
            assert "Pamuk" in result or "pamuk" in result
    
    
    @pytest.mark.asyncio
    async def test_new_slot_unavailable_with_alternative(self, mock_clinic, sample_event):
        """Test when new slot is unavailable but alternative is found"""
        
        alternative_start = datetime.now() + timedelta(days=1, minutes=30)
        alternative_end = alternative_start + timedelta(minutes=30)
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event])), \
             patch('tools.appointments.svc.check_availability', new=AsyncMock(return_value=False)), \
             patch('tools.appointments.svc.find_next_available_slot', 
                   new=AsyncMock(return_value=(alternative_start, alternative_end))):
            
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="2025-10-26",
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "dolu" in result.lower()
            assert "uygun" in result.lower()
    
    
    @pytest.mark.asyncio
    async def test_new_slot_unavailable_no_alternative(self, mock_clinic, sample_event):
        """Test when new slot is unavailable and no alternative found"""
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event])), \
             patch('tools.appointments.svc.check_availability', new=AsyncMock(return_value=False)), \
             patch('tools.appointments.svc.find_next_available_slot', new=AsyncMock(return_value=None)):
            
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="2025-10-26",
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "dolu" in result.lower()
            assert "başka bir zaman" in result.lower()
    
    
    @pytest.mark.asyncio
    async def test_invalid_date_format(self, mock_clinic):
        """Test with invalid date format"""
        
        with patch('tools.appointments.clinic_context') as mock_context:
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="26-10-2025",  # Wrong format
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "hatalı" in result.lower() or "format" in result.lower()
    
    
    @pytest.mark.asyncio
    async def test_google_calendar_update_failure(self, mock_clinic, sample_event):
        """Test when Google Calendar update fails"""
        
        with patch('tools.appointments.clinic_context') as mock_context, \
             patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event])), \
             patch('tools.appointments.svc.check_availability', new=AsyncMock(return_value=True)), \
             patch('tools.appointments.calendar_client.update_calendar_event', new=AsyncMock(return_value=None)):
            
            mock_context.get.return_value = mock_clinic
            
            result = await modify_appointment(
                owner_email="test@example.com",
                current_date="2025-10-26",
                current_time="11:00",
                new_date="2025-10-26",
                new_time="14:00"
            )
            
            assert "hata" in result.lower()


@pytest.mark.asyncio
async def test_database_update_continues_on_error(mock_clinic, sample_event):
    """Test that process continues even if database update fails"""
    
    with patch('tools.appointments.clinic_context') as mock_context, \
         patch('tools.appointments.svc.find_future_events', new=AsyncMock(return_value=[sample_event])), \
         patch('tools.appointments.svc.check_availability', new=AsyncMock(return_value=True)), \
         patch('tools.appointments.calendar_client.update_calendar_event', new=AsyncMock(return_value=sample_event)), \
         patch('tools.appointments.database.SessionLocal') as mock_session, \
         patch('tools.appointments.sms_to_owner', new=AsyncMock()), \
         patch('tools.appointments.asyncio.create_task'):
        
        mock_context.get.return_value = mock_clinic
        
        # Mock database to raise error
        mock_db = AsyncMock()
        mock_session.return_value.__aenter__.return_value = mock_db
        mock_db.execute.side_effect = Exception("DB Error")
        
        result = await modify_appointment(
            owner_email="test@example.com",
            current_date="2025-10-26",
            current_time="11:00",
            new_date="2025-10-26",
            new_time="14:00"
        )
        
        # Should still succeed as Google Calendar update was successful
        assert "başarıyla" in result.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

