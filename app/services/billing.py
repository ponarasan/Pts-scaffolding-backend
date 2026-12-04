from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from math import ceil

from ..models.enums import BillingCycle, OrderStatus, PaymentType
from ..models.rental import RentalOrder
from .money import as_decimal, round_money


@dataclass
class ChargeLine:
    product_id: int
    product_name: str
    quantity: Decimal
    start_date: date
    end_date: date
    billing_units: int
    unit_label: str
    rate: Decimal
    amount: Decimal
    quantity_unit: str = "unit"


@dataclass
class BillingResult:
    lines: list[ChargeLine] = field(default_factory=list)
    period_start: date | None = None
    period_end: date | None = None

    @property
    def total(self) -> Decimal:
        return round_money(sum((line.amount for line in self.lines), Decimal("0")))


def cycle_multiplier(cycle: BillingCycle | str) -> Decimal:
    cycle = BillingCycle(cycle)
    if cycle == BillingCycle.WEEKLY:
        return Decimal("7")
    if cycle == BillingCycle.MONTHLY:
        return Decimal("30")
    return Decimal("1")


def rate_from_daily(daily_rate, cycle: BillingCycle | str) -> Decimal:
    return round_money(as_decimal(daily_rate) * cycle_multiplier(cycle))


def _unit_label(cycle: BillingCycle) -> str:
    return {
        BillingCycle.DAILY: "day(s)",
        BillingCycle.WEEKLY: "week(s)",
        BillingCycle.MONTHLY: "month(s)",
    }[cycle]


def _billing_units(days: int, cycle: BillingCycle) -> int:
    days = max(days, 0)
    if cycle == BillingCycle.DAILY:
        return max(1, days)
    if cycle == BillingCycle.WEEKLY:
        return max(1, ceil(days / 7))
    return max(1, ceil(days / 30))


def estimate_square_feet_amount(
    total_square_feet,
    rate_per_sqft,
    start_date: date,
    expected_return_date: date,
) -> Decimal:
    """Estimate area rent using started 30-day months.

    Square-feet billing is monthly by definition. The estimate is based on the
    planned rental period; the actual invoice uses dispatch and return dates.
    """
    days = max(0, (expected_return_date - start_date).days)
    units = max(1, ceil(days / 30))
    return round_money(
        as_decimal(total_square_feet) * as_decimal(rate_per_sqft) * units
    )


def _actual_period(order: RentalOrder, as_of: date) -> tuple[date, date, int] | None:
    """Return the actual area-rental period from first dispatch to completion.

    While materials are still at the site, the period runs through ``as_of``.
    Once the order is completed, it ends on the latest return date.
    """
    if not order.dispatches:
        return None

    start = min(dispatch.dispatch_date for dispatch in order.dispatches)
    if order.status == OrderStatus.COMPLETED:
        return_dates = [record.return_date for record in order.returns]
        end = max(max(return_dates), start) if return_dates else start
    else:
        end = max(as_of, start)

    days = max(0, (end - start).days)
    return start, end, max(1, ceil(days / 30))


def calculate_square_feet_charges(
    order: RentalOrder, as_of: date | None = None
) -> BillingResult:
    """Bill the order's total area for the actual monthly rental period."""
    as_of = as_of or date.today()
    square_feet = as_decimal(order.total_square_feet)
    rate = as_decimal(order.rate_per_sqft)
    if square_feet <= 0 or rate <= 0:
        return BillingResult()

    period = _actual_period(order, as_of)
    if period is None:
        return BillingResult()

    start, end, units = period
    line = ChargeLine(
        product_id=0,
        product_name="Scaffolding rental area",
        quantity=round_money(square_feet),
        start_date=start,
        end_date=end,
        billing_units=units,
        unit_label="month(s)",
        rate=round_money(rate),
        amount=round_money(square_feet * rate * units),
        quantity_unit="sq ft",
    )
    return BillingResult(
        lines=[line],
        period_start=start,
        period_end=end,
    )


def estimate_amount(
    items: list[tuple[float | Decimal, float | Decimal]],
    start_date: date,
    expected_return_date: date,
    cycle: BillingCycle,
) -> Decimal:
    days = max(0, (expected_return_date - start_date).days)
    units = _billing_units(days, cycle)
    total = Decimal("0")
    for quantity, rate in items:
        total += as_decimal(quantity) * as_decimal(rate) * units
    return round_money(total)


def calculate_rental_charges(
    order: RentalOrder, as_of: date | None = None
) -> BillingResult:
    """Bill the order using square feet, or legacy item rates when no area is set.

    Area orders are charged for the total square feet at the order's per-square-foot
    monthly rate. Legacy orders (created before area billing) continue to bill
    dispatched item quantities for their actual rental periods.
    """
    as_of = as_of or date.today()
    if as_decimal(order.total_square_feet) > 0:
        return calculate_square_feet_charges(order, as_of=as_of)

    cycle = BillingCycle(order.billing_cycle)
    rates = {
        item.product_id: as_decimal(item.rental_rate) for item in order.items
    }
    names = {
        item.product_id: item.product.name if item.product else f"Product {item.product_id}"
        for item in order.items
    }

    lots_by_product: dict[int, list[dict]] = {}
    for dispatch in sorted(order.dispatches, key=lambda d: (d.dispatch_date, d.id or 0)):
        for dispatch_item in dispatch.items:
            lots_by_product.setdefault(dispatch_item.product_id, []).append(
                {
                    "remaining": as_decimal(dispatch_item.quantity),
                    "active_since": dispatch.dispatch_date,
                }
            )

    aggregated: dict[tuple, dict] = {}

    def add_segment(product_id: int, start: date, end: date, quantity: Decimal):
        if quantity <= 0:
            return
        days = max(0, (end - start).days)
        units = _billing_units(days, cycle)
        rate = rates.get(product_id, Decimal("0"))
        key = (product_id, start, end, units)
        if key not in aggregated:
            aggregated[key] = {
                "product_id": product_id,
                "product_name": names.get(product_id, f"Product {product_id}"),
                "quantity": Decimal("0"),
                "start_date": start,
                "end_date": end,
                "billing_units": units,
                "unit_label": _unit_label(cycle),
                "rate": rate,
            }
        aggregated[key]["quantity"] += quantity

    for material_return in sorted(
        order.returns, key=lambda r: (r.return_date, r.id or 0)
    ):
        for returned_item in material_return.items:
            return_qty = as_decimal(returned_item.quantity)
            if return_qty <= 0:
                continue
            for lot in lots_by_product.get(returned_item.product_id, []):
                if return_qty <= 0:
                    break
                if lot["remaining"] <= 0:
                    continue
                taken = min(lot["remaining"], return_qty)
                add_segment(
                    returned_item.product_id,
                    lot["active_since"],
                    material_return.return_date,
                    taken,
                )
                lot["remaining"] -= taken
                return_qty -= taken
                if lot["remaining"] > 0:
                    lot["active_since"] = material_return.return_date

    for product_id, lots in lots_by_product.items():
        for lot in lots:
            if lot["remaining"] > 0:
                add_segment(product_id, lot["active_since"], as_of, lot["remaining"])

    lines = []
    for item in aggregated.values():
        amount = round_money(item["quantity"] * item["rate"] * item["billing_units"])
        lines.append(
            ChargeLine(
                product_id=item["product_id"],
                product_name=item["product_name"],
                quantity=round_money(item["quantity"]),
                start_date=item["start_date"],
                end_date=item["end_date"],
                billing_units=item["billing_units"],
                unit_label=item["unit_label"],
                rate=round_money(item["rate"]),
                amount=amount,
            )
        )

    lines.sort(key=lambda line: (line.product_name, line.start_date))
    starts = [line.start_date for line in lines]
    ends = [line.end_date for line in lines]
    return BillingResult(
        lines=lines,
        period_start=min(starts) if starts else None,
        period_end=max(ends) if ends else None,
    )


def get_order_financials(order: RentalOrder, as_of: date | None = None) -> dict:
    billing = calculate_rental_charges(order, as_of=as_of)
    rent_paid = Decimal("0")
    deposit_paid = Decimal("0")
    refunds_paid = Decimal("0")
    for payment in order.payments:
        amount = as_decimal(payment.amount)
        if payment.payment_type in (PaymentType.ADVANCE, PaymentType.RENTAL):
            rent_paid += amount
        elif payment.payment_type == PaymentType.SECURITY_DEPOSIT:
            deposit_paid += amount
        elif payment.payment_type == PaymentType.REFUND:
            refunds_paid += amount

    rental_amount = billing.total
    return {
        "billing": billing,
        "rental_amount": rental_amount,
        "rent_paid": round_money(rent_paid),
        "outstanding_balance": round_money(
            max(Decimal("0"), rental_amount - rent_paid)
        ),
        "deposit_paid": round_money(deposit_paid),
        "refunds_paid": round_money(refunds_paid),
        "deposit_balance": round_money(
            max(Decimal("0"), deposit_paid - refunds_paid)
        ),
    }


def billing_lines_as_json(billing: BillingResult) -> list[dict]:
    return [
        {
            "product_id": line.product_id,
            "product_name": line.product_name,
            "quantity": float(line.quantity),
            "quantity_unit": line.quantity_unit,
            "start_date": line.start_date.isoformat(),
            "end_date": line.end_date.isoformat(),
            "billing_units": line.billing_units,
            "unit_label": line.unit_label,
            "rate": float(line.rate),
            "amount": float(line.amount),
        }
        for line in billing.lines
    ]
