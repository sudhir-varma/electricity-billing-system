import datetime
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from database import Base, SessionLocal, engine
from models import Consumer, get_or_create_tariff
from routers import billing

BACKEND_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BACKEND_DIR.parent / "frontend"


def ensure_sqlite_columns() -> None:
    """Safely adds newly introduced columns if an older SQLite database file is present."""
    if not str(engine.url).startswith("sqlite"):
        return

    inspector = inspect(engine)
    migrations = {
        "consumers": {
            "phone_number": "VARCHAR(15) NOT NULL DEFAULT '9876543210'",
            "meter_category": "VARCHAR(30) NOT NULL DEFAULT 'Domestic LT-1'",
        },
        "bills": {
            "billing_month": "VARCHAR(25) NOT NULL DEFAULT 'Current Cycle'",
            "prev_reading": "INTEGER NOT NULL DEFAULT 0",
            "curr_reading": "INTEGER NOT NULL DEFAULT 0",
            "rate_per_unit": "NUMERIC(8, 2) NOT NULL DEFAULT 4.50",
            "fixed_charge": "NUMERIC(8, 2) NOT NULL DEFAULT 50.00",
            "payment_mode": "VARCHAR(30)",
        },
    }

    with engine.begin() as conn:
        for table_name, columns in migrations.items():
            if not inspector.has_table(table_name):
                continue
            existing = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_def in columns.items():
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def seed_initial_data() -> None:
    """Creates default tariff rules and sample consumer SERV-101 on initial startup."""
    db = SessionLocal()
    try:
        get_or_create_tariff(db)
        if db.query(Consumer).count() == 0:
            demo_consumer = Consumer(
                service_number="SERV-101",
                consumer_name="Ramesh Kumar",
                aadhar_number="123456789012",
                phone_number="9849012345",
                meter_category="Domestic LT-1",
                address="Plot 42, Madhapur, Hyderabad, Telangana",
                service_start_date=datetime.date.today(),
            )
            db.add(demo_consumer)
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes database tables, upgrades legacy SQLite columns, and seeds sample data."""
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_columns()
    seed_initial_data()
    yield


app = FastAPI(
    title="PowerGrid Electricity Billing Portal",
    description="Role-Based Customer Self-Service & Admin Billing Management System",
    version="6.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(billing.router)
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
