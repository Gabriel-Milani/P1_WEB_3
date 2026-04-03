import sqlite3
from pathlib import Path

from fastapi import FastAPI, status
from pydantic import BaseModel, Field


app = FastAPI(title="Payment Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("payments.db")


class PaymentCreate(BaseModel):
    order_id: int
    amount: float = Field(..., gt=0)


class PaymentResponse(BaseModel):
    payment_id: int
    order_id: int
    status: str


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL
            )
            """
        )


def map_payment(row: sqlite3.Row) -> PaymentResponse:
    return PaymentResponse(
        payment_id=row["payment_id"],
        order_id=row["order_id"],
        status=row["status"],
    )


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "payment-service", "status": "running", "database": str(DB_PATH.name)}


@app.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def process_payment(payload: PaymentCreate):
    payment_status = "APROVADO" if payload.amount <= 10000 else "RECUSADO"

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO payments (order_id, amount, status)
            VALUES (?, ?, ?)
            """,
            (payload.order_id, payload.amount, payment_status),
        )
        payment_id = cursor.lastrowid

        row = connection.execute(
            "SELECT payment_id, order_id, status FROM payments WHERE payment_id = ?",
            (payment_id,),
        ).fetchone()

    return map_payment(row)
