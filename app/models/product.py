from sqlalchemy import CheckConstraint, Column, Integer, Numeric, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .mixins import TimestampMixin


class Product(Base, TimestampMixin):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("total_quantity >= 0", name="ck_product_total_nonnegative"),
        CheckConstraint(
            "available_quantity >= 0", name="ck_product_available_nonnegative"
        ),
        CheckConstraint("rented_quantity >= 0", name="ck_product_rented_nonnegative"),
        CheckConstraint(
            "damaged_quantity >= 0", name="ck_product_damaged_nonnegative"
        ),
        CheckConstraint("missing_quantity >= 0", name="ck_product_missing_nonnegative"),
        CheckConstraint("rental_rate >= 0", name="ck_product_rate_nonnegative"),
    )

    id = Column(Integer, primary_key=True, index=True)
    product_code = Column(String(40), nullable=False, unique=True, index=True)
    name = Column(String(160), nullable=False, index=True)
    category = Column(String(100), nullable=False, index=True)
    description = Column(Text, nullable=True)
    unit = Column(String(40), nullable=False, default="Pieces")
    total_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    available_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    rented_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    damaged_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    missing_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    rental_rate = Column(Numeric(12, 2), nullable=False, default=0)

    stock_movements = relationship(
        "StockMovement",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="StockMovement.id.desc()",
    )
    rental_items = relationship("RentalItem", back_populates="product")
    dispatch_items = relationship("DispatchItem", back_populates="product")
    return_items = relationship("ReturnItem", back_populates="product")
