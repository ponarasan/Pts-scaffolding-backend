from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from ..database import Base
from .mixins import TimestampMixin


class MaterialReturn(Base, TimestampMixin):
    __tablename__ = "material_returns"

    id = Column(Integer, primary_key=True, index=True)
    return_number = Column(String(40), nullable=False, unique=True, index=True)
    rental_order_id = Column(
        Integer,
        ForeignKey("rental_orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    return_date = Column(Date, nullable=False)
    notes = Column(Text, nullable=True)
    idempotency_key = Column(String(100), nullable=False, unique=True, index=True)

    order = relationship("RentalOrder", back_populates="returns")
    items = relationship(
        "ReturnItem",
        back_populates="material_return",
        cascade="all, delete-orphan",
        order_by="ReturnItem.id",
    )

    @property
    def total_quantity(self):
        return sum((item.quantity for item in self.items), start=0)

    @property
    def order_number(self) -> str:
        return self.order.order_number if self.order else ""


class ReturnItem(Base):
    __tablename__ = "return_items"
    __table_args__ = (
        UniqueConstraint(
            "material_return_id", "product_id", name="uq_return_item_product"
        ),
        CheckConstraint("quantity > 0", name="ck_return_item_quantity_positive"),
        CheckConstraint(
            "good_quantity >= 0", name="ck_return_item_good_nonnegative"
        ),
        CheckConstraint(
            "damaged_quantity >= 0", name="ck_return_item_damaged_nonnegative"
        ),
        CheckConstraint(
            "missing_quantity >= 0", name="ck_return_item_missing_nonnegative"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    material_return_id = Column(
        Integer,
        ForeignKey("material_returns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity = Column(Numeric(14, 2), nullable=False)
    good_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    damaged_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    missing_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    notes = Column(Text, nullable=True)

    material_return = relationship("MaterialReturn", back_populates="items")
    product = relationship("Product", back_populates="return_items")

    @property
    def product_name(self) -> str:
        return self.product.name if self.product else ""

    @property
    def unit(self) -> str:
        return self.product.unit if self.product else ""
