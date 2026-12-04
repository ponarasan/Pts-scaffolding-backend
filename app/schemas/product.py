from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(min_length=1, max_length=100)
    description: str | None = None
    unit: str = Field(default="Pieces", min_length=1, max_length=40)
    total_quantity: float = Field(gt=0)
    rental_rate: float = Field(ge=0)

    @field_validator("name", "category", "unit")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class ProductCreate(ProductBase):
    product_code: str | None = Field(default=None, max_length=40)


class ProductUpdate(BaseModel):
    product_code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=40)
    total_quantity: float | None = Field(default=None, gt=0)
    rental_rate: float | None = Field(default=None, ge=0)


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_code: str
    available_quantity: float
    rented_quantity: float
    damaged_quantity: float
    missing_quantity: float
    created_at: datetime


class InventorySummaryOut(BaseModel):
    product_count: int
    total_quantity: float
    available_quantity: float
    rented_quantity: float
    damaged_quantity: float
    missing_quantity: float
