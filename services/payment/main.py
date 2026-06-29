import os
import time
from datetime import datetime, timezone

import httpx
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Integer, Numeric, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from prometheus_fastapi_instrumentator import Instrumentator



DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./payment.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "local-internal-key")
CART_ORDER_SERVICE_URL = os.getenv("CART_ORDER_SERVICE_URL", "http://localhost:8003")
DELIVERY_SERVICE_URL = os.getenv("DELIVERY_SERVICE_URL", "http://localhost:8005")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

app = FastAPI(title="Payment Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus metrics endpoint
Instrumentator().instrument(app).expose(app)

class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    order_id = Column(Integer, nullable=False, index=True)
    amount = Column(Numeric(10, 2), nullable=False)
    status = Column(String(40), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class PaymentRequest(BaseModel):
    order_id: int
    amount: float
    simulate_success: bool = True


class PaymentResponse(BaseModel):
    id: int
    order_id: int
    amount: float
    status: str
    created_at: datetime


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


def payment_response(payment: Payment) -> PaymentResponse:
    return PaymentResponse(id=payment.id, order_id=payment.order_id, amount=float(payment.amount), status=payment.status, created_at=payment.created_at)


@app.get("/health")
def health():
    return {"status": "ok", "service": "payment"}


@app.post("/payments/pay", response_model=PaymentResponse)
async def pay(payload: PaymentRequest, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")

    status_value = "success" if payload.simulate_success else "failed"
    payment = Payment(user_id=user_id, order_id=payload.order_id, amount=payload.amount, status=status_value)
    db.add(payment)
    db.commit()
    db.refresh(payment)

    if status_value == "success":
        headers = {"x-internal-key": INTERNAL_API_KEY}
        async with httpx.AsyncClient(timeout=10) as client:
            order_response = await client.patch(f"{CART_ORDER_SERVICE_URL}/internal/orders/{payload.order_id}/paid", headers=headers)
            if order_response.status_code >= 400:
                raise HTTPException(status_code=502, detail="Payment succeeded, but order update failed")
            delivery_response = await client.post(f"{DELIVERY_SERVICE_URL}/internal/deliveries", headers=headers, json={"order_id": payload.order_id, "user_id": user_id})
            if delivery_response.status_code >= 400:
                raise HTTPException(status_code=502, detail="Payment succeeded, but delivery creation failed")

    return payment_response(payment)
