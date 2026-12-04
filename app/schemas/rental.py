from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..models.enums import BillingCycle, OrderStatus, PaymentMethod


class RentalItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: float = Field(gt=0)
    rental_rate: float | None = Field(default=None, ge=0)


class RentalItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_code: str
    product_name: str
    unit: str
    quantity: float
    dispatched_quantity: float
    returned_quantity: float
    outstanding_quantity: float
    undelivered_quantity: float
    rental_rate: float


class RentalOrderCreate(BaseModel):
    customer_id: int = Field(gt=0)
    site_id: int | None = Field(default=None, gt=0)
    site_name: str | None = Field(default=None, max_length=160)
    site_address: str | None = None
    start_date: date
    expected_return_date: date
    billing_cycle: BillingCycle = BillingCycle.DAILY
    total_square_feet: float = Field(gt=0)
    rate_per_sqft: float = Field(default=7, gt=0)
    security_deposit: float = Field(default=0, ge=0)
    advance_payment: float = Field(default=0, ge=0)
    advance_method: PaymentMethod = PaymentMethod.CASH
    notes: str | None = None
    items: list[RentalItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_order(self):
        if self.expected_return_date < self.start_date:
            raise ValueError("Expected return date cannot be before the start date")
        if not self.site_id and (not self.site_name or not self.site_address):
            raise ValueError("Select a site or enter the site name and address")
        product_ids = [item.product_id for item in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Each product can only appear once in a rental order")
        return self


class RentalOrderUpdate(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    site_id: int | None = Field(default=None, gt=0)
    site_name: str | None = Field(default=None, max_length=160)
    site_address: str | None = None
    start_date: date | None = None
    expected_return_date: date | None = None
    billing_cycle: BillingCycle | None = None
    total_square_feet: float | None = Field(default=None, gt=0)
    rate_per_sqft: float | None = Field(default=None, gt=0)
    security_deposit: float | None = Field(default=None, ge=0)
    notes: str | None = None
    items: list[RentalItemCreate] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_items(self):
        if self.items is not None:
            product_ids = [item.product_id for item in self.items]
            if len(product_ids) != len(set(product_ids)):
                raise ValueError("Each product can only appear once in a rental order")
        return self


class RentalOrderStatusUpdate(BaseModel):
    status: OrderStatus


class RentalOrderSummaryOut(BaseModel):
    id: int
    order_number: str
    customer_id: int
    customer_name: str
    customer_company: str | None
    site_name: str
    start_date: date
    expected_return_date: date
    status: OrderStatus
    billing_cycle: BillingCycle
    total_square_feet: float
    rate_per_sqft: float
    security_deposit: float
    estimated_amount: float
    rental_amount: float
    rent_paid: float
    outstanding_balance: float
    dispatch_count: int
    created_at: datetime


class RentalOrderDetailOut(RentalOrderSummaryOut):
    site_id: int | None
    site_address: str
    customer_phone: str
    notes: str | None
    items: list[RentalItemOut]
    deposit_paid: float
    refunds_paid: float
    return_count: int
    invoice_id: int | None
    can_edit: bool
    can_delete: bool
    can_cancel: bool
    can_dispatch: bool
    can_return: bool
    can_complete: bool
