import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field


app = FastAPI(title="Product Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("products.db")


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    price: float = Field(..., gt=0)
    category: str = Field(..., min_length=1)


class ProductResponse(ProductCreate):
    id: int


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price REAL NOT NULL,
                category TEXT NOT NULL
            )
            """
        )


def map_product(row: sqlite3.Row) -> ProductResponse:
    return ProductResponse(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        price=row["price"],
        category=row["category"],
    )


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "product-service", "status": "running", "database": str(DB_PATH.name)}


@app.get("/products", response_model=list[ProductResponse], status_code=status.HTTP_200_OK)
def list_products():
    with get_connection() as connection:
        rows = connection.execute("SELECT id, name, description, price, category FROM products ORDER BY id").fetchall()
    return [map_product(row) for row in rows]


@app.get("/products/{product_id}", response_model=ProductResponse, status_code=status.HTTP_200_OK)
def get_product(product_id: int):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, name, description, price, category FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produto nao encontrado")
    return map_product(row)


@app.post("/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO products (name, description, price, category)
            VALUES (?, ?, ?, ?)
            """,
            (payload.name, payload.description, payload.price, payload.category),
        )
        product_id = cursor.lastrowid

        row = connection.execute(
            "SELECT id, name, description, price, category FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()

    return map_product(row)
