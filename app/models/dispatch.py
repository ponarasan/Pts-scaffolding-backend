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


class Dispatch(Base, TimestampMixin):
    __tablename__ = "dispatches"

    id = Column(Integer, primary_key=True, index=True)
    dispatch_number = Column(String(40), nullable=False, unique=True, index=True)
    rental_order_id = Column(
        Integer,
        ForeignKey("rental_orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    dispatch_date = Column(Date, nullable=False)
    vehicle_number = Column(String(50), nullable=False)
    driver_name = Column(String(120), nullable=False)
    delivery_notes = Column(Text, nullable=True)
    idempotency_key = Column(String(100), nullable=False, unique=True, index=True)

    order = relationship("RentalOrder", back_populates="dispatches")
    items = relationship(
        "DispatchItem",
        back_populates="dispatch",
        cascade="all, delete-orphan",
        order_by="DispatchItem.id",
    )

    @property
    def total_quantity(self):
        return sum((item.quantity for item in self.items), start=0)

    @property
    def order_number(self) -> str:
        return self.order.order_number if self.order else ""


class DispatchItem(Base):
    __tablename__ = "dispatch_items"
    __table_args__ = (
        UniqueConstraint("dispatch_id", "product_id", name="uq_dispatch_item_product"),
        CheckConstraint("quantity > 0", name="ck_dispatch_item_quantity_positive"),
    )

    id = Column(Integer, primary_key=True, index=True)
    dispatch_id = Column(
        Integer,
        ForeignKey("dispatches.id", ondelete="CASCADE"),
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

    dispatch = relationship("Dispatch", back_populates="items")
    product = relationship("Product", back_populates="dispatch_items")

    @property
    def product_name(self) -> str:
        return self.product.name if self.product else ""

    @property
    def unit(self) -> str:
        return self.product.unit if self.product else ""
