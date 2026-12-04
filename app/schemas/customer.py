from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class CustomerBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    company_name: str | None = Field(default=None, max_length=160)
    phone: str = Field(min_length=3, max_length=30)
    email: EmailStr | None = None
    gst_number: str | None = Field(default=None, max_length=40)
    address: str | None = None

    @field_validator("name", "phone")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    company_name: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None
    gst_number: str | None = Field(default=None, max_length=40)
    address: str | None = None


class CustomerOut(CustomerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    created_at: datetime


class CustomerOptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    company_name: str | None = None
    phone: str
