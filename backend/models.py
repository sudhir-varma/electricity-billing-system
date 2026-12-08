import datetime
from decimal import Decimal
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Session, relationship
from database import Base


def generate_service_number(db: Session) -> str:
    """Creates the next sequential service number (e.g. SERV-101, SERV-102) based on the latest record."""
    last_consumer = db.query(Consumer).order_by(Consumer.id.desc()).first()
    if last_consumer and last_consumer.service_number.startswith("SERV-"):
        try:
            last_number = int(last_consumer.service_number.split("-")[1])
            return f"SERV-{last_number + 1}"
        except (IndexError, ValueError):
            pass
    return "SERV-101"


class TariffConfig(Base):
    """Stores admin-configurable tariff rates, fixed charges, tax, and late-fee rules."""
    __tablename__ = "tariff_config"

    id = Column(Integer, primary_key=True, index=True)
    rate_per_unit = Column(Numeric(8, 2), default=Decimal("4.50"), nullable=False)
    fixed_charge = Column(Numeric(8, 2), default=Decimal("50.00"), nullable=False)
    gst_percent = Column(Numeric(5, 2), default=Decimal("18.00"), nullable=False)
    penalty_percent = Column(Numeric(5, 2), default=Decimal("20.00"), nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.now, onupdate=datetime.datetime.now)


def get_or_create_tariff(db: Session) -> TariffConfig:
    """Fetches the active tariff settings row, creating default rates on first run."""
    config = db.query(TariffConfig).first()
    if not config:
        config = TariffConfig(
            rate_per_unit=Decimal("4.50"),
            fixed_charge=Decimal("50.00"),
            gst_percent=Decimal("18.00"),
            penalty_percent=Decimal("20.00"),
        )
        db.add(config)
        db.commit()
        db.refresh(config)
    return config


class Consumer(Base):
    __tablename__ = "consumers"

    id = Column(Integer, primary_key=True, index=True)
    service_number = Column(String(20), unique=True, index=True, nullable=False)
    aadhar_number = Column(String(12), nullable=False)
    consumer_name = Column(String(100), nullable=False)
    phone_number = Column(String(15), default="9876543210", nullable=False)
    meter_category = Column(String(30), default="Domestic LT-1", nullable=False)
    address = Column(Text, nullable=False)
    service_start_date = Column(Date, default=datetime.date.today, nullable=False)

    bills = relationship("Bill", back_populates="consumer", cascade="all, delete-orphan")


class Bill(Base):
    __tablename__ = "bills"

    id = Column(Integer, primary_key=True, index=True)
    consumer_id = Column(Integer, ForeignKey("consumers.id", ondelete="CASCADE"), nullable=False)
    bill_number = Column(String(30), unique=True, index=True, nullable=False)
    billing_month = Column(String(25), nullable=False)
    prev_reading = Column(Integer, default=0, nullable=False)
    curr_reading = Column(Integer, default=0, nullable=False)
    units_consumed = Column(Integer, default=0, nullable=False)

    # Tariff snapshot locked at bill generation time
    rate_per_unit = Column(Numeric(8, 2), default=Decimal("4.50"), nullable=False)
    fixed_charge = Column(Numeric(8, 2), default=Decimal("50.00"), nullable=False)
    base_amount = Column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    gst_amount = Column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)

    # Unpaid balance carry-forward and overdue penalty
    previous_due = Column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    penalty_amount = Column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)

    # Dates and payment tracking
    issue_date = Column(Date, default=datetime.date.today, nullable=False)
    due_date = Column(Date, nullable=False)
    status = Column(String(20), default="Unpaid", nullable=False)
    payment_mode = Column(String(30), nullable=True)
    transaction_id = Column(String(50), nullable=True)
    payment_date = Column(DateTime, nullable=True)

    consumer = relationship("Consumer", back_populates="bills")

    def calculate_totals(self, units: int, config: TariffConfig, db: Session) -> None:
        """Applies the admin-configured tariff, fixed charge, GST, and unpaid balance carry-forward."""
        self.units_consumed = units
        self.rate_per_unit = Decimal(str(config.rate_per_unit))
        self.fixed_charge = Decimal(str(config.fixed_charge))
        gst_rate = Decimal(str(config.gst_percent)) / Decimal("100")
        penalty_rate = Decimal(str(config.penalty_percent)) / Decimal("100")

        energy_charge = (Decimal(units) * self.rate_per_unit).quantize(Decimal("0.01"))
        self.base_amount = (energy_charge + self.fixed_charge).quantize(Decimal("0.01"))
        self.gst_amount = (self.base_amount * gst_rate).quantize(Decimal("0.01"))

        # Check if this consumer has an older unpaid bill to carry forward
        query = db.query(Bill).filter(Bill.consumer_id == self.consumer_id)
        if self.id is not None:
            query = query.filter(Bill.id != self.id)
        previous_bill = query.order_by(Bill.id.desc()).first()

        if previous_bill and previous_bill.status == "Unpaid":
            self.previous_due = Decimal(str(previous_bill.total_amount))
            if datetime.date.today() > previous_bill.due_date:
                self.penalty_amount = (self.previous_due * penalty_rate).quantize(Decimal("0.01"))
            else:
                self.penalty_amount = Decimal("0.00")
        else:
            self.previous_due = Decimal("0.00")
            self.penalty_amount = Decimal("0.00")

        self.total_amount = (
            self.base_amount + self.gst_amount + self.previous_due + self.penalty_amount
        ).quantize(Decimal("0.01"))
