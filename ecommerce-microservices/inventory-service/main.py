import sqlite3
from pathlib import Path

from fastapi import FastAPI, status
from pydantic import BaseModel, Field


app = FastAPI(title="Inventory Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("inventory.db")


class InventoryUpdate(BaseModel):
    quantity: int = Field(..., ge=0)


class InventoryResponse(BaseModel):
    product_id: int
    quantity: int


class InventoryUpdateResponse(InventoryResponse):
    updated: bool


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory (
                product_id INTEGER PRIMARY KEY,
                quantity INTEGER NOT NULL
            )
            """
        )


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "inventory-service", "status": "running", "database": str(DB_PATH.name)}


@app.get("/inventory/{product_id}", response_model=InventoryResponse, status_code=status.HTTP_200_OK)
def get_inventory(product_id: int):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT product_id, quantity FROM inventory WHERE product_id = ?",
            (product_id,),
        ).fetchone()

    quantity = row["quantity"] if row else 0
    return InventoryResponse(product_id=product_id, quantity=quantity)


@app.put("/inventory/{product_id}", response_model=InventoryUpdateResponse, status_code=status.HTTP_200_OK)
def update_inventory(product_id: int, payload: InventoryUpdate):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO inventory (product_id, quantity)
            VALUES (?, ?)
            ON CONFLICT(product_id) DO UPDATE SET quantity = excluded.quantity
            """,
            (product_id, payload.quantity),
        )

    return InventoryUpdateResponse(product_id=product_id, quantity=payload.quantity, updated=True)
