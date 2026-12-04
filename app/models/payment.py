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
)
from sqlalchemy.orm import relationship

from ..database import Base
from .enums import PaymentMethod, PaymentType
from .mixins import TimestampMixin


def _payment_enum(enum_class):
    return Enum(
        enum_class,
        values_callable=lambda cls: [item.value for item in cls],
        native_enum=False,
        validate_strings=True,
    )


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payment_amount_positive"),
    )

    id = Column(Integer, primary_key=True, index=True)
    receipt_number = Column(String(40), nullable=False, unique=True, index=True)
    customer_id = Column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rental_order_id = Column(
        Integer,
        ForeignKey("rental_orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount = Column(Numeric(12, 2), nullable=False)
    payment_type = Column(_payment_enum(PaymentType), nullable=False)
    payment_method = Column(_payment_enum(PaymentMethod), nullable=False)
    payment_date = Column(Date, nullable=False)
    reference_number = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)

    customer = relationship("Customer", back_populates="payments")
    order = relationship("RentalOrder", back_populates="payments")

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer else ""

    @property
    def order_number(self) -> str:
        return self.order.order_number if self.order else ""
