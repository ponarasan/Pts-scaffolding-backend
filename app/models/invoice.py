from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import relationship

from ..database import Base


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("rental_amount >= 0", name="ck_invoice_amount_nonnegative"),
    )

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String(40), nullable=False, unique=True, index=True)
    rental_order_id = Column(
        Integer,
        ForeignKey("rental_orders.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    customer_id = Column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_date = Column(Date, nullable=False)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    rental_amount = Column(Numeric(12, 2), nullable=False, default=0)
    line_items = Column(JSON, nullable=False, default=list)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    order = relationship("RentalOrder", back_populates="invoice")
    customer = relationship("Customer")

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer else ""

    @property
    def order_number(self) -> str:
        return self.order.order_number if self.order else ""
