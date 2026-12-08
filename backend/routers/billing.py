import datetime
import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth import ADMIN_PASSWORD, ADMIN_USERNAME, create_access_token, require_admin
from database import get_db
from models import Bill, Consumer, generate_service_number, get_or_create_tariff
from schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    BillGenerateRequest,
    BillOut,
    BillPayRequest,
    ConsumerCreate,
    ConsumerLookupResponse,
    ConsumerOut,
    DashboardStatsOut,
    TariffConfigOut,
    TariffConfigUpdate,
)

router = APIRouter(prefix="/api", tags=["Electricity Portal API"])


def serialize_bill(bill: Bill, latest_bill_id: int | None) -> BillOut:
    """Builds a BillOut response and locks payment on older unpaid bills once a newer bill exists."""
    is_latest = latest_bill_id is None or bill.id == latest_bill_id
    out = BillOut.model_validate(bill)
    out.is_latest_bill = is_latest

    if bill.status == "Unpaid" and not is_latest:
        out.can_pay_directly = False
        out.payment_lock_note = (
            "A newer bill has been generated with this unpaid balance carried forward. "
            "Please pay the complete bill including this month's charges in the current bill."
        )
    elif bill.status == "Unpaid":
        out.can_pay_directly = True
        out.payment_lock_note = None
    else:
        out.can_pay_directly = False
        out.payment_lock_note = None

    return out


# ==============================================================================
# AUTHENTICATION & ROLE-BASED ACCESS CONTROL ENDPOINTS
# ==============================================================================

@router.post("/auth/login", response_model=AdminLoginResponse)
def admin_login(payload: AdminLoginRequest):
    """Authenticates an Admin user and returns a signed Bearer token."""
    if payload.username.strip() != ADMIN_USERNAME or payload.password != ADMIN_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin username or password.",
        )
    token = create_access_token(username=ADMIN_USERNAME, role="admin")
    return AdminLoginResponse(access_token=token, username=ADMIN_USERNAME, role="admin")


@router.get("/auth/verify")
def verify_admin_session(claims: dict = Depends(require_admin)):
    """Confirms whether the stored admin Bearer token is still valid."""
    return {"authenticated": True, "username": claims["sub"], "role": claims["role"]}


# ==============================================================================
# PUBLIC & CUSTOMER PORTAL ENDPOINTS (No Admin Login Required)
# ==============================================================================

@router.get("/tariff", response_model=TariffConfigOut)
def get_active_tariff(db: Session = Depends(get_db)):
    """Returns the current admin-configured tariff rate, fixed charge, GST, and penalty rules."""
    return get_or_create_tariff(db)


@router.get("/get-consumer", response_model=ConsumerLookupResponse)
def get_consumer_details(
    service_number: str = Query(..., description="Consumer Service Number (e.g. SERV-101)"),
    db: Session = Depends(get_db),
):
    """Allows a customer or admin to look up a Service Number and inspect all bills."""
    service_no = service_number.strip().upper()
    consumer = db.query(Consumer).filter(Consumer.service_number == service_no).first()
    tariff = get_or_create_tariff(db)

    if not consumer:
        return ConsumerLookupResponse(success=False, error="Service Number not found.")

    consumer_bills = (
        db.query(Bill)
        .filter(Bill.consumer_id == consumer.id)
        .order_by(Bill.id.desc())
        .all()
    )
    latest_id = consumer_bills[0].id if consumer_bills else None
    serialized_bills = [serialize_bill(b, latest_id) for b in consumer_bills]

    return ConsumerLookupResponse(
        success=True,
        consumer=ConsumerOut.model_validate(consumer),
        tariff=TariffConfigOut.model_validate(tariff),
        has_bill=len(serialized_bills) > 0,
        latest_bill=serialized_bills[0] if serialized_bills else None,
        bills=serialized_bills,
    )


@router.post("/bills/{bill_id}/pay", response_model=BillOut)
def pay_bill(
    bill_id: int,
    payload: BillPayRequest = BillPayRequest(),
    db: Session = Depends(get_db),
):
    """Processes payment for the current bill and settles any carried-forward unpaid bills."""
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found.")

    latest_bill = (
        db.query(Bill)
        .filter(Bill.consumer_id == bill.consumer_id)
        .order_by(Bill.id.desc())
        .first()
    )
    latest_id = latest_bill.id if latest_bill else bill.id

    # Enforce rule: older unpaid bills cannot be paid separately once a newer bill exists
    if bill.status == "Unpaid" and bill.id != latest_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Previous bill payment is locked because a newer bill has been generated. "
                "Please pay the complete bill including this month's charges in the current bill."
            ),
        )

    if bill.status == "Unpaid":
        now = datetime.datetime.now()
        txn_id = f"TXN-{uuid.uuid4().hex[:10].upper()}"
        bill.status = "Paid"
        bill.payment_mode = payload.payment_mode
        bill.transaction_id = txn_id
        bill.payment_date = now

        # Mark any earlier unpaid bills that were consolidated into this bill as Settled
        older_unpaid = (
            db.query(Bill)
            .filter(
                Bill.consumer_id == bill.consumer_id,
                Bill.id < bill.id,
                Bill.status == "Unpaid",
            )
            .all()
        )
        for old_bill in older_unpaid:
            old_bill.status = "Settled"
            old_bill.payment_mode = f"Consolidated in {bill.bill_number}"
            old_bill.transaction_id = txn_id
            old_bill.payment_date = now

        db.commit()
        db.refresh(bill)

    return serialize_bill(bill, latest_id)


# ==============================================================================
# ADMIN-ONLY OPERATIONS (Protected by require_admin RBAC dependency)
# ==============================================================================

@router.put("/admin/tariff", response_model=TariffConfigOut)
def update_tariff_settings(
    payload: TariffConfigUpdate,
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    """Allows the Admin to update rate/unit, fixed charge, GST %, and overdue penalty %."""
    config = get_or_create_tariff(db)
    config.rate_per_unit = payload.rate_per_unit
    config.fixed_charge = payload.fixed_charge
    config.gst_percent = payload.gst_percent
    config.penalty_percent = payload.penalty_percent
    db.commit()
    db.refresh(config)
    return config


@router.get("/admin/dashboard", response_model=DashboardStatsOut)
def get_admin_dashboard_stats(
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    """Aggregates portal-wide consumer, consumption, revenue, and pending dues metrics."""
    total_consumers = db.query(Consumer).count()
    bills = db.query(Bill).all()
    total_bills = len(bills)
    paid_bills = sum(1 for b in bills if b.status == "Paid")
    unpaid_bills = sum(1 for b in bills if b.status == "Unpaid")
    total_units = sum(b.units_consumed for b in bills)

    collected_revenue = sum(
        (Decimal(str(b.total_amount)) for b in bills if b.status == "Paid"),
        Decimal("0.00"),
    )

    # Pending dues equals the total_amount of each consumer's latest unpaid bill (already consolidated)
    pending_dues = Decimal("0.00")
    for consumer in db.query(Consumer).all():
        latest = (
            db.query(Bill)
            .filter(Bill.consumer_id == consumer.id)
            .order_by(Bill.id.desc())
            .first()
        )
        if latest and latest.status == "Unpaid":
            pending_dues += Decimal(str(latest.total_amount))

    return DashboardStatsOut(
        total_consumers=total_consumers,
        total_bills=total_bills,
        paid_bills=paid_bills,
        unpaid_bills=unpaid_bills,
        total_units_billed=total_units,
        collected_revenue=collected_revenue.quantize(Decimal("0.01")),
        pending_dues=pending_dues.quantize(Decimal("0.01")),
    )


@router.get("/consumers", response_model=list[ConsumerOut])
def list_consumers(
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    """Returns the full consumer directory for the Admin console."""
    return db.query(Consumer).order_by(Consumer.id.desc()).all()


@router.post("/consumers", response_model=ConsumerOut, status_code=201)
def create_consumer(
    payload: ConsumerCreate,
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    """Registers a new electricity consumer and assigns the next sequential SERV-XXX ID."""
    consumer = Consumer(
        service_number=generate_service_number(db),
        consumer_name=payload.consumer_name.strip(),
        aadhar_number=payload.aadhar_number.strip(),
        phone_number=payload.phone_number.strip(),
        meter_category=payload.meter_category.strip(),
        address=payload.address.strip(),
        service_start_date=payload.service_start_date or datetime.date.today(),
    )
    db.add(consumer)
    db.commit()
    db.refresh(consumer)
    return consumer


@router.post("/generate-bill", response_model=BillOut)
def generate_bill(
    payload: BillGenerateRequest,
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    """Generates a new monthly bill using the active admin tariff and carries forward any unpaid balance."""
    service_no = payload.service_number.strip().upper()
    consumer = db.query(Consumer).filter(Consumer.service_number == service_no).first()
    if not consumer:
        raise HTTPException(status_code=404, detail="Service Number not found.")

    if payload.units_consumed is not None:
        units = payload.units_consumed
        prev_r = payload.prev_reading
        curr_r = prev_r + units
    else:
        if payload.curr_reading < payload.prev_reading:
            raise HTTPException(
                status_code=400,
                detail="Current meter reading cannot be less than previous reading.",
            )
        prev_r = payload.prev_reading
        curr_r = payload.curr_reading
        units = curr_r - prev_r

    config = get_or_create_tariff(db)
    today = datetime.date.today()
    month_label = (payload.billing_month or "").strip() or today.strftime("%B %Y")

    bill = Bill(
        consumer_id=consumer.id,
        bill_number=f"BILL-{uuid.uuid4().hex[:8].upper()}",
        billing_month=month_label,
        prev_reading=prev_r,
        curr_reading=curr_r,
        issue_date=today,
        due_date=today + datetime.timedelta(days=15),
    )
    bill.calculate_totals(units, config, db)

    db.add(bill)
    db.commit()
    db.refresh(bill)
    return serialize_bill(bill, bill.id)
