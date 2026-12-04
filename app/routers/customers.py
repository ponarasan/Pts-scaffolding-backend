from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.rental import RentalOrder
from ..schemas.customer import CustomerCreate, CustomerOut, CustomerUpdate
from ..schemas.payment import PaymentOut
from ..services.order_data import build_order_summary
from ..utils.deps import get_current_user

router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[CustomerOut])
def list_customers(
    search: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(Customer)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.name.ilike(term),
                Customer.company_name.ilike(term),
                Customer.phone.ilike(term),
                Customer.email.ilike(term),
                Customer.gst_number.ilike(term),
            )
        )
    stmt = stmt.order_by(Customer.name.asc()).offset(skip).limit(limit)
    return db.scalars(stmt).all()


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(payload: CustomerCreate, db: Session = Depends(get_db)):
    customer = Customer(**payload.model_dump())
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int, payload: CustomerUpdate, db: Session = Depends(get_db)
):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(customer, field, value)
    if not customer.name.strip() or not customer.phone.strip():
        raise HTTPException(status_code=400, detail="Name and phone are required")
    db.commit()
    db.refresh(customer)
    return customer


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    order_count = db.scalar(
        select(RentalOrder.id).where(RentalOrder.customer_id == customer_id).limit(1)
    )
    if order_count:
        raise HTTPException(
            status_code=409,
            detail="This customer has rental history and cannot be deleted.",
        )
    db.delete(customer)
    db.commit()
    return None


@router.get("/{customer_id}/history")
def customer_history(customer_id: int, db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    orders = db.scalars(
        select(RentalOrder)
        .where(RentalOrder.customer_id == customer_id)
        .options(
            selectinload(RentalOrder.customer),
            selectinload(RentalOrder.items),
            selectinload(RentalOrder.dispatches),
            selectinload(RentalOrder.returns),
            selectinload(RentalOrder.payments),
        )
        .order_by(RentalOrder.created_at.desc())
    ).all()
    payments = sorted(customer.payments, key=lambda p: (p.payment_date, p.id), reverse=True)

    summaries = [build_order_summary(order) for order in orders]
    total_billed = sum(float(order.rental_amount) for order in summaries)
    total_paid = sum(float(order.rent_paid) for order in summaries)
    total_outstanding = sum(float(order.outstanding_balance) for order in summaries)

    return {
        "customer": CustomerOut.model_validate(customer),
        "rentals": summaries,
        "payments": [PaymentOut.model_validate(p) for p in payments],
        "totals": {
            "total_orders": len(orders),
            "active_orders": sum(
                1
                for order in orders
                if order.status
                not in {"Pending", "Completed", "Cancelled"}
            ),
            "total_billed": round(total_billed, 2),
            "total_paid": round(total_paid, 2),
            "total_outstanding": round(total_outstanding, 2),
            "security_deposit_required": round(
                sum(float(order.security_deposit) for order in orders), 2
            ),
        },
    }
