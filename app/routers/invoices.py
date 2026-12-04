from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.enums import OrderStatus, PaymentType
from ..models.invoice import Invoice
from ..models.rental import RentalItem, RentalOrder
from ..schemas.invoice import (
    InvoiceCompanyOut,
    InvoiceCreate,
    InvoiceLineOut,
    InvoiceOut,
    InvoiceRefresh,
)
from ..schemas.rental import RentalOrderSummaryOut
from ..services.billing import (
    billing_lines_as_json,
    calculate_rental_charges,
    get_order_financials,
)
from ..services.company import company_details
from ..services.money import as_decimal, round_money
from ..services.order_data import build_order_summary
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number

router = APIRouter(
    prefix="/invoices", tags=["Invoices"], dependencies=[Depends(get_current_user)]
)


def _invoice_options():
    return (
        selectinload(Invoice.customer),
        selectinload(Invoice.order).selectinload(RentalOrder.payments),
    )


def _get_invoice(db: Session, invoice_id: int) -> Invoice:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(*_invoice_options())
    )
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


def _invoice_out(invoice: Invoice) -> InvoiceOut:
    order = invoice.order
    rent_paid = sum(
        (
            as_decimal(payment.amount)
            for payment in order.payments
            if payment.payment_type in (PaymentType.ADVANCE, PaymentType.RENTAL)
        ),
        start=as_decimal(0),
    )
    rent_paid = round_money(rent_paid)
    rental_amount = as_decimal(invoice.rental_amount)
    balance = round_money(max(as_decimal(0), rental_amount - rent_paid))
    if rent_paid <= 0:
        payment_status = "Unpaid"
    elif rent_paid >= rental_amount:
        payment_status = "Paid"
    else:
        payment_status = "Partially Paid"

    return InvoiceOut(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        rental_order_id=invoice.rental_order_id,
        order_number=order.order_number,
        customer_id=invoice.customer_id,
        customer_name=order.customer.name if order.customer else invoice.customer.name,
        customer_company=invoice.customer.company_name,
        customer_phone=invoice.customer.phone,
        customer_address=invoice.customer.address,
        customer_gst=invoice.customer.gst_number,
        site_name=order.site_name,
        site_address=order.site_address,
        order_status=order.status,
        billing_cycle=order.billing_cycle,
        invoice_date=invoice.invoice_date,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        line_items=[
            InvoiceLineOut(**line) for line in (invoice.line_items or [])
        ],
        rental_amount=rental_amount,
        rent_paid=rent_paid,
        balance_due=balance,
        payment_status=payment_status,
        security_deposit=as_decimal(order.security_deposit),
        notes=invoice.notes,
        created_at=invoice.created_at,
        company=InvoiceCompanyOut(**company_details()),
    )


@router.get("", response_model=list[InvoiceOut])
def list_invoices(
    search: str | None = None,
    rental_order_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Invoice)
        .join(RentalOrder)
        .options(*_invoice_options())
        .order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
        .limit(limit)
    )
    if rental_order_id:
        stmt = stmt.where(Invoice.rental_order_id == rental_order_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Customer).where(
            or_(
                Invoice.invoice_number.ilike(term),
                RentalOrder.order_number.ilike(term),
                Customer.name.ilike(term),
                Customer.company_name.ilike(term),
            )
        )
    invoices = db.scalars(stmt).all()
    return [_invoice_out(invoice) for invoice in invoices]


@router.get("/eligible-orders", response_model=list[RentalOrderSummaryOut])
def eligible_orders(db: Session = Depends(get_db)):
    stmt = (
        select(RentalOrder)
        .where(
            RentalOrder.dispatches.any(),
            ~RentalOrder.invoice.has(),
            RentalOrder.status != OrderStatus.CANCELLED,
        )
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items).selectinload(RentalItem.product),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
            selectinload(RentalOrder.invoice),
        )
        .order_by(RentalOrder.created_at.desc())
    )
    orders = db.scalars(stmt).all()
    return [build_order_summary(order) for order in orders]


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    return _invoice_out(_get_invoice(db, invoice_id))


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreate, db: Session = Depends(get_db)):
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.id == payload.rental_order_id)
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
            selectinload(RentalOrder.invoice),
        )
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Rental order not found")
    if order.invoice is not None:
        raise HTTPException(
            status_code=409,
            detail="An invoice already exists for this order. Open it and use Refresh instead.",
        )
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(
            status_code=400, detail="Cancelled orders cannot be invoiced."
        )

    billing = calculate_rental_charges(order)
    if not billing.lines or billing.total <= 0:
        raise HTTPException(
            status_code=400,
            detail="Dispatch materials before generating an invoice.",
        )

    invoice = Invoice(
        invoice_number=generate_number("INV", payload.invoice_date),
        rental_order_id=order.id,
        customer_id=order.customer_id,
        invoice_date=payload.invoice_date,
        period_start=billing.period_start,
        period_end=billing.period_end,
        rental_amount=billing.total,
        line_items=billing_lines_as_json(billing),
        notes=payload.notes,
    )
    db.add(invoice)
    db.commit()
    return _invoice_out(_get_invoice(db, invoice.id))


@router.put("/{invoice_id}/refresh", response_model=InvoiceOut)
def refresh_invoice(
    invoice_id: int, payload: InvoiceRefresh, db: Session = Depends(get_db)
):
    invoice = _get_invoice(db, invoice_id)
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.id == invoice.rental_order_id)
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
            selectinload(RentalOrder.invoice),
        )
    )
    billing = calculate_rental_charges(order)
    if not billing.lines or billing.total <= 0:
        raise HTTPException(
            status_code=400, detail="There are no dispatched quantities to invoice."
        )
    invoice.rental_amount = billing.total
    invoice.line_items = billing_lines_as_json(billing)
    invoice.period_start = billing.period_start
    invoice.period_end = billing.period_end
    if payload.invoice_date:
        invoice.invoice_date = payload.invoice_date
    if payload.notes is not None:
        invoice.notes = payload.notes
    db.commit()
    return _invoice_out(_get_invoice(db, invoice.id))


@router.delete("/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = _get_invoice(db, invoice_id)
    if invoice.order.status == OrderStatus.COMPLETED:
        raise HTTPException(
            status_code=409,
            detail="Invoices for completed rental orders must be retained.",
        )
    db.delete(invoice)
    db.commit()
    return None
