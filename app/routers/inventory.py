from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.enums import StockMovementType
from ..models.product import Product
from ..models.stock_movement import StockMovement
from ..schemas.inventory import StockAdjustmentCreate, StockMovementOut
from ..schemas.product import InventorySummaryOut, ProductOut
from ..services.inventory import apply_adjustment
from ..services.money import as_decimal
from ..utils.deps import get_current_user

router = APIRouter(
    prefix="/inventory", tags=["Inventory"], dependencies=[Depends(get_current_user)]
)


@router.get("/summary", response_model=InventorySummaryOut)
def inventory_summary(db: Session = Depends(get_db)):
    row = db.execute(
        select(
            func.count(Product.id),
            func.coalesce(func.sum(Product.total_quantity), 0),
            func.coalesce(func.sum(Product.available_quantity), 0),
            func.coalesce(func.sum(Product.rented_quantity), 0),
            func.coalesce(func.sum(Product.damaged_quantity), 0),
            func.coalesce(func.sum(Product.missing_quantity), 0),
        )
    ).one()
    return InventorySummaryOut(
        product_count=row[0],
        total_quantity=as_decimal(row[1]),
        available_quantity=as_decimal(row[2]),
        rented_quantity=as_decimal(row[3]),
        damaged_quantity=as_decimal(row[4]),
        missing_quantity=as_decimal(row[5]),
    )


@router.get("/movements", response_model=list[StockMovementOut])
def list_movements(
    product_id: int | None = None,
    movement_type: StockMovementType | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(StockMovement).options(selectinload(StockMovement.product))
    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    stmt = stmt.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(
        limit
    )
    return db.scalars(stmt).all()


@router.post(
    "/adjustments", response_model=ProductOut, status_code=status.HTTP_201_CREATED
)
def adjust_stock(payload: StockAdjustmentCreate, db: Session = Depends(get_db)):
    product = db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    apply_adjustment(db, product, payload.action, payload.quantity, payload.notes)
    db.commit()
    db.refresh(product)
    return product
