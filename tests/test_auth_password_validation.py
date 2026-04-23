import pytest

from auth import UserManager
from fastapi_users import exceptions as fastapi_users_exceptions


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
