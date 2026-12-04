from sqlalchemy import Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .mixins import TimestampMixin


class Site(Base, TimestampMixin):
    __tablename__ = "sites"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name = Column(String(160), nullable=False)
    address = Column(Text, nullable=False)
    contact_person = Column(String(160), nullable=True)
    phone = Column(String(30), nullable=True)

    customer = relationship("Customer", back_populates="sites")
    rental_orders = relationship("RentalOrder", back_populates="site")

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer else ""
