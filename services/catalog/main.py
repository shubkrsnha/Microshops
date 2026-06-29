import os
import time
from decimal import Decimal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Column, Integer, Numeric, String, Text, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./catalog.db")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

app = FastAPI(title="Catalog Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(180), nullable=False)
    category = Column(String(80), nullable=False, index=True)
    description = Column(Text, nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    image_url = Column(String(500), nullable=False)
    stock_quantity = Column(Integer, nullable=False, default=0)


class ProductResponse(BaseModel):
    id: int
    name: str
    category: str
    description: str
    price: float
    image_url: str
    stock_quantity: int


class StockUpdateRequest(BaseModel):
    stock_quantity: int


SEED_PRODUCTS = [
    ("Atomic Habits", "Books", "Practical guide to building good habits and breaking bad ones.", 14.99, "https://images.unsplash.com/photo-1544947950-fa07a98d237f?auto=format&fit=crop&w=900&q=80", 40),
    ("Clean Architecture", "Books", "Software design principles for maintainable systems.", 39.99, "https://images.unsplash.com/photo-1512820790803-83ca734da794?auto=format&fit=crop&w=900&q=80", 25),
    ("Cotton Summer Dress", "Dress", "Lightweight floral dress for everyday wear.", 49.50, "https://images.unsplash.com/photo-1515372039744-b8f02a3ae446?auto=format&fit=crop&w=900&q=80", 18),
    ("Classic Denim Jacket", "Dress", "Durable casual jacket with a relaxed fit.", 65.00, "https://images.unsplash.com/photo-1543076447-215ad9ba6923?auto=format&fit=crop&w=900&q=80", 14),
    ("Football", "Sports Equipments", "Match quality football with textured grip.", 24.75, "https://images.unsplash.com/photo-1575361204480-aadea25e6e68?auto=format&fit=crop&w=900&q=80", 55),
    ("Yoga Mat", "Sports Equipments", "Non-slip mat for home workouts and yoga sessions.", 29.00, "https://images.unsplash.com/photo-1592432678016-e910b452f9a2?auto=format&fit=crop&w=900&q=80", 35),
    ("Wireless Headphones", "Electronics", "Noise-isolating headphones with long battery life.", 89.99, "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=900&q=80", 22),
    ("Smart Watch", "Electronics", "Fitness tracking, notifications, and heart-rate monitoring.", 129.00, "https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=900&q=80", 16),
]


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


def seed_products(db: Session):
    if db.query(Product).count():
        return
    for name, category, description, price, image_url, stock in SEED_PRODUCTS:
        db.add(Product(name=name, category=category, description=description, price=Decimal(str(price)), image_url=image_url, stock_quantity=stock))
    db.commit()


@app.on_event("startup")
def startup():
    wait_for_database()
    db = SessionLocal()
    try:
        seed_products(db)
    finally:
        db.close()


def to_response(product: Product) -> ProductResponse:
    return ProductResponse(
        id=product.id,
        name=product.name,
        category=product.category,
        description=product.description,
        price=float(product.price),
        image_url=product.image_url,
        stock_quantity=product.stock_quantity,
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}


@app.get("/categories")
def categories(db: Session = Depends(get_db)):
    values = [row[0] for row in db.query(Product.category).distinct().order_by(Product.category).all()]
    return {"categories": values}


@app.get("/products", response_model=list[ProductResponse])
def products(category: str | None = Query(default=None), db: Session = Depends(get_db)):
    query = db.query(Product)
    if category:
        query = query.filter(Product.category == category)
    return [to_response(product) for product in query.order_by(Product.id).all()]


@app.get("/products/{product_id}", response_model=ProductResponse)
def product_detail(product_id: int, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return to_response(product)


@app.patch("/products/{product_id}/stock", response_model=ProductResponse)
def update_product_stock(product_id: int, payload: StockUpdateRequest, db: Session = Depends(get_db)):
    if payload.stock_quantity < 0:
        raise HTTPException(status_code=400, detail="Stock quantity cannot be negative")
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.stock_quantity = payload.stock_quantity
    db.commit()
    db.refresh(product)
    return to_response(product)
