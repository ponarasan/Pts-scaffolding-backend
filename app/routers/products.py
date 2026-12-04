from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.dispatch import DispatchItem
from ..models.material_return import ReturnItem
from ..models.product import Product
from ..models.rental import RentalItem
from ..models.stock_movement import StockMovement
from ..schemas.product import ProductCreate, ProductOut, ProductUpdate
from ..services.inventory import record_initial_stock, record_stock_movement
from ..services.money import as_decimal, round_money
from ..utils.deps import get_current_user
from ..utils.numbers import generate_number
from ..models.enums import StockMovementType

router = APIRouter(
    prefix="/products", tags=["Products"], dependencies=[Depends(get_current_user)]
)


def _get_product(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def _ensure_code_available(db: Session, code: str, exclude_id: int | None = None):
    stmt = select(Product.id).where(Product.product_code == code)
    if exclude_id:
        stmt = stmt.where(Product.id != exclude_id)
    if db.scalar(stmt):
        raise HTTPException(status_code=409, detail="Product ID is already in use")


@router.get("", response_model=list[ProductOut])
def list_products(
    search: str | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Product)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(term),
                Product.product_code.ilike(term),
                Product.description.ilike(term),
            )
        )
    if category:
        stmt = stmt.where(Product.category == category)
    stmt = stmt.order_by(Product.name.asc())
    return db.scalars(stmt).all()


@router.get("/categories", response_model=list[str])
def list_categories(db: Session = Depends(get_db)):
    return list(
        db.scalars(
            select(Product.category).distinct().order_by(Product.category.asc())
        ).all()
    )


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    return _get_product(db, product_id)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    code = (data.pop("product_code") or "").strip().upper()
    if not code:
        code = generate_number("MAT")
    _ensure_code_available(db, code)

    product = Product(
        **data,
        product_code=code,
        available_quantity=as_decimal(payload.total_quantity),
        rented_quantity=0,
        damaged_quantity=0,
        missing_quantity=0,
    )
    db.add(product)
    db.flush()
    record_initial_stock(db, product)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="The product ID or details conflict with existing data."
        )
    db.refresh(product)
    return product


@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int, payload: ProductUpdate, db: Session = Depends(get_db)
):
    product = _get_product(db, product_id)
    data = payload.model_dump(exclude_unset=True)
    requested_total = data.pop("total_quantity", None)
    requested_code = data.pop("product_code", None)

    if requested_code is not None:
        requested_code = requested_code.strip().upper()
        if not requested_code:
            raise HTTPException(status_code=400, detail="Product ID cannot be blank")
        _ensure_code_available(db, requested_code, product.id)
        product.product_code = requested_code

    for field, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        if field in {"name", "category", "unit"} and not value:
            raise HTTPException(status_code=400, detail=f"{field.title()} is required")
        setattr(product, field, value)

    if requested_total is not None:
        new_total = as_decimal(requested_total)
        old_total = as_decimal(product.total_quantity)
        delta = new_total - old_total
        if delta != 0:
            available_before = as_decimal(product.available_quantity)
            total_before = old_total
            if delta < 0 and available_before < abs(delta):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Total quantity cannot be reduced below the quantity that is "
                        "currently rented, damaged or missing."
                    ),
                )
            product.total_quantity = new_total
            product.available_quantity = available_before + delta
            record_stock_movement(
                db,
                product,
                StockMovementType.ADJUSTMENT,
                quantity=abs(delta),
                available_before=available_before,
                total_before=total_before,
                reference_type="Product",
                reference_number=product.product_code,
                notes=(
                    "Total quantity increased while editing product"
                    if delta > 0
                    else "Total quantity reduced while editing product"
                ),
            )

    if as_decimal(product.available_quantity) < 0:
        raise HTTPException(status_code=400, detail="Available stock cannot be negative")

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to update this product")
    db.refresh(product)
    return product


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = _get_product(db, product_id)
    has_rental = db.scalar(
        select(RentalItem.id).where(RentalItem.product_id == product_id).limit(1)
    )
    has_dispatch = db.scalar(
        select(DispatchItem.id).where(DispatchItem.product_id == product_id).limit(1)
    )
    has_return = db.scalar(
        select(ReturnItem.id).where(ReturnItem.product_id == product_id).limit(1)
    )
    if has_rental or has_dispatch or has_return:
        raise HTTPException(
            status_code=409,
            detail="This material has rental history and cannot be deleted.",
        )
    db.delete(product)
    db.commit()
    return None
