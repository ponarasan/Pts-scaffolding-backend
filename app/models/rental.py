from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from ..database import Base
from .enums import BillingCycle, OrderStatus
from .mixins import TimestampMixin


def _enum(enum_class):
    return Enum(
        enum_class,
        values_callable=lambda cls: [item.value for item in cls],
        native_enum=False,
        validate_strings=True,
    )


class RentalOrder(Base, TimestampMixin):
    __tablename__ = "rental_orders"
    __table_args__ = (
        CheckConstraint(
            "security_deposit >= 0", name="ck_rental_order_deposit_nonnegative"
        ),
        CheckConstraint(
            "estimated_amount >= 0", name="ck_rental_order_estimate_nonnegative"
        ),
        CheckConstraint(
            "total_square_feet >= 0", name="ck_rental_order_square_feet_nonnegative"
        ),
        CheckConstraint(
            "rate_per_sqft >= 0", name="ck_rental_order_sqft_rate_nonnegative"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String(40), nullable=False, unique=True, index=True)
    customer_id = Column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    site_id = Column(
        Integer,
        ForeignKey("sites.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    site_name = Column(String(160), nullable=False)
    site_address = Column(Text, nullable=False)
    start_date = Column(Date, nullable=False)
    expected_return_date = Column(Date, nullable=False)
    status = Column(_enum(OrderStatus), nullable=False, default=OrderStatus.PENDING)
    billing_cycle = Column(_enum(BillingCycle), nullable=False, default=BillingCycle.DAILY)
    security_deposit = Column(Numeric(12, 2), nullable=False, default=0)
    estimated_amount = Column(Numeric(12, 2), nullable=False, default=0)
    total_square_feet = Column(
        Numeric(14, 2), nullable=False, default=0, server_default=text("0")
    )
    rate_per_sqft = Column(
        Numeric(12, 2), nullable=False, default=7, server_default=text("7")
    )
    notes = Column(Text, nullable=True)

    customer = relationship("Customer", back_populates="rental_orders")
    site = relationship("Site", back_populates="rental_orders")
    items = relationship(
        "RentalItem",
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="RentalItem.id",
    )
    dispatches = relationship(
        "Dispatch", back_populates="order", order_by="Dispatch.dispatch_date, Dispatch.id"
    )
    returns = relationship(
        "MaterialReturn",
        back_populates="order",
        order_by="MaterialReturn.return_date, MaterialReturn.id",
    )
    payments = relationship(
        "Payment", back_populates="order", order_by="Payment.payment_date, Payment.id"
    )
    invoice = relationship("Invoice", back_populates="order", uselist=False)

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer else ""

    @property
    def customer_company(self) -> str | None:
        return self.customer.company_name if self.customer else None

    @property
    def customer_phone(self) -> str:
        return self.customer.phone if self.customer else ""


class RentalItem(Base):
    __tablename__ = "rental_items"
    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="uq_rental_item_product"),
        CheckConstraint("quantity > 0", name="ck_rental_item_quantity_positive"),
        CheckConstraint(
            "dispatched_quantity >= 0", name="ck_rental_item_dispatched_nonnegative"
        ),
        CheckConstraint(
            "returned_quantity >= 0", name="ck_rental_item_returned_nonnegative"
        ),
        CheckConstraint("rental_rate >= 0", name="ck_rental_item_rate_nonnegative"),
    )

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(
        Integer,
        ForeignKey("rental_orders.id", ondelete="CASCADE"),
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
    dispatched_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    returned_quantity = Column(Numeric(14, 2), nullable=False, default=0)
    rental_rate = Column(Numeric(12, 2), nullable=False)

    order = relationship("RentalOrder", back_populates="items")
    product = relationship("Product", back_populates="rental_items")

    @property
    def product_name(self) -> str:
        return self.product.name if self.product else ""

    @property
    def product_code(self) -> str:
        return self.product.product_code if self.product else ""

    @property
    def unit(self) -> str:
        return self.product.unit if self.product else ""

    @property
    def outstanding_quantity(self):
        return (self.dispatched_quantity or 0) - (self.returned_quantity or 0)

    @property
    def undelivered_quantity(self):
        return (self.quantity or 0) - (self.dispatched_quantity or 0)
