from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DispatchItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: float = Field(gt=0)


class DispatchCreate(BaseModel):
    rental_order_id: int = Field(gt=0)
    dispatch_date: date
    vehicle_number: str = Field(min_length=1, max_length=50)
    driver_name: str = Field(min_length=1, max_length=120)
    delivery_notes: str | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)
    items: list[DispatchItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_items(self):
        product_ids = [item.product_id for item in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Each product can only appear once in a dispatch")
        return self


class DispatchItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    unit: str
    quantity: float


class DispatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dispatch_number: str
    rental_order_id: int
    order_number: str
    dispatch_date: date
    vehicle_number: str
    driver_name: str
    delivery_notes: str | None
    total_quantity: float
    items: list[DispatchItemOut]
    created_at: datetime
