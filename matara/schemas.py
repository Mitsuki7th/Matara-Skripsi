from pydantic import BaseModel, Field, field_validator
from .config import MAX_USER_CHARS


class RegisterBody(BaseModel):
    username: str = Field(min_length=3,max_length=30,pattern=r'^[A-Za-z0-9_]+$')
    name: str = Field(min_length=1,max_length=60)
    grade: int = Field(ge=4,le=6)
    password: str = Field(min_length=8,max_length=128)

    @field_validator('name')
    @classmethod
    def clean_name(cls,v):
        if not v.strip():raise ValueError('Nama tidak boleh kosong.')
        return v.strip()


class LoginBody(BaseModel):
    username: str = Field(min_length=1,max_length=30)
    password: str = Field(min_length=1,max_length=128)


class SessionBody(BaseModel):
    session_id: str = Field(min_length=36,max_length=36)


class ChatBody(SessionBody):
    message: str = Field(min_length=1,max_length=MAX_USER_CHARS)
