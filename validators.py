# validators.py - Input validation utilities
"""
Reusable validators for API input validation.
Prevents malformed data from entering the system.
"""
import re
from datetime import datetime
from typing import Annotated, Optional
from pydantic import Field, field_validator, BeforeValidator
from fastapi import Path, Query


# =============================================================================
# REGEX PATTERNS
# =============================================================================

# Date format: YYYY-MM-DD
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Time format: HH:MM (24-hour)
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Clinic slug: lowercase alphanumeric and hyphens
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# Phone number: E.164 format or local Turkish format
PHONE_PATTERN = re.compile(r"^(\+?[1-9]\d{9,14}|0[1-9]\d{9})$")

# Safe string: no special characters that could cause issues
SAFE_STRING_PATTERN = re.compile(r"^[^<>\"';&|`$\\]+$")


# =============================================================================
# VALIDATION FUNCTIONS
# =============================================================================

def validate_date_format(value: str) -> str:
    """
    Validate date string is in YYYY-MM-DD format and is a valid date.
    """
    if not value:
        raise ValueError("Date is required")
    
    value = value.strip()
    
    if not DATE_PATTERN.match(value):
        raise ValueError("Date must be in YYYY-MM-DD format")
    
    # Verify it's a valid date
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Invalid date: {value}")
    
    return value


def validate_time_format(value: str) -> str:
    """
    Validate time string is in HH:MM format (24-hour).
    """
    if not value:
        raise ValueError("Time is required")
    
    value = value.strip()
    
    if not TIME_PATTERN.match(value):
        raise ValueError("Time must be in HH:MM format (24-hour)")
    
    return value


def validate_clinic_slug(value: str) -> str:
    """
    Validate clinic slug is alphanumeric with hyphens only.
    """
    if not value:
        raise ValueError("Clinic slug is required")
    
    value = value.strip().lower()
    
    if len(value) > 50:
        raise ValueError("Clinic slug must be 50 characters or less")
    
    if not SLUG_PATTERN.match(value):
        raise ValueError("Clinic slug must contain only lowercase letters, numbers, and hyphens")
    
    return value


def validate_event_id(value: str) -> str:
    """
    Validate event/appointment ID.
    """
    if not value:
        raise ValueError("Event ID is required")
    
    value = value.strip()
    
    if len(value) > 255:
        raise ValueError("Event ID must be 255 characters or less")
    
    # Basic safety check - no path traversal or special chars
    if ".." in value or "/" in value or "\\" in value:
        raise ValueError("Invalid event ID format")
    
    return value


def validate_phone_number(value: Optional[str]) -> Optional[str]:
    """
    Validate and normalize phone number.
    Returns None if empty, raises error if invalid format.
    """
    if not value:
        return None
    
    # Remove spaces, dashes, parentheses
    value = re.sub(r"[\s\-\(\)]", "", value.strip())
    
    if not value:
        return None
    
    if not PHONE_PATTERN.match(value):
        raise ValueError("Invalid phone number format. Use E.164 format (e.g., +905551234567) or local format (e.g., 05551234567)")
    
    return value


def validate_safe_string(value: str, field_name: str = "Field", max_length: int = 255) -> str:
    """
    Validate string is safe (no injection characters) and within length limit.
    """
    if not value:
        raise ValueError(f"{field_name} is required")
    
    value = value.strip()
    
    if len(value) > max_length:
        raise ValueError(f"{field_name} must be {max_length} characters or less")
    
    if not SAFE_STRING_PATTERN.match(value):
        raise ValueError(f"{field_name} contains invalid characters")
    
    return value


def validate_name(value: str, field_name: str = "Name") -> str:
    """
    Validate a name field (pet name, owner name, etc.)
    """
    return validate_safe_string(value, field_name, max_length=100)


def validate_service_name(value: str) -> str:
    """
    Validate service name.
    """
    return validate_safe_string(value, "Service name", max_length=200)


# =============================================================================
# PYDANTIC FIELD TYPES (Annotated)
# =============================================================================
# Use these in Pydantic models for automatic validation

# Date field with validation
ValidatedDate = Annotated[str, BeforeValidator(validate_date_format)]

# Time field with validation
ValidatedTime = Annotated[str, BeforeValidator(validate_time_format)]

# Phone number with validation (optional)
ValidatedPhone = Annotated[Optional[str], BeforeValidator(validate_phone_number)]

# Name fields with validation
ValidatedName = Annotated[str, Field(min_length=1, max_length=100)]

# Service name with validation
ValidatedServiceName = Annotated[str, Field(min_length=1, max_length=200)]


# =============================================================================
# FASTAPI PATH/QUERY PARAMETER TYPES
# =============================================================================
# Use these in endpoint function signatures

# Clinic slug path parameter
ClinicSlugPath = Annotated[
    str,
    Path(
        description="Clinic identifier (slug)",
        min_length=1,
        max_length=50,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        examples=["klinik-a", "istanbul-vet", "ankara-pet"]
    )
]

# Event ID path parameter
EventIdPath = Annotated[
    str,
    Path(
        description="Event/Appointment ID",
        min_length=1,
        max_length=255,
    )
]

# Date query parameter
DateQuery = Annotated[
    str,
    Query(
        description="Date in YYYY-MM-DD format",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        examples=["2024-01-15", "2024-12-31"]
    )
]

# Pagination parameters
PageQuery = Annotated[
    int,
    Query(
        description="Page number",
        ge=1,
        le=1000,
    )
]

LimitQuery = Annotated[
    int,
    Query(
        description="Items per page",
        ge=1,
        le=100,
    )
]
