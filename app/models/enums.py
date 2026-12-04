from enum import Enum


class OrderStatus(str, Enum):
    PENDING = "Pending"
    CONFIRMED = "Confirmed"
    DISPATCHED = "Dispatched"
    ACTIVE = "Active"
    PARTIALLY_RETURNED = "Partially Returned"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class BillingCycle(str, Enum):
    DAILY = "Daily"
    WEEKLY = "Weekly"
    MONTHLY = "Monthly"


class PaymentType(str, Enum):
    ADVANCE = "Advance"
    RENTAL = "Rental"
    SECURITY_DEPOSIT = "Security Deposit"
    REFUND = "Refund"


class PaymentMethod(str, Enum):
    CASH = "Cash"
    UPI = "UPI"
    BANK_TRANSFER = "Bank Transfer"
    CHEQUE = "Cheque"


class StockMovementType(str, Enum):
    INITIAL = "Initial Stock"
    DISPATCH = "Dispatch"
    RETURN = "Return"
    DAMAGE = "Damage"
    MISSING = "Missing"
    ADJUSTMENT = "Stock Adjustment"


class AdjustmentAction(str, Enum):
    ADD_STOCK = "add_stock"
    REPAIR_DAMAGED = "repair_damaged"
    WRITE_OFF_DAMAGED = "write_off_damaged"
