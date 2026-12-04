from calendar import monthrange
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.enums import OrderStatus, PaymentType
from ..models.payment import Payment
from ..models.product import Product
from ..models.rental import RentalItem, RentalOrder
from ..schemas.product import ProductOut
from ..services.billing import get_order_financials
from ..services.money import as_decimal, round_money
from ..services.order_data import build_order_summary
from ..utils.deps import get_current_user

router = APIRouter(
    prefix="/reports", tags=["Reports"], dependencies=[Depends(get_current_user)]
)

ACTIVE_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.DISPATCHED,
    OrderStatus.ACTIVE,
    OrderStatus.PARTIALLY_RETURNED,
}


def _months_for_report(year: int | None) -> list[date]:
    if year:
        return [date(year, month, 1) for month in range(1, 13)]
    today = date.today()
    year, month = today.year, today.month
    result = []
    for _ in range(12):
        result.append(date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(result))


def _monthly_revenue(payments: list[Payment], year: int | None) -> list[dict]:
    months = _months_for_report(year)
    keys = {month.strftime("%Y-%m") for month in months}
    buckets = {key: 0.0 for key in keys}
    for payment in payments:
        if payment.payment_type not in (PaymentType.ADVANCE, PaymentType.RENTAL):
            continue
        if year and payment.payment_date.year != year:
            continue
        key = payment.payment_date.strftime("%Y-%m")
        if key in buckets:
            buckets[key] += float(payment.amount)
    return [
        {
            "month": month.strftime("%Y-%m"),
            "label": month.strftime("%b %Y"),
            "amount": round(buckets[month.strftime("%Y-%m")], 2),
        }
        for month in months
    ]


@router.get("")
@router.get("/summary")
def report_summary(
    year: int | None = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
):
    payments = db.scalars(select(Payment)).all()
    monthly_revenue = _monthly_revenue(payments, year)
    period_revenue = sum(item["amount"] for item in monthly_revenue)

    orders = db.scalars(
        select(RentalOrder)
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items).selectinload(RentalItem.product),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
        )
        .order_by(RentalOrder.created_at.desc())
    ).all()

    summaries = [build_order_summary(order) for order in orders]
    active_orders = [
        summary for summary, order in zip(summaries, orders)
        if order.status in ACTIVE_STATUSES
    ]

    customer_map = {}
    for order in orders:
        if order.status == OrderStatus.CANCELLED:
            continue
        financials = get_order_financials(order)
        entry = customer_map.setdefault(
            order.customer_id,
            {
                "customer_id": order.customer_id,
                "customer_name": order.customer.name if order.customer else "",
                "company_name": order.customer.company_name if order.customer else None,
                "phone": order.customer.phone if order.customer else "",
                "order_count": 0,
                "total_billed": 0.0,
                "total_paid": 0.0,
                "outstanding": 0.0,
                "security_deposit_required": 0.0,
            },
        )
        entry["order_count"] += 1
        entry["total_billed"] += float(financials["rental_amount"])
        entry["total_paid"] += float(financials["rent_paid"])
        entry["outstanding"] += float(financials["outstanding_balance"])
        entry["security_deposit_required"] += float(as_decimal(order.security_deposit))

    customer_outstanding = sorted(
        customer_map.values(), key=lambda row: row["outstanding"], reverse=True
    )
    for row in customer_outstanding:
        for field in (
            "total_billed",
            "total_paid",
            "outstanding",
            "security_deposit_required",
        ):
            row[field] = round(row[field], 2)

    products = db.scalars(select(Product).order_by(Product.name.asc())).all()
    available_inventory = [ProductOut.model_validate(product) for product in products]
    rented_inventory = sorted(
        available_inventory,
        key=lambda product: float(product.rented_quantity),
        reverse=True,
    )
    damaged_materials = sorted(
        [product for product in available_inventory if float(product.damaged_quantity) > 0],
        key=lambda product: float(product.damaged_quantity),
        reverse=True,
    )

    total_outstanding = sum(row["outstanding"] for row in customer_outstanding)
    return {
        "generated_on": date.today().isoformat(),
        "year": year,
        "totals": {
            "period_revenue": round(period_revenue, 2),
            "active_rentals": len(active_orders),
            "customer_outstanding": round(total_outstanding, 2),
            "rented_quantity": round(
                sum(float(product.rented_quantity) for product in available_inventory), 2
            ),
            "damaged_quantity": round(
                sum(float(product.damaged_quantity) for product in available_inventory), 2
            ),
        },
        "monthly_revenue": monthly_revenue,
        "active_rentals": active_orders,
        "customer_outstanding": customer_outstanding,
        "available_inventory": available_inventory,
        "rented_inventory": rented_inventory,
        "damaged_materials": damaged_materials,
        "rental_history": summaries,
    }
