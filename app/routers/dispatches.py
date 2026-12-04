from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.dispatch import Dispatch, DispatchItem
from ..models.enums import OrderStatus
from ..models.rental import RentalItem, RentalOrder
from ..schemas.dispatch import DispatchCreate, DispatchOut
from ..schemas.rental import RentalOrderSummaryOut
from ..services.inventory import mark_dispatched
from ..services.money import as_decimal
from ..services.order_data import DISPATCHABLE_STATUSES, build_order_summary
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number

router = APIRouter(
    prefix="/dispatches", tags=["Dispatches"], dependencies=[Depends(get_current_user)]
)


def _dispatch_options():
    return (
        selectinload(Dispatch.items).selectinload(DispatchItem.product),
        selectinload(Dispatch.order),
    )


def _get_dispatch(db: Session, dispatch_id: int) -> Dispatch:
    dispatch = db.scalar(
        select(Dispatch)
        .where(Dispatch.id == dispatch_id)
        .options(*_dispatch_options())
    )
    if dispatch is None:
        raise HTTPException(status_code=404, detail="Dispatch not found")
    return dispatch


def _get_by_key(db: Session, key: str) -> Dispatch | None:
    return db.scalar(
        select(Dispatch).where(Dispatch.idempotency_key == key).options(*_dispatch_options())
    )


@router.get("", response_model=list[DispatchOut])
def list_dispatches(
    search: str | None = None,
    rental_order_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Dispatch)
        .join(RentalOrder)
        .options(*_dispatch_options())
        .order_by(Dispatch.dispatch_date.desc(), Dispatch.id.desc())
        .limit(limit)
    )
    if rental_order_id:
        stmt = stmt.where(Dispatch.rental_order_id == rental_order_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Dispatch.dispatch_number.ilike(term),
                Dispatch.vehicle_number.ilike(term),
                Dispatch.driver_name.ilike(term),
                RentalOrder.order_number.ilike(term),
            )
        )
    return db.scalars(stmt).all()


@router.get("/eligible-orders", response_model=list[RentalOrderSummaryOut])
def eligible_orders(db: Session = Depends(get_db)):
    stmt = (
        select(RentalOrder)
        .join(RentalItem)
        .where(
            RentalOrder.status.in_(list(DISPATCHABLE_STATUSES)),
            RentalItem.dispatched_quantity < RentalItem.quantity,
        )
        .distinct()
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
        )
        .order_by(RentalOrder.created_at.desc())
    )
    orders = db.scalars(stmt).all()
    return [build_order_summary(order) for order in orders]


@router.get("/{dispatch_id}", response_model=DispatchOut)
def get_dispatch(dispatch_id: int, db: Session = Depends(get_db)):
    return _get_dispatch(db, dispatch_id)


@router.post("", response_model=DispatchOut, status_code=status.HTTP_201_CREATED)
def create_dispatch(payload: DispatchCreate, db: Session = Depends(get_db)):
    key = payload.idempotency_key.strip()
    existing = _get_by_key(db, key)
    if existing:
        if existing.rental_order_id != payload.rental_order_id:
            raise HTTPException(
                status_code=409,
                detail="This idempotency key was already used for another order.",
            )
        return existing

    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.id == payload.rental_order_id)
        .options(
            selectinload(RentalOrder.items).selectinload(RentalItem.product),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
            selectinload(RentalOrder.customer),
        )
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Rental order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Cancelled orders cannot be dispatched.")
    if order.status == OrderStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Completed orders cannot be dispatched.")
    if order.status == OrderStatus.PENDING:
        raise HTTPException(
            status_code=400,
            detail="Confirm the rental order before dispatching materials.",
        )
    if payload.dispatch_date < order.start_date:
        raise HTTPException(
            status_code=400,
            detail="Dispatch date cannot be before the rental start date.",
        )

    order_items = {item.product_id: item for item in order.items}
    dispatch_number = generate_number("DSP", payload.dispatch_date)
    dispatch = Dispatch(
        dispatch_number=dispatch_number,
        rental_order_id=order.id,
        dispatch_date=payload.dispatch_date,
        vehicle_number=payload.vehicle_number.strip(),
        driver_name=payload.driver_name.strip(),
        delivery_notes=payload.delivery_notes,
        idempotency_key=key,
    )
    db.add(dispatch)

    for requested in payload.items:
        order_item = order_items.get(requested.product_id)
        if order_item is None:
            raise HTTPException(
                status_code=400,
                detail=f"Product {requested.product_id} is not part of this rental order.",
            )
        remaining = as_decimal(order_item.quantity) - as_decimal(
            order_item.dispatched_quantity
        )
        qty = as_decimal(requested.quantity)
        if qty > remaining:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot dispatch {qty} of {order_item.product.name}; "
                    f"only {remaining} is pending dispatch."
                ),
            )
        product = order_item.product
        mark_dispatched(
            db,
            product,
            qty,
            dispatch_number=dispatch_number,
            notes=payload.delivery_notes or f"Dispatched on order {order.order_number}",
        )
        order_item.dispatched_quantity = as_decimal(
            order_item.dispatched_quantity
        ) + qty
        dispatch.items.append(
            DispatchItem(product_id=product.id, quantity=qty)
        )

    if order.status == OrderStatus.CONFIRMED:
        order.status = OrderStatus.DISPATCHED

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _get_by_key(db, key)
        if existing:
            return existing
        raise HTTPException(
            status_code=409,
            detail="Unable to record dispatch. Stock may have changed; please refresh.",
        )
    return _get_dispatch(db, dispatch.id)
