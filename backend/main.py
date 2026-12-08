import datetime
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from database import Base, SessionLocal, engine
from models import Consumer, get_or_create_tariff
from routers import billing

BACKEND_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BACKEND_DIR.parent / "frontend"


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
    """Initializes database tables, tariff settings, and sample consumer data on boot."""
    Base.metadata.create_all(bind=engine)
    seed_initial_data()
    yield


app = FastAPI(
    title="PowerGrid Electricity Billing Portal",
    description="Role-Based Customer Self-Service & Admin Billing Management System",
    version="5.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routes first so /api/* takes priority over static frontend files
app.include_router(billing.router)

# Mount the flat frontend folder (index.html, style.css, script.js) at the root URL
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
