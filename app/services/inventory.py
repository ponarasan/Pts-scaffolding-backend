from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models.enums import AdjustmentAction, StockMovementType
from ..models.product import Product
from ..models.stock_movement import StockMovement
from .money import as_decimal, round_money


def record_stock_movement(
    db: Session,
    product: Product,
    movement_type: StockMovementType,
    quantity,
    available_before,
    total_before,
    reference_type: str | None = None,
    reference_number: str | None = None,
    notes: str | None = None,
) -> StockMovement:
    movement = StockMovement(
        product_id=product.id,
        movement_type=movement_type,
        quantity=round_money(quantity),
        available_before=round_money(available_before),
        available_after=round_money(product.available_quantity),
        total_before=round_money(total_before),
        total_after=round_money(product.total_quantity),
        reference_type=reference_type,
        reference_number=reference_number,
        notes=notes,
    )
    db.add(movement)
    return movement


def record_initial_stock(db: Session, product: Product) -> None:
    record_stock_movement(
        db,
        product,
        StockMovementType.INITIAL,
        quantity=product.total_quantity,
        available_before=0,
        total_before=0,
        reference_type="Product",
        reference_number=product.product_code,
        notes="Initial stock added",
    )


def mark_dispatched(
    db: Session,
    product: Product,
    quantity,
    dispatch_number: str,
    notes: str | None = None,
) -> None:
    qty = as_decimal(quantity)
    available_before = as_decimal(product.available_quantity)
    if qty <= 0:
        raise HTTPException(status_code=400, detail="Dispatch quantity must be positive")
    if available_before < qty:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Insufficient available stock for {product.name}. "
                f"Available: {available_before}, requested: {qty}"
            ),
        )
    total_before = as_decimal(product.total_quantity)
    product.available_quantity = available_before - qty
    product.rented_quantity = as_decimal(product.rented_quantity) + qty
    record_stock_movement(
        db,
        product,
        StockMovementType.DISPATCH,
        quantity=qty,
        available_before=available_before,
        total_before=total_before,
        reference_type="Dispatch",
        reference_number=dispatch_number,
        notes=notes,
    )


def mark_returned(
    db: Session,
    product: Product,
    good_qty,
    damaged_qty,
    missing_qty,
    return_number: str,
    notes: str | None = None,
) -> None:
    good_qty = as_decimal(good_qty)
    damaged_qty = as_decimal(damaged_qty)
    missing_qty = as_decimal(missing_qty)
    total_returned = good_qty + damaged_qty + missing_qty
    if total_returned <= 0:
        raise HTTPException(status_code=400, detail="Return quantity must be positive")

    rented = as_decimal(product.rented_quantity)
    if rented < total_returned:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Return quantity exceeds rented stock for {product.name}. "
                f"Rented: {rented}, returned: {total_returned}"
            ),
        )

    available_before = as_decimal(product.available_quantity)
    total_before = as_decimal(product.total_quantity)
    available_after_good = available_before + good_qty
    product.rented_quantity = rented - total_returned
    product.available_quantity = available_after_good
    product.damaged_quantity = as_decimal(product.damaged_quantity) + damaged_qty
    product.missing_quantity = as_decimal(product.missing_quantity) + missing_qty

    if good_qty > 0:
        record_stock_movement(
            db,
            product,
            StockMovementType.RETURN,
            quantity=good_qty,
            available_before=available_before,
            total_before=total_before,
            reference_type="Return",
            reference_number=return_number,
            notes=notes or "Good material returned to stock",
        )
    if damaged_qty > 0:
        record_stock_movement(
            db,
            product,
            StockMovementType.DAMAGE,
            quantity=damaged_qty,
            available_before=available_after_good,
            total_before=total_before,
            reference_type="Return",
            reference_number=return_number,
            notes=notes or "Damaged material returned (not available)",
        )
    if missing_qty > 0:
        record_stock_movement(
            db,
            product,
            StockMovementType.MISSING,
            quantity=missing_qty,
            available_before=available_after_good,
            total_before=total_before,
            reference_type="Return",
            reference_number=return_number,
            notes=notes or "Missing material recorded for settlement",
        )


def apply_adjustment(
    db: Session, product: Product, action: AdjustmentAction, quantity, notes=None
):
    qty = as_decimal(quantity)
    if qty <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")

    available_before = as_decimal(product.available_quantity)
    total_before = as_decimal(product.total_quantity)

    if action == AdjustmentAction.ADD_STOCK:
        product.total_quantity = total_before + qty
        product.available_quantity = available_before + qty
        movement_notes = notes or "Stock added manually"
    elif action == AdjustmentAction.REPAIR_DAMAGED:
        if as_decimal(product.damaged_quantity) < qty:
            raise HTTPException(
                status_code=400,
                detail="Repair quantity exceeds damaged stock",
            )
        product.damaged_quantity = as_decimal(product.damaged_quantity) - qty
        product.available_quantity = available_before + qty
        movement_notes = notes or "Damaged material repaired and moved to available"
    elif action == AdjustmentAction.WRITE_OFF_DAMAGED:
        if as_decimal(product.damaged_quantity) < qty:
            raise HTTPException(
                status_code=400,
                detail="Write-off quantity exceeds damaged stock",
            )
        product.damaged_quantity = as_decimal(product.damaged_quantity) - qty
        product.total_quantity = total_before - qty
        if product.total_quantity < 0:
            raise HTTPException(status_code=400, detail="Stock cannot become negative")
        movement_notes = notes or "Damaged material written off"
    else:
        raise HTTPException(status_code=400, detail="Unsupported adjustment action")

    record_stock_movement(
        db,
        product,
        StockMovementType.ADJUSTMENT,
        quantity=qty,
        available_before=available_before,
        total_before=total_before,
        reference_type="Adjustment",
        reference_number=action.value,
        notes=movement_notes,
    )
