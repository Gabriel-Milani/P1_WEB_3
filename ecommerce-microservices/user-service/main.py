import sqlite3
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field, field_validator


app = FastAPI(title="User Service", version="1.0.0")

DB_PATH = Path(__file__).with_name("users.db")


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserCreate(BaseModel):
    name: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Email invalido")
        return normalized


class UserResponse(BaseModel):
    id: int
    name: str
    email: str


class UserLogin(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Email invalido")
        return normalized


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                password TEXT NOT NULL
            )
            """
        )


def map_user(row: sqlite3.Row) -> UserResponse:
    return UserResponse(id=row["id"], name=row["name"], email=row["email"])


@app.on_event("startup")
def startup_event():
    init_db()


@app.get("/")
def read_root():
    return {"service": "user-service", "status": "running", "database": str(DB_PATH.name)}


@app.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (name, email, password)
            VALUES (?, ?, ?)
            """,
            (payload.name, payload.email, payload.password),
        )
        user_id = cursor.lastrowid

        row = connection.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    return map_user(row)


@app.get("/users/{user_id}", response_model=UserResponse, status_code=status.HTTP_200_OK)
def get_user(user_id: int):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario nao encontrado")
    return map_user(row)


@app.post("/auth/login", response_model=UserResponse, status_code=status.HTTP_200_OK)
def login(payload: UserLogin):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, name, email, password FROM users WHERE email = ?",
            (payload.email,),
        ).fetchone()

    if not row or row["password"] != payload.password:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email ou senha invalidos")
    return map_user(row)
