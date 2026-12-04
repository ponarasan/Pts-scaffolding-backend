from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.enums import OrderStatus, PaymentType
from ..models.payment import Payment
from ..models.product import Product
from ..models.rental import RentalItem, RentalOrder
from ..schemas.payment import PaymentOut
from ..services.billing import get_order_financials
from ..services.money import as_decimal, round_money
from ..services.order_data import build_order_summary
from ..utils.deps import get_current_user

router = APIRouter(
    prefix="/dashboard", tags=["Dashboard"], dependencies=[Depends(get_current_user)]
)

ACTIVE_ORDER_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.DISPATCHED,
    OrderStatus.ACTIVE,
    OrderStatus.PARTIALLY_RETURNED,
}


def _month_starts(number: int = 6) -> list[date]:
    today = date.today()
    year, month = today.year, today.month
    months = []
    for _ in range(number):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


def _monthly_revenue(payments: list[Payment], number: int = 6) -> list[dict]:
    months = _month_starts(number)
    buckets = {month.strftime("%Y-%m"): 0.0 for month in months}
    for payment in payments:
        if payment.payment_type not in (PaymentType.ADVANCE, PaymentType.RENTAL):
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
def dashboard(db: Session = Depends(get_db)):
    today = date.today()

    inventory_row = db.execute(
        select(
            func.coalesce(func.sum(Product.total_quantity), 0),
            func.coalesce(func.sum(Product.available_quantity), 0),
            func.coalesce(func.sum(Product.rented_quantity), 0),
            func.coalesce(func.sum(Product.damaged_quantity), 0),
            func.coalesce(func.sum(Product.missing_quantity), 0),
            func.count(Product.id),
        )
    ).one()
    total_customers = db.scalar(select(func.count(Customer.id))) or 0
    payments = db.scalars(select(Payment)).all()
    revenue_total = sum(
        (
            as_decimal(payment.amount)
            for payment in payments
            if payment.payment_type in (PaymentType.ADVANCE, PaymentType.RENTAL)
        ),
        start=as_decimal(0),
    )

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

    status_counts = Counter(order.status.value for order in orders)
    active_orders = [
        order for order in orders if order.status in ACTIVE_ORDER_STATUSES
    ]
    overdue_orders = [
        order
        for order in active_orders
        if order.expected_return_date < today
    ]

    outstanding_total = as_decimal(0)
    summaries = []
    for order in orders:
        if order.status == OrderStatus.CANCELLED:
            continue
        financials = get_order_financials(order)
        outstanding_total += financials["outstanding_balance"]
        summaries.append(build_order_summary(order))

    recent_orders = summaries[:6]
    overdue = sorted(
        [build_order_summary(order) for order in overdue_orders],
        key=lambda summary: summary.expected_return_date,
    )[:6]

    recent_payments = db.scalars(
        select(Payment)
        .options(selectinload(Payment.customer), selectinload(Payment.order))
        .order_by(Payment.payment_date.desc(), Payment.id.desc())
        .limit(5)
    ).all()

    return {
        "metrics": {
            "total_materials": float(as_decimal(inventory_row[0])),
            "available_materials": float(as_decimal(inventory_row[1])),
            "rented_materials": float(as_decimal(inventory_row[2])),
            "damaged_materials": float(as_decimal(inventory_row[3])),
            "missing_materials": float(as_decimal(inventory_row[4])),
            "total_customers": total_customers,
            "active_rentals": len(active_orders),
            "total_rental_revenue": float(round_money(revenue_total)),
            "pending_payments": float(round_money(outstanding_total)),
            "overdue_rentals": len(overdue_orders),
            "product_count": inventory_row[5],
        },
        "monthly_revenue": _monthly_revenue(payments, number=6),
        "inventory_status": [
            {"label": "Available", "value": float(as_decimal(inventory_row[1])), "color": "#16a34a"},
            {"label": "Rented", "value": float(as_decimal(inventory_row[2])), "color": "#f59e0b"},
            {"label": "Damaged", "value": float(as_decimal(inventory_row[3])), "color": "#ef4444"},
            {"label": "Missing", "value": float(as_decimal(inventory_row[4])), "color": "#64748b"},
        ],
        "orders_overview": [
            {"status": status.value, "count": status_counts.get(status.value, 0)}
            for status in OrderStatus
        ],
        "recent_orders": recent_orders,
        "overdue_orders": overdue,
        "recent_payments": [PaymentOut.model_validate(p) for p in recent_payments],
        "today": today.isoformat(),
    }
