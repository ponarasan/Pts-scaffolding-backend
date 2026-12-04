from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ..models.enums import AdjustmentAction, StockMovementType


class StockAdjustmentCreate(BaseModel):
    product_id: int = Field(gt=0)
    action: AdjustmentAction
    quantity: float = Field(gt=0)
    notes: str | None = None


class StockMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    movement_type: StockMovementType
    quantity: float
    available_before: float
    available_after: float
    total_before: float
    total_after: float
    reference_type: str | None
    reference_number: str | None
    notes: str | None
    created_at: datetime
