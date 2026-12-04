from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SiteBase(BaseModel):
    customer_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(min_length=1)
    contact_person: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("name", "address")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class SiteCreate(SiteBase):
    pass


class SiteUpdate(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    address: str | None = Field(default=None, min_length=1)
    contact_person: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=30)


class SiteOut(SiteBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_name: str
    created_at: datetime
