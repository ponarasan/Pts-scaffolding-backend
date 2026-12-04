from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ReturnItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    good_quantity: float = Field(default=0, ge=0)
    damaged_quantity: float = Field(default=0, ge=0)
    missing_quantity: float = Field(default=0, ge=0)
    notes: str | None = None

    @field_validator("good_quantity", "damaged_quantity", "missing_quantity")
    @classmethod
    def whole_or_decimal(cls, value: float) -> float:
        if value < 0:
            raise ValueError("Quantity cannot be negative")
        return value

    @model_validator(mode="after")
    def validate_total(self):
        if self.good_quantity + self.damaged_quantity + self.missing_quantity <= 0:
            raise ValueError("Enter a return quantity for at least one condition")
        return self


class MaterialReturnCreate(BaseModel):
    rental_order_id: int = Field(gt=0)
    return_date: date
    notes: str | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)
    items: list[ReturnItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_items(self):
        product_ids = [item.product_id for item in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Each product can only appear once in a return")
        if not any(
            item.good_quantity + item.damaged_quantity + item.missing_quantity > 0
            for item in self.items
        ):
            raise ValueError("Enter at least one return quantity")
        return self


class ReturnItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    unit: str
    quantity: float
    good_quantity: float
    damaged_quantity: float
    missing_quantity: float
    notes: str | None


class MaterialReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    return_number: str
    rental_order_id: int
    order_number: str
    return_date: date
    notes: str | None
    total_quantity: float
    items: list[ReturnItemOut]
    created_at: datetime
