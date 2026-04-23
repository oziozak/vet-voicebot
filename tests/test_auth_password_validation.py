import pytest

from auth import UserManager
from database import User
from fastapi_users import exceptions as fastapi_users_exceptions
from fastapi_users.password import PasswordHelper


@pytest.mark.asyncio
async def test_user_manager_rejects_short_passwords():
    user_manager = UserManager(user_db=object())

    with pytest.raises(fastapi_users_exceptions.InvalidPasswordException) as exc_info:
        await user_manager.validate_password("1234567", user={})

    assert exc_info.value.reason == "Şifre en az 8 karakter olmalıdır."


@pytest.mark.asyncio
async def test_user_manager_accepts_eight_character_password():
    user_manager = UserManager(user_db=object())

    await user_manager.validate_password("12345678", user={})


@pytest.mark.asyncio
async def test_user_manager_rejects_reusing_existing_password():
    password_helper = PasswordHelper()
    user = User(
        email="existing@example.com",
        hashed_password=password_helper.hash("samepass1"),
        is_active=True,
        is_superuser=False,
        is_verified=True,
    )
    user_manager = UserManager(user_db=object())

    with pytest.raises(fastapi_users_exceptions.InvalidPasswordException) as exc_info:
        await user_manager.validate_password("samepass1", user=user)

    assert exc_info.value.reason == "Yeni şifre mevcut şifre ile aynı olamaz."
