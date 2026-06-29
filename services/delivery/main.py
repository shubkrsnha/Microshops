import os
import time
from datetime import date, datetime, timedelta, timezone

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Column, Date, DateTime, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from prometheus_fastapi_instrumentator import Instrumentator


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./delivery.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "local-internal-key")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

app = FastAPI(title="Delivery Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus metrics endpoint
Instrumentator().instrument(app).expose(app)

class Delivery(Base):
    __tablename__ = "deliveries"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, nullable=False, unique=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    status = Column(String(40), nullable=False, default="pending")
    estimated_delivery_date = Column(Date, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class CreateDeliveryRequest(BaseModel):
    order_id: int
    user_id: int


class UpdateDeliveryRequest(BaseModel):
    status: str


class DeliveryResponse(BaseModel):
    id: int
    order_id: int
    user_id: int
    status: str
    estimated_delivery_date: date
    created_at: datetime


VALID_STATUSES = {"pending", "packed", "shipped", "out_for_delivery", "delivered"}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def wait_for_database():
    for _ in range(30):
        try:
            Base.metadata.create_all(bind=engine)
            return
        except Exception:
            time.sleep(1)
    Base.metadata.create_all(bind=engine)


@app.on_event("startup")
def startup():
    wait_for_database()


def current_user_id(authorization: str | None = Header(default=None)) -> int:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    try:
        payload = jwt.decode(authorization.removeprefix("Bearer ").strip(), JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return int(payload["sub"])
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc


def require_internal_key(x_internal_key: str | None = Header(default=None)):
    if x_internal_key != INTERNAL_API_KEY:
        raise HTTPException(status_code=403, detail="Invalid internal API key")


def delivery_response(delivery: Delivery) -> DeliveryResponse:
    return DeliveryResponse(
        id=delivery.id,
        order_id=delivery.order_id,
        user_id=delivery.user_id,
        status=delivery.status,
        estimated_delivery_date=delivery.estimated_delivery_date,
        created_at=delivery.created_at,
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "delivery"}


@app.post("/internal/deliveries", response_model=DeliveryResponse, dependencies=[Depends(require_internal_key)])
def create_delivery(payload: CreateDeliveryRequest, db: Session = Depends(get_db)):
    delivery = db.query(Delivery).filter(Delivery.order_id == payload.order_id).first()
    if delivery:
        return delivery_response(delivery)
    delivery = Delivery(
        order_id=payload.order_id,
        user_id=payload.user_id,
        status="pending",
        estimated_delivery_date=date.today() + timedelta(days=5),
    )
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return delivery_response(delivery)


@app.get("/deliveries/order/{order_id}", response_model=DeliveryResponse)
def get_delivery(order_id: int, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    delivery = db.query(Delivery).filter(Delivery.order_id == order_id, Delivery.user_id == user_id).first()
    if not delivery:
        raise HTTPException(status_code=404, detail="Delivery not found")
    return delivery_response(delivery)


@app.patch("/internal/deliveries/{order_id}", response_model=DeliveryResponse, dependencies=[Depends(require_internal_key)])
def update_delivery(order_id: int, payload: UpdateDeliveryRequest, db: Session = Depends(get_db)):
    if payload.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid delivery status")
    delivery = db.query(Delivery).filter(Delivery.order_id == order_id).first()
    if not delivery:
        raise HTTPException(status_code=404, detail="Delivery not found")
    delivery.status = payload.status
    db.commit()
    db.refresh(delivery)
    return delivery_response(delivery)
