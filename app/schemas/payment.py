from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from ..models.enums import PaymentMethod, PaymentType


class PaymentCreate(BaseModel):
    rental_order_id: int = Field(gt=0)
    amount: float = Field(gt=0)
    payment_type: PaymentType
    payment_method: PaymentMethod
    payment_date: date
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    receipt_number: str
    customer_id: int
    customer_name: str
    rental_order_id: int
    order_number: str
    amount: float
    payment_type: PaymentType
    payment_method: PaymentMethod
    payment_date: date
    reference_number: str | None
    notes: str | None
    created_at: datetime


class PaymentSummaryOut(BaseModel):
    total_collected: float
    rental_income: float
    security_deposits: float
    refunds: float
    payment_count: int


class ReceiptCompanyOut(BaseModel):
    name: str
    address: str
    phone: str
    email: str
    gstin: str


class PaymentReceiptOut(BaseModel):
    receipt_number: str
    payment_date: date
    customer_name: str
    customer_company: str | None
    customer_phone: str
    order_number: str
    site_name: str
    payment_type: PaymentType
    payment_method: PaymentMethod
    amount: float
    amount_in_words: str
    reference_number: str | None
    notes: str | None
    order_rental_amount: float
    order_rent_paid: float
    order_outstanding: float
    company: ReceiptCompanyOut
