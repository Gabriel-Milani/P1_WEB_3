import json
import os
import socket
import subprocess
import sys
import threading
import time
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = Path(__file__).resolve().parent
AUTH_COOKIE = "nm_auth"
LOGIN_REQUIRED_MESSAGE = "Faca login para acessar seu carrinho e finalizar a compra."
DEFAULT_AUTOSTART = os.getenv("FRONTEND_AUTOSTART_SERVICES", "1").lower() not in {"0", "false", "no"}

SERVICES = {
    "product-service": {"port": 8001, "path": BASE_DIR / "product-service"},
    "user-service": {"port": 8002, "path": BASE_DIR / "user-service"},
    "order-service": {"port": 8003, "path": BASE_DIR / "order-service"},
    "inventory-service": {"port": 8004, "path": BASE_DIR / "inventory-service"},
    "payment-service": {"port": 8005, "path": BASE_DIR / "payment-service"},
}

PROCESS_REGISTRY: dict[str, subprocess.Popen] = {}
PROCESS_LOCK = threading.Lock()


def is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def cleanup_finished_processes() -> None:
    with PROCESS_LOCK:
        finished = [name for name, process in PROCESS_REGISTRY.items() if process.poll() is not None]
        for name in finished:
            PROCESS_REGISTRY.pop(name, None)


def start_service(service_name: str) -> tuple[bool, str]:
    config = SERVICES[service_name]
    port = config["port"]

    cleanup_finished_processes()
    if is_port_open(port):
        return False, f"{service_name} ja esta respondendo na porta {port}."

    with PROCESS_LOCK:
        current_process = PROCESS_REGISTRY.get(service_name)
        if current_process and current_process.poll() is None:
            return False, f"{service_name} ja foi iniciado pelo frontend."

        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=config["path"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        PROCESS_REGISTRY[service_name] = process

    for _ in range(20):
        if process.poll() is not None:
            cleanup_finished_processes()
            return False, f"{service_name} encerrou logo apos a inicializacao."
        if is_port_open(port):
            return True, f"{service_name} iniciado com sucesso."
        time.sleep(0.3)

    return True, f"{service_name} iniciado; aguardando disponibilidade completa."


def stop_all_services() -> None:
    for name in SERVICES:
        cleanup_finished_processes()
        with PROCESS_LOCK:
            process = PROCESS_REGISTRY.get(name)
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            with PROCESS_LOCK:
                PROCESS_REGISTRY.pop(name, None)


def start_all_services() -> None:
    ordered_names = [
        "product-service",
        "user-service",
        "inventory-service",
        "payment-service",
        "order-service",
    ]
    with ThreadPoolExecutor(max_workers=len(ordered_names)) as executor:
        futures = [executor.submit(start_service, name) for name in ordered_names]
        for future in as_completed(futures):
            future.result()


async def fetch_json(client: httpx.AsyncClient, url: str):
    try:
        response = await client.get(url)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        return None


async def post_json(client: httpx.AsyncClient, url: str, payload: dict):
    response = await client.post(url, json=payload)
    response.raise_for_status()
    return response.json()


async def put_json(client: httpx.AsyncClient, url: str, payload: dict):
    response = await client.put(url, json=payload)
    response.raise_for_status()
    return response.json()


def get_current_user(request: Request) -> dict | None:
    raw_cookie = request.cookies.get(AUTH_COOKIE)
    if not raw_cookie:
        return None
    try:
        payload = json.loads(raw_cookie)
    except json.JSONDecodeError:
        return None
    try:
        return {
            "id": int(payload["id"]),
            "name": str(payload["name"]),
            "email": str(payload["email"]),
        }
    except (KeyError, TypeError, ValueError):
        return None


def get_cart_cookie_name(user_id: int) -> str:
    return f"nm_cart_{user_id}"


def get_cart(request: Request) -> list[dict]:
    current_user = get_current_user(request)
    if not current_user:
        return []
    raw_cookie = request.cookies.get(get_cart_cookie_name(current_user["id"]))
    if not raw_cookie:
        return []
    try:
        items = json.loads(raw_cookie)
    except json.JSONDecodeError:
        return []

    sanitized: list[dict] = []
    for item in items:
        try:
            product_id = int(item["product_id"])
            quantity = max(1, int(item["quantity"]))
        except (KeyError, TypeError, ValueError):
            continue
        sanitized.append({"product_id": product_id, "quantity": quantity})
    return sanitized


def set_auth_cookie(response: RedirectResponse, user: dict | None) -> None:
    if user is None:
        response.delete_cookie(AUTH_COOKIE)
        return
    response.set_cookie(
        AUTH_COOKIE,
        json.dumps({"id": user["id"], "name": user["name"], "email": user["email"]}),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24,
    )


def set_cart_cookie(response: RedirectResponse, user_id: int, cart: list[dict]) -> None:
    response.set_cookie(
        get_cart_cookie_name(user_id),
        json.dumps(cart),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )


def redirect_to(path: str, message: str = "", kind: str = "success") -> RedirectResponse:
    target = path if not message else f"{path}{'&' if '?' in path else '?'}{urlencode({'message': message, 'kind': kind})}"
    return RedirectResponse(url=target, status_code=303)


async def build_store_data(request: Request) -> dict:
    current_user = get_current_user(request)
    cart = get_cart(request)
    async with httpx.AsyncClient(timeout=5.0) as client:
        products = await fetch_json(client, "http://127.0.0.1:8001/products") or []
        inventory_map: dict[int, int] = {}
        for product in products:
            inventory = await fetch_json(client, f"http://127.0.0.1:8004/inventory/{product['id']}")
            inventory_map[product["id"]] = int((inventory or {}).get("quantity", 0))

    enriched_products = []
    for index, product in enumerate(products):
        palette = ["sunrise", "ocean", "forest", "rose"]
        enriched_products.append(
            {
                **product,
                "inventory": inventory_map.get(product["id"], 0),
                "accent": palette[index % len(palette)],
            }
        )

    cart_count = sum(item["quantity"] for item in cart)
    cart_lookup = {item["product_id"]: item["quantity"] for item in cart}
    categories = sorted({product["category"] for product in products})
    featured_products = enriched_products[:8]
    return {
        "products": featured_products,
        "all_products": enriched_products,
        "categories": categories,
        "cart_count": cart_count,
        "cart_lookup": cart_lookup,
        "current_user": current_user,
        "is_authenticated": current_user is not None,
    }


async def build_cart_context(request: Request) -> dict:
    store_data = await build_store_data(request)
    products_by_id = {product["id"]: product for product in store_data["all_products"]}
    items = []
    total = 0.0
    for item in get_cart(request):
        product = products_by_id.get(item["product_id"])
        if not product:
            continue
        subtotal = round(product["price"] * item["quantity"], 2)
        total += subtotal
        items.append(
            {
                "product": product,
                "quantity": item["quantity"],
                "subtotal": subtotal,
            }
        )

    store_data.update(
        {
            "cart_items": items,
            "cart_total": round(total, 2),
            "cart_empty": not items,
        }
    )
    return store_data


def require_auth(request: Request) -> dict | None:
    return get_current_user(request)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if getattr(app.state, "autostart_services", DEFAULT_AUTOSTART):
        start_all_services()
    yield
    stop_all_services()


app = FastAPI(title="NovaMercato Store", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(FRONTEND_DIR / "templates"))


def render(template_name: str, request: Request, context: dict):
    base_context = {
        "request": request,
        "message": request.query_params.get("message", ""),
        "kind": request.query_params.get("kind", "success"),
        "current_user": context.get("current_user"),
        "is_authenticated": context.get("is_authenticated", False),
    }
    base_context.update(context)
    return templates.TemplateResponse(template_name, base_context)


@app.get("/")
async def storefront(request: Request):
    context = await build_store_data(request)
    context["hero_products"] = context["products"][:4]
    return render("home.html", request, context)


@app.get("/admin/products")
async def admin_products(request: Request):
    context = await build_store_data(request)
    return render("admin_products.html", request, context)


@app.get("/account")
async def account_page(request: Request):
    context = await build_store_data(request)
    return render("account.html", request, context)


@app.post("/account/register")
async def register_account(
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
):
    async with httpx.AsyncClient(timeout=8.0) as client:
        try:
            user = await post_json(
                client,
                "http://127.0.0.1:8002/users",
                {"name": name, "email": email, "password": password},
            )
        except httpx.HTTPError as exc:
            return redirect_to("/account", f"Falha ao criar conta: {exc}", "error")
    response = redirect_to("/", "Conta criada e login realizado com sucesso.")
    set_auth_cookie(response, user)
    set_cart_cookie(response, user["id"], [])
    return response


@app.post("/account/login")
async def login_account(email: str = Form(...), password: str = Form(...)):
    async with httpx.AsyncClient(timeout=8.0) as client:
        try:
            user = await post_json(
                client,
                "http://127.0.0.1:8002/auth/login",
                {"email": email, "password": password},
            )
        except httpx.HTTPStatusError:
            return redirect_to("/account", "Email ou senha invalidos.", "error")
        except httpx.HTTPError as exc:
            return redirect_to("/account", f"Falha no login: {exc}", "error")
    response = redirect_to("/", "Login realizado com sucesso.")
    set_auth_cookie(response, user)
    return response


@app.post("/account/logout")
async def logout_account(request: Request):
    current_user = get_current_user(request)
    response = redirect_to("/", "Sessao encerrada.", "warning")
    set_auth_cookie(response, None)
    if current_user:
        response.delete_cookie(get_cart_cookie_name(current_user["id"]))
    return response


@app.post("/admin/products")
async def create_product(
    name: str = Form(...),
    description: str = Form(...),
    price: float = Form(...),
    category: str = Form(...),
    quantity: int = Form(...),
):
    async with httpx.AsyncClient(timeout=8.0) as client:
        try:
            product = await post_json(
                client,
                "http://127.0.0.1:8001/products",
                {
                    "name": name,
                    "description": description,
                    "price": price,
                    "category": category,
                },
            )
            await put_json(
                client,
                f"http://127.0.0.1:8004/inventory/{product['id']}",
                {"quantity": quantity},
            )
        except httpx.HTTPError as exc:
            return redirect_to("/admin/products", f"Falha ao cadastrar produto: {exc}", "error")
    return redirect_to("/admin/products", "Produto cadastrado e estoque configurado com sucesso.")


@app.post("/admin/products/stock")
async def update_product_stock(
    product_id: int = Form(...),
    quantity: int = Form(...),
):
    async with httpx.AsyncClient(timeout=8.0) as client:
        try:
            await put_json(
                client,
                f"http://127.0.0.1:8004/inventory/{product_id}",
                {"quantity": quantity},
            )
        except httpx.HTTPError as exc:
            return redirect_to("/admin/products", f"Falha ao atualizar estoque: {exc}", "error")
    return redirect_to("/admin/products", "Estoque atualizado com sucesso.")


@app.post("/cart/add")
async def add_to_cart(request: Request, product_id: int = Form(...), quantity: int = Form(default=1)):
    current_user = require_auth(request)
    if not current_user:
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    cart = get_cart(request)
    updated = False
    for item in cart:
        if item["product_id"] == product_id:
            item["quantity"] += max(1, quantity)
            updated = True
            break
    if not updated:
        cart.append({"product_id": product_id, "quantity": max(1, quantity)})

    response = redirect_to("/cart", "Produto adicionado ao carrinho.")
    set_cart_cookie(response, current_user["id"], cart)
    return response


@app.get("/cart")
async def cart_page(request: Request):
    if not require_auth(request):
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    context = await build_cart_context(request)
    return render("cart.html", request, context)


@app.post("/cart/update")
async def update_cart(request: Request, product_id: int = Form(...), quantity: int = Form(...)):
    current_user = require_auth(request)
    if not current_user:
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    cart = [item for item in get_cart(request) if item["product_id"] != product_id]
    if quantity > 0:
        cart.append({"product_id": product_id, "quantity": quantity})
    response = redirect_to("/cart", "Carrinho atualizado.")
    set_cart_cookie(response, current_user["id"], cart)
    return response


@app.post("/cart/remove")
async def remove_from_cart(request: Request, product_id: int = Form(...)):
    current_user = require_auth(request)
    if not current_user:
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    cart = [item for item in get_cart(request) if item["product_id"] != product_id]
    response = redirect_to("/cart", "Item removido do carrinho.", "warning")
    set_cart_cookie(response, current_user["id"], cart)
    return response


@app.get("/checkout")
async def checkout_page(request: Request):
    if not require_auth(request):
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    context = await build_cart_context(request)
    if context["cart_empty"]:
        return redirect_to("/", "Seu carrinho esta vazio.", "warning")
    return render("checkout.html", request, context)


@app.post("/checkout")
async def submit_checkout(
    request: Request,
    card_holder: str = Form(...),
    card_number: str = Form(...),
    expiry_month: int = Form(...),
    expiry_year: int = Form(...),
    cvv: str = Form(...),
):
    current_user = require_auth(request)
    if not current_user:
        return redirect_to("/account", LOGIN_REQUIRED_MESSAGE, "warning")
    context = await build_cart_context(request)
    if context["cart_empty"]:
        return redirect_to("/", "Seu carrinho esta vazio.", "warning")

    order_items = [
        {"product_id": item["product"]["id"], "quantity": item["quantity"]}
        for item in context["cart_items"]
    ]

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            order = await post_json(
                client,
                "http://127.0.0.1:8003/orders",
                {
                    "user_id": current_user["id"],
                    "items": order_items,
                    "payment": {
                        "card_holder": card_holder,
                        "card_number": card_number,
                        "expiry_month": expiry_month,
                        "expiry_year": expiry_year,
                        "cvv": cvv,
                    },
                },
            )
        except httpx.HTTPStatusError as exc:
            detail = exc.response.json().get("detail", exc.response.text)
            if isinstance(detail, dict):
                detail_message = detail.get("message", "Pagamento recusado")
                order_id = detail.get("order", {}).get("id")
                if order_id:
                    return redirect_to(
                        f"/pedido/{order_id}",
                        detail_message,
                        "error",
                    )
            return redirect_to("/checkout", f"Checkout falhou: {detail}", "error")
        except httpx.HTTPError as exc:
            return redirect_to("/checkout", f"Checkout falhou: {exc}", "error")

    response = redirect_to(f"/pedido/{order['id']}", "Pedido criado com sucesso.")
    set_cart_cookie(response, current_user["id"], [])
    return response


@app.get("/pedido/{order_id}")
async def order_confirmation(request: Request, order_id: int):
    context = await build_store_data(request)
    async with httpx.AsyncClient(timeout=5.0) as client:
        order = await fetch_json(client, f"http://127.0.0.1:8003/orders/{order_id}")
    context["order"] = order
    context["order_missing"] = order is None
    return render("order_confirmation.html", request, context)


@app.get("/health")
def healthcheck():
    return {"status": "ok", "service": "frontend"}


if __name__ == "__main__":
    import uvicorn

    parser = ArgumentParser(description="Storefront do e-commerce")
    parser.add_argument(
        "--frontend-only",
        action="store_true",
        help="Inicia apenas o frontend, sem subir automaticamente os microsservicos.",
    )
    args = parser.parse_args()
    app.state.autostart_services = DEFAULT_AUTOSTART and not args.frontend_only
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("FRONTEND_PORT", "8010")), reload=False)
