import sqlite3
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field


app = FastAPI(title="Order Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("orders.db")
PRODUCT_SERVICE_URL = "http://127.0.0.1:8001"
USER_SERVICE_URL = "http://127.0.0.1:8002"
INVENTORY_SERVICE_URL = "http://127.0.0.1:8004"
PAYMENT_SERVICE_URL = "http://127.0.0.1:8005"


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)


class PaymentDetails(BaseModel):
    card_holder: str | None = Field(default=None, min_length=3)
    card_number: str | None = None
    expiry_month: int | None = Field(default=None, ge=1, le=12)
    expiry_year: int | None = Field(default=None, ge=2024, le=2100)
    cvv: str | None = None


class OrderCreate(BaseModel):
    user_id: int
    items: list[OrderItemCreate] = Field(..., min_length=1)
    payment: PaymentDetails | None = None


class OrderItemResponse(BaseModel):
    product_id: int
    quantity: int
    price: float


class OrderResponse(BaseModel):
    id: int
    user_id: int
    status: str
    total_value: float
    items: list[OrderItemResponse]


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                total_value REAL NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                price REAL NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id)
            )
            """
        )


def fetch_order(order_id: int) -> OrderResponse | None:
    with get_connection() as connection:
        order_row = connection.execute(
            "SELECT id, user_id, status, total_value FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()

        if not order_row:
            return None

        item_rows = connection.execute(
            """
            SELECT product_id, quantity, price
            FROM order_items
            WHERE order_id = ?
            ORDER BY id
            """,
            (order_id,),
        ).fetchall()

    items = [
        OrderItemResponse(
            product_id=row["product_id"],
            quantity=row["quantity"],
            price=row["price"],
        )
        for row in item_rows
    ]

    return OrderResponse(
        id=order_row["id"],
        user_id=order_row["user_id"],
        status=order_row["status"],
        total_value=order_row["total_value"],
        items=items,
    )


def create_order_record(user_id: int, total_value: float, items: list[OrderItemResponse]) -> int:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO orders (user_id, status, total_value)
            VALUES (?, ?, ?)
            """,
            (user_id, "CRIADO", total_value),
        )
        order_id = cursor.lastrowid

        for item in items:
            connection.execute(
                """
                INSERT INTO order_items (order_id, product_id, quantity, price)
                VALUES (?, ?, ?, ?)
                """,
                (order_id, item.product_id, item.quantity, item.price),
            )

    return order_id


def update_order_status(order_id: int, new_status: str) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (new_status, order_id),
        )


def build_service_error(service_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Falha de comunicacao com o {service_name}",
    )


async def request_service(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    service_name: str,
    json_body: dict[str, Any] | None = None,
) -> httpx.Response:
    try:
        response = await client.request(method, url, json=json_body)
    except httpx.RequestError as exc:
        raise build_service_error(service_name) from exc
    return response


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "order-service", "status": "running", "database": str(DB_PATH.name)}


@app.get("/orders/{order_id}", response_model=OrderResponse, status_code=status.HTTP_200_OK)
def get_order(order_id: int):
    order = fetch_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pedido nao encontrado")
    return order


@app.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(payload: OrderCreate):
    async with httpx.AsyncClient(timeout=5.0) as client:
        user_response = await request_service(
            client,
            "GET",
            f"{USER_SERVICE_URL}/users/{payload.user_id}",
            "User Service",
        )
        if user_response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario nao encontrado")
        if user_response.status_code != status.HTTP_200_OK:
            raise build_service_error("User Service")

        order_items: list[OrderItemResponse] = []
        stock_updates: list[dict[str, int]] = []
        total_value = 0.0

        for item in payload.items:
            product_response = await request_service(
                client,
                "GET",
                f"{PRODUCT_SERVICE_URL}/products/{item.product_id}",
                "Product Service",
            )
            if product_response.status_code == status.HTTP_404_NOT_FOUND:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Produto {item.product_id} nao encontrado",
                )
            if product_response.status_code != status.HTTP_200_OK:
                raise build_service_error("Product Service")

            product_data = product_response.json()
            price = float(product_data["price"])

            inventory_response = await request_service(
                client,
                "GET",
                f"{INVENTORY_SERVICE_URL}/inventory/{item.product_id}",
                "Inventory Service",
            )
            if inventory_response.status_code != status.HTTP_200_OK:
                raise build_service_error("Inventory Service")

            inventory_data = inventory_response.json()
            available_quantity = int(inventory_data["quantity"])

            if item.quantity > available_quantity:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Estoque insuficiente para o produto {item.product_id}",
                )

            total_value += price * item.quantity
            order_items.append(
                OrderItemResponse(product_id=item.product_id, quantity=item.quantity, price=price)
            )
            stock_updates.append(
                {"product_id": item.product_id, "quantity": available_quantity - item.quantity}
            )

        order_id = create_order_record(payload.user_id, round(total_value, 2), order_items)

        payment_response = await request_service(
            client,
            "POST",
            f"{PAYMENT_SERVICE_URL}/payments",
            "Payment Service",
            json_body={
                "order_id": order_id,
                "amount": round(total_value, 2),
                **(payload.payment.model_dump() if payload.payment else {}),
            },
        )
        if payment_response.status_code != status.HTTP_201_CREATED:
            raise build_service_error("Payment Service")

        payment_data = payment_response.json()
        if payment_data["status"] == "RECUSADO":
            update_order_status(order_id, "CANCELADO")
            cancelled_order = fetch_order(order_id)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Pagamento recusado",
                    "order": cancelled_order.model_dump(),
                },
            )

        for stock_update in stock_updates:
            update_response = await request_service(
                client,
                "PUT",
                f"{INVENTORY_SERVICE_URL}/inventory/{stock_update['product_id']}",
                "Inventory Service",
                json_body={"quantity": stock_update["quantity"]},
            )
            if update_response.status_code != status.HTTP_200_OK:
                raise build_service_error("Inventory Service")

        update_order_status(order_id, "PAGO")
        return fetch_order(order_id)
