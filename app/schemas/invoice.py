from datetime import date, datetime

from pydantic import BaseModel, Field

from ..models.enums import BillingCycle, OrderStatus


class InvoiceCreate(BaseModel):
    rental_order_id: int = Field(gt=0)
    invoice_date: date
    notes: str | None = None


class InvoiceRefresh(BaseModel):
    invoice_date: date | None = None
    notes: str | None = None


class InvoiceLineOut(BaseModel):
    product_id: int
    product_name: str
    quantity: float
    quantity_unit: str = "unit"
    start_date: date
    end_date: date
    billing_units: int
    unit_label: str
    rate: float
    amount: float


class InvoiceCompanyOut(BaseModel):
    name: str
    address: str
    phone: str
    email: str
    gstin: str


class InvoiceOut(BaseModel):
    id: int
    invoice_number: str
    rental_order_id: int
    order_number: str
    customer_id: int
    customer_name: str
    customer_company: str | None
    customer_phone: str
    customer_address: str | None
    customer_gst: str | None
    site_name: str
    site_address: str
    order_status: OrderStatus
    billing_cycle: BillingCycle
    invoice_date: date
    period_start: date | None
    period_end: date | None
    line_items: list[InvoiceLineOut]
    rental_amount: float
    rent_paid: float
    balance_due: float
    payment_status: str
    security_deposit: float
    notes: str | None
    created_at: datetime
    company: InvoiceCompanyOut
