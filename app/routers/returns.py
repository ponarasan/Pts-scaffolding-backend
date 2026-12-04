from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.dispatch import DispatchItem
from ..models.enums import OrderStatus
from ..models.material_return import MaterialReturn, ReturnItem
from ..models.rental import RentalItem, RentalOrder
from ..schemas.material_return import MaterialReturnCreate, MaterialReturnOut
from ..schemas.rental import RentalOrderSummaryOut
from ..services.inventory import mark_returned
from ..services.money import as_decimal
from ..services.order_data import build_order_summary
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number

router = APIRouter(
    prefix="/returns",
    tags=["Material Returns"],
    dependencies=[Depends(get_current_user)],
)

RETURNABLE_STATUSES = {
    OrderStatus.DISPATCHED,
    OrderStatus.ACTIVE,
    OrderStatus.PARTIALLY_RETURNED,
}


def _return_options():
    return (
        selectinload(MaterialReturn.items).selectinload(ReturnItem.product),
        selectinload(MaterialReturn.order),
    )


def _get_return(db: Session, return_id: int) -> MaterialReturn:
    record = db.scalar(
        select(MaterialReturn)
        .where(MaterialReturn.id == return_id)
        .options(*_return_options())
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Material return not found")
    return record


def _get_by_key(db: Session, key: str) -> MaterialReturn | None:
    return db.scalar(
        select(MaterialReturn)
        .where(MaterialReturn.idempotency_key == key)
        .options(*_return_options())
    )


@router.get("", response_model=list[MaterialReturnOut])
def list_returns(
    search: str | None = None,
    rental_order_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = (
        select(MaterialReturn)
        .join(RentalOrder)
        .options(*_return_options())
        .order_by(MaterialReturn.return_date.desc(), MaterialReturn.id.desc())
        .limit(limit)
    )
    if rental_order_id:
        stmt = stmt.where(MaterialReturn.rental_order_id == rental_order_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                MaterialReturn.return_number.ilike(term),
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
            RentalOrder.status.in_(list(RETURNABLE_STATUSES)),
            RentalItem.dispatched_quantity > RentalItem.returned_quantity,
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


@router.get("/{return_id}", response_model=MaterialReturnOut)
def get_return(return_id: int, db: Session = Depends(get_db)):
    return _get_return(db, return_id)


@router.post("", response_model=MaterialReturnOut, status_code=status.HTTP_201_CREATED)
def create_return(payload: MaterialReturnCreate, db: Session = Depends(get_db)):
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
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items).selectinload(RentalItem.product),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
        )
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Rental order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Cancelled orders cannot accept returns.")
    if order.status == OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="No materials have been dispatched yet.")
    if payload.return_date < order.start_date:
        raise HTTPException(
            status_code=400,
            detail="Return date cannot be before the rental start date.",
        )

    order_items = {item.product_id: item for item in order.items}
    return_number = generate_number("RET", payload.return_date)
    record = MaterialReturn(
        return_number=return_number,
        rental_order_id=order.id,
        return_date=payload.return_date,
        notes=payload.notes,
        idempotency_key=key,
    )
    db.add(record)

    for requested in payload.items:
        order_item = order_items.get(requested.product_id)
        if order_item is None:
            raise HTTPException(
                status_code=400,
                detail=f"Product {requested.product_id} is not part of this rental order.",
            )
        good = as_decimal(requested.good_quantity)
        damaged = as_decimal(requested.damaged_quantity)
        missing = as_decimal(requested.missing_quantity)
        total = good + damaged + missing
        if total <= 0:
            continue
        outstanding = as_decimal(order_item.dispatched_quantity) - as_decimal(
            order_item.returned_quantity
        )
        if total > outstanding:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Return quantity for {order_item.product.name} exceeds the "
                    f"{outstanding} units currently at site."
                ),
            )

        mark_returned(
            db,
            order_item.product,
            good_qty=good,
            damaged_qty=damaged,
            missing_qty=missing,
            return_number=return_number,
            notes=payload.notes,
        )
        order_item.returned_quantity = as_decimal(order_item.returned_quantity) + total
        record.items.append(
            ReturnItem(
                product_id=order_item.product_id,
                quantity=total,
                good_quantity=good,
                damaged_quantity=damaged,
                missing_quantity=missing,
                notes=requested.notes,
            )
        )

    all_completed = all(
        as_decimal(item.dispatched_quantity) >= as_decimal(item.quantity)
        and as_decimal(item.returned_quantity) >= as_decimal(item.quantity)
        for item in order.items
    )
    if all_completed:
        order.status = OrderStatus.COMPLETED
    elif order.status not in {OrderStatus.COMPLETED, OrderStatus.CANCELLED}:
        order.status = OrderStatus.PARTIALLY_RETURNED

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _get_by_key(db, key)
        if existing:
            return existing
        raise HTTPException(
            status_code=409,
            detail="Unable to record return. Stock may have changed; please refresh.",
        )
    return _get_return(db, record.id)
