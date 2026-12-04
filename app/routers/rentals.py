from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.dispatch import Dispatch
from ..models.enums import BillingCycle, OrderStatus, PaymentMethod, PaymentType
from ..models.material_return import MaterialReturn
from ..models.payment import Payment
from ..models.product import Product
from ..models.rental import RentalItem, RentalOrder
from ..models.site import Site
from ..schemas.rental import (
    RentalItemOut,
    RentalOrderCreate,
    RentalOrderDetailOut,
    RentalOrderStatusUpdate,
    RentalOrderSummaryOut,
    RentalOrderUpdate,
)
from ..services.billing import (
    calculate_rental_charges,
    estimate_amount,
    estimate_square_feet_amount,
    get_order_financials,
    rate_from_daily,
)
from ..services.money import as_decimal, round_money
from ..services.order_data import build_order_detail, build_order_summary
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number

router = APIRouter(
    prefix="/rentals", tags=["Rentals"], dependencies=[Depends(get_current_user)]
)


def _order_options():
    return (
        selectinload(RentalOrder.customer),
        selectinload(RentalOrder.items).selectinload(RentalItem.product),
        selectinload(RentalOrder.dispatches).selectinload(Dispatch.items),
        selectinload(RentalOrder.returns).selectinload(MaterialReturn.items),
        selectinload(RentalOrder.payments),
        selectinload(RentalOrder.invoice),
    )


def _get_order(db: Session, order_id: int) -> RentalOrder:
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.id == order_id)
        .options(*_order_options())
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Rental order not found")
    return order


def _resolve_site(
    db: Session,
    customer: Customer,
    site_id: int | None,
    site_name: str | None,
    site_address: str | None,
) -> tuple[int | None, str, str]:
    if site_id:
        site = db.get(Site, site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        if site.customer_id != customer.id:
            raise HTTPException(
                status_code=400,
                detail="The selected site does not belong to this customer.",
            )
        return site.id, site.name, site.address

    name = (site_name or "").strip()
    address = (site_address or "").strip()
    if not name or not address:
        raise HTTPException(
            status_code=400, detail="Construction site name and address are required."
        )
    return None, name, address


def _build_items(db: Session, order: RentalOrder, items) -> None:
    for item_data in items:
        product = db.get(Product, item_data.product_id)
        if product is None:
            raise HTTPException(
                status_code=404,
                detail=f"Product {item_data.product_id} not found",
            )
        if item_data.rental_rate is None:
            rate = rate_from_daily(product.rental_rate, order.billing_cycle)
        else:
            rate = round_money(item_data.rental_rate)
        order.items.append(
            RentalItem(
                product_id=product.id,
                quantity=as_decimal(item_data.quantity),
                rental_rate=rate,
            )
        )


def _estimate(order: RentalOrder):
    if as_decimal(order.total_square_feet) > 0:
        return estimate_square_feet_amount(
            order.total_square_feet,
            order.rate_per_sqft,
            order.start_date,
            order.expected_return_date,
        )
    return estimate_amount(
        [(item.quantity, item.rental_rate) for item in order.items],
        order.start_date,
        order.expected_return_date,
        order.billing_cycle,
    )


@router.get("", response_model=list[RentalOrderSummaryOut])
def list_rentals(
    search: str | None = None,
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    customer_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = (
        select(RentalOrder)
        .join(Customer)
        .options(*_order_options())
        .order_by(RentalOrder.created_at.desc())
        .limit(limit)
    )
    if status_filter:
        stmt = stmt.where(RentalOrder.status == status_filter)
    if customer_id:
        stmt = stmt.where(RentalOrder.customer_id == customer_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                RentalOrder.order_number.ilike(term),
                RentalOrder.site_name.ilike(term),
                Customer.name.ilike(term),
                Customer.company_name.ilike(term),
                Customer.phone.ilike(term),
            )
        )
    orders = db.scalars(stmt).all()
    return [build_order_summary(order) for order in orders]


@router.get("/{order_id}", response_model=RentalOrderDetailOut)
def get_rental(order_id: int, db: Session = Depends(get_db)):
    return build_order_detail(_get_order(db, order_id))


@router.post("", response_model=RentalOrderDetailOut, status_code=status.HTTP_201_CREATED)
def create_rental(payload: RentalOrderCreate, db: Session = Depends(get_db)):
    customer = db.get(Customer, payload.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    site_id, site_name, site_address = _resolve_site(
        db, customer, payload.site_id, payload.site_name, payload.site_address
    )
    order = RentalOrder(
        order_number=generate_number("RO", payload.start_date),
        customer_id=customer.id,
        site_id=site_id,
        site_name=site_name,
        site_address=site_address,
        start_date=payload.start_date,
        expected_return_date=payload.expected_return_date,
        billing_cycle=BillingCycle.MONTHLY,
        total_square_feet=as_decimal(payload.total_square_feet),
        rate_per_sqft=round_money(payload.rate_per_sqft),
        security_deposit=round_money(payload.security_deposit),
        notes=payload.notes,
        status=OrderStatus.PENDING,
    )
    _build_items(db, order, payload.items)
    order.estimated_amount = _estimate(order)
    db.add(order)
    db.flush()

    if payload.advance_payment > 0:
        db.add(
            Payment(
                receipt_number=generate_number("RCPT"),
                customer_id=customer.id,
                rental_order_id=order.id,
                amount=round_money(payload.advance_payment),
                payment_type=PaymentType.ADVANCE,
                payment_method=payload.advance_method,
                payment_date=date.today(),
                notes="Advance recorded with rental order",
            )
        )
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to create rental order")
    return build_order_detail(_get_order(db, order.id))


@router.put("/{order_id}", response_model=RentalOrderDetailOut)
def update_rental(
    order_id: int, payload: RentalOrderUpdate, db: Session = Depends(get_db)
):
    order = _get_order(db, order_id)
    if order.dispatches:
        raise HTTPException(
            status_code=409,
            detail="A rental order cannot be edited after materials are dispatched.",
        )
    if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
        raise HTTPException(
            status_code=409, detail="This rental order can no longer be edited."
        )

    data = payload.model_dump(exclude_unset=True)
    new_customer = order.customer
    if data.get("customer_id") and data["customer_id"] != order.customer_id:
        new_customer = db.get(Customer, data["customer_id"])
        if new_customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        order.customer_id = new_customer.id

    site_id = data.get("site_id", order.site_id)
    site_name = data.get("site_name", order.site_name)
    site_address = data.get("site_address", order.site_address)
    resolved_site_id, resolved_name, resolved_address = _resolve_site(
        db, new_customer, site_id, site_name, site_address
    )
    order.site_id = resolved_site_id
    order.site_name = resolved_name
    order.site_address = resolved_address

    for field in ("start_date", "expected_return_date", "billing_cycle", "notes"):
        if field in data:
            setattr(order, field, data[field])
    if "total_square_feet" in data:
        order.total_square_feet = as_decimal(data["total_square_feet"])
    if "rate_per_sqft" in data:
        order.rate_per_sqft = round_money(data["rate_per_sqft"])
    if as_decimal(order.total_square_feet) > 0:
        order.billing_cycle = BillingCycle.MONTHLY
    if "security_deposit" in data:
        order.security_deposit = round_money(data["security_deposit"])

    if order.expected_return_date < order.start_date:
        raise HTTPException(
            status_code=400, detail="Expected return date cannot be before the start date"
        )

    if payload.items is not None:
        order.items.clear()
        db.flush()
        _build_items(db, order, payload.items)

    order.estimated_amount = _estimate(order)
    db.commit()
    return build_order_detail(_get_order(db, order.id))


@router.put("/{order_id}/status", response_model=RentalOrderDetailOut)
def update_rental_status(
    order_id: int,
    payload: RentalOrderStatusUpdate,
    db: Session = Depends(get_db),
):
    order = _get_order(db, order_id)
    target = payload.status
    if target == order.status:
        return build_order_detail(order)

    has_dispatches = bool(order.dispatches)
    any_outstanding = any(
        as_decimal(item.outstanding_quantity) > 0 for item in order.items
    )
    all_delivered_and_returned = all(
        as_decimal(item.dispatched_quantity) >= as_decimal(item.quantity)
        and as_decimal(item.returned_quantity) >= as_decimal(item.quantity)
        for item in order.items
    )
    has_any_dispatched = any(
        as_decimal(item.dispatched_quantity) > 0 for item in order.items
    )
    nothing_at_site = all(
        as_decimal(item.dispatched_quantity) <= as_decimal(item.returned_quantity)
        for item in order.items
    )

    if target == OrderStatus.CONFIRMED:
        if order.status != OrderStatus.PENDING or has_dispatches:
            raise HTTPException(
                status_code=400, detail="Only pending orders can be confirmed."
            )
    elif target == OrderStatus.CANCELLED:
        if has_dispatches:
            raise HTTPException(
                status_code=400,
                detail="An order with dispatched materials cannot be cancelled.",
            )
        if order.status == OrderStatus.COMPLETED:
            raise HTTPException(status_code=400, detail="Completed orders cannot be cancelled.")
    elif target == OrderStatus.ACTIVE:
        if not has_dispatches or not any_outstanding:
            raise HTTPException(
                status_code=400,
                detail="Only an order with materials at site can be marked active.",
            )
    elif target == OrderStatus.COMPLETED:
        if not (all_delivered_and_returned or (has_any_dispatched and nothing_at_site)):
            raise HTTPException(
                status_code=400,
                detail=(
                    "All dispatched materials must be returned before the order "
                    "can be completed."
                ),
            )
    else:
        raise HTTPException(
            status_code=400,
            detail=(
                "That status is updated automatically by dispatch or return operations."
            ),
        )

    order.status = target
    db.commit()
    return build_order_detail(_get_order(db, order.id))


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rental(order_id: int, db: Session = Depends(get_db)):
    order = _get_order(db, order_id)
    if order.dispatches or order.payments or order.invoice:
        raise HTTPException(
            status_code=409,
            detail="Rental orders with dispatches, payments or invoices must be retained.",
        )
    if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
        raise HTTPException(
            status_code=409, detail="Only draft rental orders can be deleted."
        )
    db.delete(order)
    db.commit()
    return None


@router.get("/{order_id}/charges")
def order_charges(order_id: int, db: Session = Depends(get_db)):
    order = _get_order(db, order_id)
    billing = calculate_rental_charges(order)
    financials = get_order_financials(order)
    return {
        "order_number": order.order_number,
        "billing_cycle": order.billing_cycle.value,
        "period_start": billing.period_start,
        "period_end": billing.period_end,
        "lines": [
            {
                "product_name": line.product_name,
                "quantity": float(line.quantity),
                "start_date": line.start_date,
                "end_date": line.end_date,
                "billing_units": line.billing_units,
                "unit_label": line.unit_label,
                "rate": float(line.rate),
                "amount": float(line.amount),
            }
            for line in billing.lines
        ],
        "rental_amount": float(financials["rental_amount"]),
        "rent_paid": float(financials["rent_paid"]),
        "outstanding_balance": float(financials["outstanding_balance"]),
    }
