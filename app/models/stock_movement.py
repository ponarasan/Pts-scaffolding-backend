from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import relationship

from ..database import Base
from .enums import StockMovementType


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    movement_type = Column(
        Enum(
            StockMovementType,
            values_callable=lambda cls: [item.value for item in cls],
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        index=True,
    )
    quantity = Column(Numeric(14, 2), nullable=False)
    available_before = Column(Numeric(14, 2), nullable=False)
    available_after = Column(Numeric(14, 2), nullable=False)
    total_before = Column(Numeric(14, 2), nullable=False)
    total_after = Column(Numeric(14, 2), nullable=False)
    reference_type = Column(String(40), nullable=True)
    reference_number = Column(String(60), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    product = relationship("Product", back_populates="stock_movements")

    @property
    def product_name(self) -> str:
        return self.product.name if self.product else ""
