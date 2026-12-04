from ..models.enums import OrderStatus
from ..schemas.rental import RentalItemOut, RentalOrderDetailOut, RentalOrderSummaryOut
from .billing import get_order_financials
from .money import as_decimal

DISPATCHABLE_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.DISPATCHED,
    OrderStatus.ACTIVE,
    OrderStatus.PARTIALLY_RETURNED,
}


def build_order_summary(order) -> RentalOrderSummaryOut:
    financials = get_order_financials(order)
    return RentalOrderSummaryOut(
        id=order.id,
        order_number=order.order_number,
        customer_id=order.customer_id,
        customer_name=order.customer.name if order.customer else "",
        customer_company=order.customer.company_name if order.customer else None,
        site_name=order.site_name,
        start_date=order.start_date,
        expected_return_date=order.expected_return_date,
        status=order.status,
        billing_cycle=order.billing_cycle,
        total_square_feet=as_decimal(order.total_square_feet),
        rate_per_sqft=as_decimal(order.rate_per_sqft),
        security_deposit=as_decimal(order.security_deposit),
        estimated_amount=as_decimal(order.estimated_amount),
        rental_amount=financials["rental_amount"],
        rent_paid=financials["rent_paid"],
        outstanding_balance=financials["outstanding_balance"],
        dispatch_count=len(order.dispatches),
        created_at=order.created_at,
    )


def build_order_detail(order) -> RentalOrderDetailOut:
    summary = build_order_summary(order)
    financials = get_order_financials(order)
    has_dispatches = len(order.dispatches) > 0
    has_payments = len(order.payments) > 0
    outstanding_units = any(
        as_decimal(item.outstanding_quantity) > 0 for item in order.items
    )
    undelivered = any(as_decimal(item.undelivered_quantity) > 0 for item in order.items)

    can_edit = not has_dispatches and order.status in {
        OrderStatus.PENDING,
        OrderStatus.CONFIRMED,
    }
    can_delete = (
        not has_dispatches
        and not has_payments
        and order.invoice is None
        and order.status in {OrderStatus.PENDING, OrderStatus.CONFIRMED}
    )
    can_cancel = order.status in {
        OrderStatus.PENDING,
        OrderStatus.CONFIRMED,
    } and not has_dispatches
    can_dispatch = (
        order.status in DISPATCHABLE_STATUSES
        and undelivered
        and order.status != OrderStatus.COMPLETED
    )
    can_return = (
        outstanding_units
        and order.status
        in {
            OrderStatus.DISPATCHED,
            OrderStatus.ACTIVE,
            OrderStatus.PARTIALLY_RETURNED,
        }
    )
    has_dispatched_units = any(
        as_decimal(item.dispatched_quantity) > 0 for item in order.items
    )
    can_complete = (
        has_dispatched_units
        and not outstanding_units
        and order.status
        in {
            OrderStatus.DISPATCHED,
            OrderStatus.ACTIVE,
            OrderStatus.PARTIALLY_RETURNED,
        }
    )

    return RentalOrderDetailOut(
        **summary.model_dump(),
        site_id=order.site_id,
        site_address=order.site_address,
        customer_phone=order.customer.phone if order.customer else "",
        notes=order.notes,
        items=[RentalItemOut.model_validate(item) for item in order.items],
        deposit_paid=financials["deposit_paid"],
        refunds_paid=financials["refunds_paid"],
        return_count=len(order.returns),
        invoice_id=order.invoice.id if order.invoice else None,
        can_edit=can_edit,
        can_delete=can_delete,
        can_cancel=can_cancel,
        can_dispatch=can_dispatch,
        can_return=can_return,
        can_complete=can_complete,
    )
