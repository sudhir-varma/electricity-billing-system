import datetime
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str = "admin"


class TariffConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rate_per_unit: Decimal
    fixed_charge: Decimal
    gst_percent: Decimal
    penalty_percent: Decimal
    updated_at: Optional[datetime.datetime] = None


class TariffConfigUpdate(BaseModel):
    rate_per_unit: Decimal = Field(..., gt=0, le=100)
    fixed_charge: Decimal = Field(default=Decimal("50.00"), ge=0, le=5000)
    gst_percent: Decimal = Field(default=Decimal("18.00"), ge=0, le=50)
    penalty_percent: Decimal = Field(default=Decimal("20.00"), ge=0, le=100)


class ConsumerCreate(BaseModel):
    consumer_name: str = Field(..., min_length=2, max_length=100)
    aadhar_number: str = Field(..., pattern=r"^\d{12}$", description="12-digit Aadhaar number")
    phone_number: str = Field(default="9876543210", min_length=10, max_length=15)
    meter_category: str = Field(default="Domestic LT-1", max_length=30)
    address: str = Field(..., min_length=3)
    service_start_date: Optional[datetime.date] = None


class ConsumerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service_number: str
    aadhar_number: str
    consumer_name: str
    phone_number: str
    meter_category: str
    address: str
    service_start_date: datetime.date


class BillGenerateRequest(BaseModel):
    service_number: str = Field(..., min_length=1)
    billing_month: Optional[str] = None
    prev_reading: int = Field(default=0, ge=0)
    curr_reading: int = Field(default=0, ge=0)
    units_consumed: Optional[int] = Field(default=None, ge=0)


class BillPayRequest(BaseModel):
    payment_mode: str = Field(default="UPI / Instant Pay", min_length=2, max_length=30)


class BillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    bill_number: str
    billing_month: str
    prev_reading: int
    curr_reading: int
    units_consumed: int
    rate_per_unit: Decimal
    fixed_charge: Decimal
    base_amount: Decimal
    gst_amount: Decimal
    previous_due: Decimal
    penalty_amount: Decimal
    total_amount: Decimal
    issue_date: datetime.date
    due_date: datetime.date
    status: str
    payment_mode: Optional[str] = None
    transaction_id: Optional[str] = None
    payment_date: Optional[datetime.datetime] = None
    is_latest_bill: bool = True
    can_pay_directly: bool = True
    payment_lock_note: Optional[str] = None
    consumer: ConsumerOut


class ConsumerLookupResponse(BaseModel):
    success: bool
    consumer: Optional[ConsumerOut] = None
    tariff: Optional[TariffConfigOut] = None
    has_bill: bool = False
    latest_bill: Optional[BillOut] = None
    bills: list[BillOut] = []
    error: Optional[str] = None


class DashboardStatsOut(BaseModel):
    total_consumers: int
    total_bills: int
    paid_bills: int
    unpaid_bills: int
    total_units_billed: int
    collected_revenue: Decimal
    pending_dues: Decimal
