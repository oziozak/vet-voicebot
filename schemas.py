import uuid
from typing import Optional
from fastapi_users import schemas

# Bir kullanıcı bilgisini okurken hangi alanların gösterileceğini tanımlar
# Örneğin, şifre alanı (hashed_password) burada yoktur, bu da güvenliği sağlar.
class UserRead(schemas.BaseUser[uuid.UUID]):
    # database.py'daki User modelimize eklediğimiz ekstra alanları buraya da ekliyoruz
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role : str

# Yeni bir kullanıcı oluştururken hangi alanların gerekli olduğunu belirtir
class UserCreate(schemas.BaseUserCreate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: Optional[str] = "personel"

# Bir kullanıcıyı güncellerken hangi alanların değiştirilebileceğini belirtir
class UserUpdate(schemas.BaseUserUpdate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: Optional[str] = None