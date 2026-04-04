import re
import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, status
from pydantic import BaseModel, Field, field_validator


app = FastAPI(title="Payment Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("payments.db")


class PaymentCreate(BaseModel):
    order_id: int
    amount: float = Field(..., gt=0)
    card_holder: str | None = Field(default=None, min_length=3)
    card_number: str | None = None
    expiry_month: int | None = Field(default=None, ge=1, le=12)
    expiry_year: int | None = Field(default=None, ge=2024, le=2100)
    cvv: str | None = None

    @field_validator("card_number")
    @classmethod
    def normalize_card_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = re.sub(r"\D", "", value)
        return normalized or None

    @field_validator("cvv")
    @classmethod
    def normalize_cvv(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = re.sub(r"\D", "", value)
        return normalized or None


class PaymentResponse(BaseModel):
    payment_id: int
    order_id: int
    status: str
    message: str
    card_last4: str | None = None
    card_brand: str | None = None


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
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                card_last4 TEXT,
                card_brand TEXT
            )
            """
        )

        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(payments)").fetchall()
        }
        if "message" not in columns:
            connection.execute(
                "ALTER TABLE payments ADD COLUMN message TEXT NOT NULL DEFAULT 'Pagamento processado'"
            )
        if "card_last4" not in columns:
            connection.execute("ALTER TABLE payments ADD COLUMN card_last4 TEXT")
        if "card_brand" not in columns:
            connection.execute("ALTER TABLE payments ADD COLUMN card_brand TEXT")


def map_payment(row: sqlite3.Row) -> PaymentResponse:
    return PaymentResponse(
        payment_id=row["payment_id"],
        order_id=row["order_id"],
        status=row["status"],
        message=row["message"],
        card_last4=row["card_last4"],
        card_brand=row["card_brand"],
    )


def detect_card_brand(card_number: str) -> str:
    if card_number.startswith("4"):
        return "Visa"
    if re.match(r"^5[1-5]", card_number):
        return "Mastercard"
    if re.match(r"^3[47]", card_number):
        return "American Express"
    if card_number.startswith("6"):
        return "Discover"
    return "Cartao"


def is_luhn_valid(card_number: str) -> bool:
    total = 0
    reverse_digits = card_number[::-1]
    for index, char in enumerate(reverse_digits):
        digit = int(char)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def validate_card(payload: PaymentCreate) -> tuple[str, str]:
    if not payload.card_number:
        return ("APROVADO" if payload.amount <= 10000 else "RECUSADO", "Pagamento processado sem cartao informado")

    if len(payload.card_number) < 13 or len(payload.card_number) > 19:
        return "RECUSADO", "Numero do cartao invalido"
    if not is_luhn_valid(payload.card_number):
        return "RECUSADO", "Cartao recusado pela operadora"
    if not payload.cvv or len(payload.cvv) not in {3, 4}:
        return "RECUSADO", "Codigo de seguranca invalido"
    if payload.expiry_month is None or payload.expiry_year is None:
        return "RECUSADO", "Validade do cartao incompleta"

    now = datetime.now()
    if (payload.expiry_year, payload.expiry_month) < (now.year, now.month):
        return "RECUSADO", "Cartao expirado"
    if payload.card_number == "4000000000000002":
        return "RECUSADO", "Transacao recusada pela operadora"
    if payload.amount > 10000:
        return "RECUSADO", "Limite insuficiente para esta compra"
    return "APROVADO", "Pagamento aprovado"


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "payment-service", "status": "running", "database": str(DB_PATH.name)}


@app.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def process_payment(payload: PaymentCreate):
    payment_status, payment_message = validate_card(payload)
    card_last4 = payload.card_number[-4:] if payload.card_number else None
    card_brand = detect_card_brand(payload.card_number) if payload.card_number else None

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO payments (order_id, amount, status, message, card_last4, card_brand)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (payload.order_id, payload.amount, payment_status, payment_message, card_last4, card_brand),
        )
        payment_id = cursor.lastrowid

        row = connection.execute(
            """
            SELECT payment_id, order_id, status, message, card_last4, card_brand
            FROM payments
            WHERE payment_id = ?
            """,
            (payment_id,),
        ).fetchone()

    return map_payment(row)
