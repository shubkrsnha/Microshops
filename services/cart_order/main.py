import os
import time
from datetime import datetime, timezone
from decimal import Decimal

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, create_engine
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker
from prometheus_fastapi_instrumentator import Instrumentator


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cart_order.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "local-internal-key")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

app = FastAPI(title="Cart and Order Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus metrics endpoint
Instrumentator().instrument(app).expose(app)

class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    product_id = Column(Integer, nullable=False)
    name = Column(String(180), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    image_url = Column(String(500), nullable=False)
    quantity = Column(Integer, nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    status = Column(String(40), nullable=False, default="created")
    total_amount = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    items = relationship("OrderItem", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, nullable=False)
    name = Column(String(180), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    image_url = Column(String(500), nullable=False)
    quantity = Column(Integer, nullable=False)


class CartItemRequest(BaseModel):
    product_id: int
    name: str
    price: float
    image_url: str
    quantity: int = 1


class QuantityRequest(BaseModel):
    quantity: int


class CartItemResponse(BaseModel):
    id: int
    product_id: int
    name: str
    price: float
    image_url: str
    quantity: int


class OrderItemResponse(BaseModel):
    id: int
    product_id: int
    name: str
    price: float
    image_url: str
    quantity: int


class OrderResponse(BaseModel):
    id: int
    status: str
    total_amount: float
    created_at: datetime
    items: list[OrderItemResponse]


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


def cart_response(item: CartItem) -> CartItemResponse:
    return CartItemResponse(id=item.id, product_id=item.product_id, name=item.name, price=float(item.price), image_url=item.image_url, quantity=item.quantity)


def order_response(order: Order) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        status=order.status,
        total_amount=float(order.total_amount),
        created_at=order.created_at,
        items=[
            OrderItemResponse(id=item.id, product_id=item.product_id, name=item.name, price=float(item.price), image_url=item.image_url, quantity=item.quantity)
            for item in order.items
        ],
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "cart_order"}


@app.get("/cart", response_model=list[CartItemResponse])
def get_cart(user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    return [cart_response(item) for item in db.query(CartItem).filter(CartItem.user_id == user_id).order_by(CartItem.id).all()]


@app.post("/cart", response_model=CartItemResponse)
def add_to_cart(payload: CartItemRequest, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    if payload.quantity < 1:
        raise HTTPException(status_code=400, detail="Quantity must be at least 1")
    item = db.query(CartItem).filter(CartItem.user_id == user_id, CartItem.product_id == payload.product_id).first()
    if item:
        item.quantity += payload.quantity
    else:
        item = CartItem(
            user_id=user_id,
            product_id=payload.product_id,
            name=payload.name,
            price=Decimal(str(payload.price)),
            image_url=payload.image_url,
            quantity=payload.quantity,
        )
        db.add(item)
    db.commit()
    db.refresh(item)
    return cart_response(item)


@app.put("/cart/{item_id}", response_model=CartItemResponse)
def update_cart_item(item_id: int, payload: QuantityRequest, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    if payload.quantity < 1:
        raise HTTPException(status_code=400, detail="Quantity must be at least 1")
    item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.user_id == user_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Cart item not found")
    item.quantity = payload.quantity
    db.commit()
    db.refresh(item)
    return cart_response(item)


@app.delete("/cart/{item_id}")
def remove_cart_item(item_id: int, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.user_id == user_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Cart item not found")
    db.delete(item)
    db.commit()
    return {"removed": True}


@app.post("/orders", response_model=OrderResponse)
def create_order(user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    cart_items = db.query(CartItem).filter(CartItem.user_id == user_id).order_by(CartItem.id).all()
    if not cart_items:
        raise HTTPException(status_code=400, detail="Cart is empty")
    total = sum(Decimal(item.price) * item.quantity for item in cart_items)
    order = Order(user_id=user_id, status="payment_pending", total_amount=total)
    db.add(order)
    db.flush()
    for item in cart_items:
        db.add(OrderItem(order_id=order.id, product_id=item.product_id, name=item.name, price=item.price, image_url=item.image_url, quantity=item.quantity))
        db.delete(item)
    db.commit()
    db.refresh(order)
    return order_response(order)


@app.get("/orders", response_model=list[OrderResponse])
def list_orders(user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    orders = db.query(Order).filter(Order.user_id == user_id).order_by(Order.id.desc()).all()
    return [order_response(order) for order in orders]


@app.get("/orders/{order_id}", response_model=OrderResponse)
def get_order(order_id: int, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_response(order)


@app.patch("/internal/orders/{order_id}/paid", response_model=OrderResponse, dependencies=[Depends(require_internal_key)])
def mark_order_paid(order_id: int, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = "paid"
    db.commit()
    db.refresh(order)
    return order_response(order)
