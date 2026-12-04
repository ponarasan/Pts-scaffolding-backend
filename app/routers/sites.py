from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models.customer import Customer
from ..models.rental import RentalOrder
from ..models.site import Site
from ..schemas.site import SiteCreate, SiteOut, SiteUpdate
from ..utils.deps import get_current_user

router = APIRouter(
    prefix="/sites", tags=["Sites"], dependencies=[Depends(get_current_user)]
)


@router.get("", response_model=list[SiteOut])
def list_sites(
    customer_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Site).options(selectinload(Site.customer))
    if customer_id:
        stmt = stmt.where(Site.customer_id == customer_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Site.name.ilike(term), Site.address.ilike(term)))
    stmt = stmt.order_by(Site.name.asc())
    return db.scalars(stmt).all()


@router.get("/{site_id}", response_model=SiteOut)
def get_site(site_id: int, db: Session = Depends(get_db)):
    site = db.scalar(
        select(Site).where(Site.id == site_id).options(selectinload(Site.customer))
    )
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


@router.post("", response_model=SiteOut, status_code=status.HTTP_201_CREATED)
def create_site(payload: SiteCreate, db: Session = Depends(get_db)):
    if db.get(Customer, payload.customer_id) is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    site = Site(**payload.model_dump())
    db.add(site)
    db.commit()
    return get_site(site.id, db)


@router.put("/{site_id}", response_model=SiteOut)
def update_site(site_id: int, payload: SiteUpdate, db: Session = Depends(get_db)):
    site = db.scalar(
        select(Site).where(Site.id == site_id).options(selectinload(Site.customer))
    )
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("customer_id") and data["customer_id"] != site.customer_id:
        if db.get(Customer, data["customer_id"]) is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        has_orders = db.scalar(
            select(RentalOrder.id).where(RentalOrder.site_id == site.id).limit(1)
        )
        if has_orders:
            raise HTTPException(
                status_code=409,
                detail="The customer cannot be changed for a site with rental history.",
            )
    for field, value in data.items():
        setattr(site, field, value)
    db.commit()
    return get_site(site.id, db)


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site(site_id: int, db: Session = Depends(get_db)):
    site = db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    has_orders = db.scalar(
        select(RentalOrder.id).where(RentalOrder.site_id == site_id).limit(1)
    )
    if has_orders:
        raise HTTPException(
            status_code=409,
            detail="This site is used by a rental order and cannot be deleted.",
        )
    db.delete(site)
    db.commit()
    return None
