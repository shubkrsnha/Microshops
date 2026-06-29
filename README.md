# Ecommerce Microservices MVP

This project is a local ecommerce demo built with React and Python FastAPI microservices.

## Services

- Frontend: React + Vite at `http://localhost:5173`
- Account service: register/login/current user at `http://localhost:8001`
- Catalog service: products and categories at `http://localhost:8002`
- Cart/Order service: cart and orders at `http://localhost:8003`
- Payment service: mock payment at `http://localhost:8004`
- Delivery service: delivery tracking at `http://localhost:8005`

Each backend service owns its own PostgreSQL database in Docker Compose.

## Run Locally

```bash
docker compose up --build
```

Open:

```text
http://localhost:5173
```

## Demo Flow

1. Register with name, email, phone number, and password.
2. Login using email or phone number.
3. Browse products by category.
4. Add items to cart.
5. Create an order from the cart.
6. Pay with mock payment.
7. Track delivery status for the order.

## Notes

- Payment is mocked for the MVP.
- JWT auth uses the shared `JWT_SECRET` configured in Docker Compose.
- Tables are created automatically on service startup for easy local development.
