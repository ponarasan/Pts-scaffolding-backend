from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.enums import OrderStatus, PaymentType
from ..models.payment import Payment
from ..models.rental import RentalOrder
from ..schemas.payment import (
    PaymentCreate,
    PaymentOut,
    PaymentReceiptOut,
    PaymentSummaryOut,
    ReceiptCompanyOut,
)
from ..services.amount_words import amount_in_words
from ..services.billing import get_order_financials
from ..services.company import company_details
from ..services.money import as_decimal, round_money
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number

router = APIRouter(
    prefix="/payments", tags=["Payments"], dependencies=[Depends(get_current_user)]
)


def _payment_options():
    return (
        selectinload(Payment.customer),
        selectinload(Payment.order),
    )


def _get_payment(db: Session, payment_id: int) -> Payment:
    payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .options(*_payment_options())
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment


@router.get("", response_model=list[PaymentOut])
def list_payments(
    search: str | None = None,
    payment_type: PaymentType | None = None,
    rental_order_id: int | None = None,
    customer_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=300, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Payment)
        .join(Customer, Payment.customer_id == Customer.id)
        .join(RentalOrder, Payment.rental_order_id == RentalOrder.id)
        .options(*_payment_options())
        .order_by(Payment.payment_date.desc(), Payment.id.desc())
        .limit(limit)
    )
    if payment_type:
        stmt = stmt.where(Payment.payment_type == payment_type)
    if rental_order_id:
        stmt = stmt.where(Payment.rental_order_id == rental_order_id)
    if customer_id:
        stmt = stmt.where(Payment.customer_id == customer_id)
    if from_date:
        stmt = stmt.where(Payment.payment_date >= from_date)
    if to_date:
        stmt = stmt.where(Payment.payment_date <= to_date)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Payment.receipt_number.ilike(term),
                Payment.reference_number.ilike(term),
                RentalOrder.order_number.ilike(term),
                Customer.name.ilike(term),
                Customer.company_name.ilike(term),
            )
        )
    return db.scalars(stmt).all()


@router.get("/summary", response_model=PaymentSummaryOut)
def payment_summary(db: Session = Depends(get_db)):
    rows = db.execute(
        select(
            Payment.payment_type,
            func.coalesce(func.sum(Payment.amount), 0),
            func.count(Payment.id),
        ).group_by(Payment.payment_type)
    ).all()
    totals = {row[0]: as_decimal(row[1]) for row in rows}
    count = sum(row[2] for row in rows)
    rental_income = totals.get(PaymentType.ADVANCE, as_decimal(0)) + totals.get(
        PaymentType.RENTAL, as_decimal(0)
    )
    deposits = totals.get(PaymentType.SECURITY_DEPOSIT, as_decimal(0))
    refunds = totals.get(PaymentType.REFUND, as_decimal(0))
    return PaymentSummaryOut(
        total_collected=round_money(rental_income + deposits - refunds),
        rental_income=round_money(rental_income),
        security_deposits=round_money(deposits),
        refunds=round_money(refunds),
        payment_count=count,
    )


@router.get("/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: int, db: Session = Depends(get_db)):
    return _get_payment(db, payment_id)


@router.post("", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def create_payment(payload: PaymentCreate, db: Session = Depends(get_db)):
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.id == payload.rental_order_id)
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.payments),
        )
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Rental order not found")
    if order.status == OrderStatus.CANCELLED and payload.payment_type != PaymentType.REFUND:
        raise HTTPException(
            status_code=400,
            detail="Only refunds may be recorded against a cancelled order.",
        )

    amount = round_money(payload.amount)
    if payload.payment_type == PaymentType.REFUND:
        non_refunds = sum(
            (
                as_decimal(payment.amount)
                for payment in order.payments
                if payment.payment_type != PaymentType.REFUND
            ),
            start=as_decimal(0),
        )
        existing_refunds = sum(
            (
                as_decimal(payment.amount)
                for payment in order.payments
                if payment.payment_type == PaymentType.REFUND
            ),
            start=as_decimal(0),
        )
        if existing_refunds + amount > non_refunds:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Refund exceeds the amount collected for this rental order. "
                    f"Refundable balance: {round_money(non_refunds - existing_refunds)}"
                ),
            )

    payment = Payment(
        receipt_number=generate_number("RCPT", payload.payment_date),
        customer_id=order.customer_id,
        rental_order_id=order.id,
        amount=amount,
        payment_type=payload.payment_type,
        payment_method=payload.payment_method,
        payment_date=payload.payment_date,
        reference_number=payload.reference_number,
        notes=payload.notes,
    )
    db.add(payment)
    db.commit()
    return _get_payment(db, payment.id)


@router.delete("/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(payment_id: int, db: Session = Depends(get_db)):
    payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .options(selectinload(Payment.order).selectinload(RentalOrder.payments))
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    remaining = [item for item in payment.order.payments if item.id != payment.id]
    non_refunds = sum(
        (
            as_decimal(item.amount)
            for item in remaining
            if item.payment_type != PaymentType.REFUND
        ),
        start=as_decimal(0),
    )
    refunds = sum(
        (
            as_decimal(item.amount)
            for item in remaining
            if item.payment_type == PaymentType.REFUND
        ),
        start=as_decimal(0),
    )
    if refunds > non_refunds:
        raise HTTPException(
            status_code=409,
            detail="This payment cannot be removed because refunds would exceed collections.",
        )
    db.delete(payment)
    db.commit()
    return None


@router.get("/{payment_id}/receipt", response_model=PaymentReceiptOut)
def payment_receipt(payment_id: int, db: Session = Depends(get_db)):
    payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .options(
            selectinload(Payment.customer),
            selectinload(Payment.order).selectinload(RentalOrder.items),
            selectinload(Payment.order).selectinload(RentalOrder.dispatches),
            selectinload(Payment.order).selectinload(RentalOrder.returns),
            selectinload(Payment.order).selectinload(RentalOrder.payments),
        )
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    financials = get_order_financials(payment.order)
    company = company_details()
    return PaymentReceiptOut(
        receipt_number=payment.receipt_number,
        payment_date=payment.payment_date,
        customer_name=payment.customer.name,
        customer_company=payment.customer.company_name,
        customer_phone=payment.customer.phone,
        order_number=payment.order.order_number,
        site_name=payment.order.site_name,
        payment_type=payment.payment_type,
        payment_method=payment.payment_method,
        amount=as_decimal(payment.amount),
        amount_in_words=amount_in_words(payment.amount),
        reference_number=payment.reference_number,
        notes=payment.notes,
        order_rental_amount=financials["rental_amount"],
        order_rent_paid=financials["rent_paid"],
        order_outstanding=financials["outstanding_balance"],
        company=ReceiptCompanyOut(**company),
    )
