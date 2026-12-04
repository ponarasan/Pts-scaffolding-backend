from sqlalchemy import Column, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base
from .mixins import TimestampMixin


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False, index=True)
    company_name = Column(String(160), nullable=True)
    phone = Column(String(30), nullable=False)
    email = Column(String(255), nullable=True)
    gst_number = Column(String(40), nullable=True)
    address = Column(Text, nullable=True)

    sites = relationship(
        "Site", back_populates="customer", cascade="all, delete-orphan"
    )
    rental_orders = relationship("RentalOrder", back_populates="customer")
    payments = relationship("Payment", back_populates="customer")

    @property
    def display_name(self) -> str:
        return self.company_name or self.name
