from typing import Optional
from fastapi_users import schemas

class UserRead(schemas.BaseUser[int]):
    role: str
    full_name: Optional[str]

class UserCreate(schemas.BaseUserCreate):
    role: str = "CITIZEN"
    full_name: Optional[str] = None

class UserUpdate(schemas.BaseUserUpdate):
    role: Optional[str] = None
    full_name: Optional[str] = None
