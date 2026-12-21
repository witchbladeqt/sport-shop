from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import errors as pg_errors

from app.db import pool, seed_accounts, wait_for_db
from app.errors import ApiError, MESSAGES, error_response
from app.security import hash_password, verify_password
from app.validation import (
    detail,
    fail,
    money,
    normalize_email,
    parse_int,
    parse_path_int,
    parse_query_int,
    parse_uuid,
    reject_empty_patch,
    require_object,
    validate_bool,
    validate_description,
    validate_full_name,
    validate_name,
    validate_password,
    validate_phone,
    validate_price,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    wait_for_db()
    seed_accounts()
    yield
    pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(ApiError)
async def api_error_handler(_request: Request, exc: ApiError):
    return error_response(exc.status, exc.code, exc.message, exc.details)


def ok(data, status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status, content={"data": data})


def raise_error(status: int, code: str) -> None:
    raise ApiError(status, code, MESSAGES[code])


async def read_json(request: Request) -> dict:
    content_type = request.headers.get("content-type", "")
    media = content_type.split(";")[0].strip().lower()
    if media != "application/json":
        raise_error(415, "UNSUPPORTED_MEDIA_TYPE")
    try:
        payload = await request.json()
    except Exception:
        fail([detail("body", "Тело запроса должно быть корректным JSON")])
    return require_object(payload)


def header_user_id(request: Request) -> str | None:
    raw = request.headers.get("x-user-id")
    if raw is None:
        return None
    return parse_uuid(raw, "X-User-Id")


def fetch_account(account_id: str):
    with pool.connection() as conn:
        return conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()


def fetch_account_by_email(email: str):
    with pool.connection() as conn:
        return conn.execute("SELECT * FROM accounts WHERE email = %s", (email,)).fetchone()


def require_guest(request: Request) -> None:
    account_id = header_user_id(request)
    if account_id is None:
        return
    account = fetch_account(account_id)
    if account is None or not account["is_logged_in"]:
        raise_error(401, "UNAUTHORIZED")
    raise_error(403, "ALREADY_AUTHENTICATED")


def require_roles(request: Request, roles: set[str] | None):
    account_id = header_user_id(request)
    if roles is None:
        if account_id is None:
            return None
    elif account_id is None:
        raise_error(401, "UNAUTHORIZED")

    account = fetch_account(account_id)
    if account is None:
        raise_error(401, "UNAUTHORIZED")
    if account["is_blocked"]:
        raise_error(403, "ACCOUNT_BLOCKED")
    if not account["is_logged_in"]:
        raise_error(401, "UNAUTHORIZED")
    if roles is not None and account["role"] not in roles:
        raise_error(403, "FORBIDDEN")
    return account


def public_account(row) -> dict:
    return {
        "id": str(row["id"]),
        "email": row["email"],
        "fullName": row["full_name"],
        "role": row["role"],
    }


def user_row(row) -> dict:
    data = public_account(row)
    data["phone"] = row["phone"]
    return data


def operator_row(row) -> dict:
    data = public_account(row)
    data["emailConfirmed"] = row["email_confirmed"]
    data["isLoggedIn"] = row["is_logged_in"]
    data["isBlocked"] = row["is_blocked"]
    return data


def category_row(row) -> dict:
    return {"id": row["id"], "name": row["name"], "description": row["description"]}


def product_public(row) -> dict:
    return {
        "id": row["id"],
        "categoryId": row["category_id"],
        "name": row["name"],
        "description": row["description"],
        "price": money(row["price"]),
        "inStock": row["stock_quantity"] > 0,
    }


def product_staff(row) -> dict:
    data = product_public(row)
    data["stockQuantity"] = row["stock_quantity"]
    data["minStock"] = row["min_stock"]
    data["createdAt"] = row["created_at"].isoformat()
    return data


def known_fields(payload: dict, allowed: set[str]) -> None:
    unknown = sorted(set(payload) - allowed)
    if unknown:
        fail([detail(field, "Поле не входит в контракт операции") for field in unknown])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/auth/login")
async def login(request: Request):
    require_guest(request)
    payload = await read_json(request)
    known_fields(payload, {"email", "password"})
    if "email" not in payload or "password" not in payload:
        fail([detail(field, "Поле обязательно") for field in ("email", "password") if field not in payload])
    email = normalize_email(payload["email"])
    password = validate_password(payload["password"])
    account = fetch_account_by_email(email)
    if account is None or not verify_password(password, account["password_hash"]):
        raise_error(401, "INVALID_CREDENTIALS")
    if account["is_blocked"]:
        raise_error(403, "ACCOUNT_BLOCKED")
    if not account["email_confirmed"]:
        raise_error(403, "EMAIL_NOT_CONFIRMED")
    with pool.connection() as conn:
        changed = conn.execute(
            """
            UPDATE accounts SET is_logged_in = true
            WHERE id = %s AND NOT is_logged_in AND email_confirmed AND NOT is_blocked
            RETURNING id
            """,
            (account["id"],),
        ).fetchone()
        conn.commit()
    if changed is None:
        raise_error(403, "ALREADY_AUTHENTICATED")
    return ok(public_account(account))


@app.post("/api/v1/auth/end-session")
async def end_session(request: Request):
    """Не из ТЗ: завершает активный вход по email и паролю.

    Нужен веб-интерфейсу: флаг входа общий для всех устройств, и без этого
    вход с нового устройства упирается в ALREADY_AUTHENTICATED.
    """
    require_guest(request)
    payload = await read_json(request)
    known_fields(payload, {"email", "password"})
    if "email" not in payload or "password" not in payload:
        fail([detail(field, "Поле обязательно") for field in ("email", "password") if field not in payload])
    email = normalize_email(payload["email"])
    password = validate_password(payload["password"])
    account = fetch_account_by_email(email)
    if account is None or not verify_password(password, account["password_hash"]):
        raise_error(401, "INVALID_CREDENTIALS")
    with pool.connection() as conn:
        conn.execute("UPDATE accounts SET is_logged_in = false WHERE id = %s", (account["id"],))
        conn.commit()
    return ok({"loggedOut": True})


@app.post("/api/v1/auth/register")
async def register(request: Request):
    require_guest(request)
    payload = await read_json(request)
    known_fields(payload, {"email", "password", "fullName"})
    missing = [field for field in ("email", "password", "fullName") if field not in payload]
    if missing:
        fail([detail(field, "Поле обязательно") for field in missing])
    email = normalize_email(payload["email"])
    password = validate_password(payload["password"])
    full_name = validate_full_name(payload["fullName"])
    if fetch_account_by_email(email) is not None:
        raise_error(409, "EMAIL_ALREADY_EXISTS")
    try:
        with pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO accounts (email, password_hash, full_name, role)
                VALUES (%s, %s, %s, 'USER')
                RETURNING id, email
                """,
                (email, hash_password(password), full_name),
            ).fetchone()
            conn.commit()
    except pg_errors.UniqueViolation:
        raise_error(409, "EMAIL_ALREADY_EXISTS")
    return ok({"accountId": str(row["id"]), "email": row["email"], "emailConfirmed": False}, 201)


@app.post("/api/v1/auth/confirm-email")
async def confirm_email(request: Request):
    require_guest(request)
    payload = await read_json(request)
    known_fields(payload, {"email"})
    if "email" not in payload:
        fail([detail("email", "Поле обязательно")])
    email = normalize_email(payload["email"])
    account = fetch_account_by_email(email)
    if account is None:
        raise_error(404, "ACCOUNT_NOT_FOUND")
    if account["email_confirmed"]:
        raise_error(409, "EMAIL_ALREADY_CONFIRMED")
    with pool.connection() as conn:
        conn.execute("UPDATE accounts SET email_confirmed = true WHERE id = %s", (account["id"],))
        conn.commit()
    return ok({"emailConfirmed": True})


@app.post("/api/v1/auth/password-reset")
async def password_reset(request: Request):
    require_guest(request)
    payload = await read_json(request)
    known_fields(payload, {"email", "newPassword"})
    missing = [field for field in ("email", "newPassword") if field not in payload]
    if missing:
        fail([detail(field, "Поле обязательно") for field in missing])
    email = normalize_email(payload["email"])
    new_password = validate_password(payload["newPassword"], "newPassword")
    account = fetch_account_by_email(email)
    if account is None:
        raise_error(404, "ACCOUNT_NOT_FOUND")
    if not account["email_confirmed"]:
        raise_error(403, "EMAIL_NOT_CONFIRMED")
    with pool.connection() as conn:
        conn.execute(
            "UPDATE accounts SET password_hash = %s, is_logged_in = false WHERE id = %s",
            (hash_password(new_password), account["id"]),
        )
        conn.commit()
    return ok({"passwordChanged": True})


@app.get("/api/v1/account")
def account_info(request: Request):
    account = require_roles(request, {"USER", "OPERATOR", "ADMIN"})
    data = public_account(account)
    data["emailConfirmed"] = account["email_confirmed"]
    data["phone"] = account["phone"]
    return ok(data)


@app.post("/api/v1/auth/logout")
def logout(request: Request):
    account = require_roles(request, {"USER", "OPERATOR", "ADMIN"})
    with pool.connection() as conn:
        changed = conn.execute(
            "UPDATE accounts SET is_logged_in = false WHERE id = %s AND is_logged_in RETURNING id",
            (account["id"],),
        ).fetchone()
        conn.commit()
    if changed is None:
        raise_error(401, "UNAUTHORIZED")
    return ok({"loggedOut": True})


@app.get("/api/v1/categories")
def list_categories(request: Request):
    require_roles(request, None)
    with pool.connection() as conn:
        rows = conn.execute("SELECT id, name, description FROM categories ORDER BY id").fetchall()
    return ok([category_row(row) for row in rows])


@app.get("/api/v1/categories/{category_id}")
def get_category(category_id: str, request: Request):
    require_roles(request, None)
    parsed = parse_path_int(category_id)
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT id, name, description FROM categories WHERE id = %s",
            (parsed,),
        ).fetchone()
    if row is None:
        raise_error(404, "CATEGORY_NOT_FOUND")
    return ok(category_row(row))


@app.get("/api/v1/products")
def list_products(request: Request):
    require_roles(request, None)
    category_id = parse_query_int(request.query_params.get("categoryId"), "categoryId")
    with pool.connection() as conn:
        if category_id is None:
            rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM products WHERE category_id = %s ORDER BY id",
                (category_id,),
            ).fetchall()
    return ok([product_public(row) for row in rows])


@app.get("/api/v1/products/{product_id}")
def get_product(product_id: str, request: Request):
    require_roles(request, None)
    parsed = parse_path_int(product_id)
    with pool.connection() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = %s", (parsed,)).fetchone()
    if row is None:
        raise_error(404, "PRODUCT_NOT_FOUND")
    return ok(product_public(row))


@app.post("/api/v1/products/set-cost")
async def set_cost(request: Request):
    require_roles(request, {"USER", "OPERATOR", "ADMIN"})
    payload = await read_json(request)
    known_fields(payload, {"items"})
    if "items" not in payload or not isinstance(payload["items"], list) or not payload["items"]:
        fail([detail("items", "Нужен непустой список позиций")])
    quantities: dict[int, int] = {}
    for index, item in enumerate(payload["items"]):
        if not isinstance(item, dict):
            fail([detail(f"items[{index}]", "Позиция должна быть объектом")])
        known_fields(item, {"productId", "quantity"})
        if "productId" not in item or "quantity" not in item:
            fail([detail(f"items[{index}]", "Нужны productId и quantity")])
        product_id = parse_int(item["productId"], f"items[{index}].productId", 1)
        quantity = parse_int(item["quantity"], f"items[{index}].quantity", 1)
        quantities[product_id] = quantities.get(product_id, 0) + quantity

    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, price, stock_quantity FROM products WHERE id = ANY(%s)",
            (list(quantities),),
        ).fetchall()
    found = {row["id"]: row for row in rows}
    for product_id in quantities:
        if product_id not in found:
            raise_error(404, "PRODUCT_NOT_FOUND")
    for product_id, quantity in quantities.items():
        if quantity > found[product_id]["stock_quantity"]:
            raise_error(409, "INSUFFICIENT_STOCK")
    total = sum((found[pid]["price"] * qty for pid, qty in quantities.items()), Decimal("0"))
    return ok({"total": money(total)})


@app.get("/api/v1/inventory/summary")
def inventory_summary(request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS position_count,
                   COALESCE(SUM(price * stock_quantity), 0) AS total_stock_value
            FROM products
            """
        ).fetchone()
    return ok({
        "positionCount": row["position_count"],
        "totalStockValue": money(row["total_stock_value"]),
    })


@app.get("/api/v1/inventory/products")
def inventory_products(request: Request):
    """Служебный маршрут интерфейса: товары с остатками для оператора и администратора."""
    require_roles(request, {"OPERATOR", "ADMIN"})
    with pool.connection() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
    return ok([product_staff(row) for row in rows])


@app.get("/api/v1/inventory/low-stock")
def low_stock(request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT id, category_id, name, stock_quantity, min_stock
            FROM products
            WHERE stock_quantity < min_stock
            ORDER BY id
            """
        ).fetchall()
    return ok([
        {
            "id": row["id"],
            "categoryId": row["category_id"],
            "name": row["name"],
            "stockQuantity": row["stock_quantity"],
            "minStock": row["min_stock"],
        }
        for row in rows
    ])


@app.post("/api/v1/categories")
async def create_category(request: Request):
    require_roles(request, {"ADMIN"})
    payload = await read_json(request)
    known_fields(payload, {"name", "description"})
    missing = [field for field in ("name", "description") if field not in payload]
    if missing:
        fail([detail(field, "Поле обязательно") for field in missing])
    name = validate_name(payload["name"], "name", 120)
    description = validate_description(payload["description"])
    with pool.connection() as conn:
        taken = conn.execute("SELECT 1 FROM categories WHERE name = %s", (name,)).fetchone()
    if taken:
        raise_error(409, "CATEGORY_NAME_TAKEN")
    try:
        with pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO categories (name, description) VALUES (%s, %s) RETURNING id, name, description",
                (name, description),
            ).fetchone()
            conn.commit()
    except pg_errors.UniqueViolation:
        raise_error(409, "CATEGORY_NAME_TAKEN")
    return ok(category_row(row), 201)


@app.patch("/api/v1/categories/{category_id}")
async def update_category(category_id: str, request: Request):
    require_roles(request, {"ADMIN"})
    parsed = parse_path_int(category_id)
    payload = await read_json(request)
    reject_empty_patch(payload)
    known_fields(payload, {"name", "description"})
    updates = {}
    if "name" in payload:
        updates["name"] = validate_name(payload["name"], "name", 120)
    if "description" in payload:
        updates["description"] = validate_description(payload["description"])
    with pool.connection() as conn:
        current = conn.execute("SELECT id FROM categories WHERE id = %s", (parsed,)).fetchone()
        if current is None:
            raise_error(404, "CATEGORY_NOT_FOUND")
        if "name" in updates:
            taken = conn.execute(
                "SELECT id FROM categories WHERE name = %s AND id <> %s",
                (updates["name"], parsed),
            ).fetchone()
            if taken is not None:
                raise_error(409, "CATEGORY_NAME_TAKEN")
        assignments = ", ".join(f"{column} = %s" for column in updates)
        values = list(updates.values()) + [parsed]
        try:
            row = conn.execute(
                f"UPDATE categories SET {assignments} WHERE id = %s RETURNING id, name, description",
                values,
            ).fetchone()
            conn.commit()
        except pg_errors.UniqueViolation:
            raise_error(409, "CATEGORY_NAME_TAKEN")
    return ok(category_row(row))


@app.delete("/api/v1/categories/{category_id}")
def delete_category(category_id: str, request: Request):
    require_roles(request, {"ADMIN"})
    parsed = parse_path_int(category_id)
    with pool.connection() as conn:
        current = conn.execute("SELECT id FROM categories WHERE id = %s", (parsed,)).fetchone()
        if current is None:
            raise_error(404, "CATEGORY_NOT_FOUND")
        linked = conn.execute(
            "SELECT id FROM products WHERE category_id = %s LIMIT 1",
            (parsed,),
        ).fetchone()
        if linked is not None:
            raise_error(409, "CATEGORY_NOT_EMPTY")
        try:
            conn.execute("DELETE FROM categories WHERE id = %s", (parsed,))
            conn.commit()
        except pg_errors.ForeignKeyViolation:
            raise_error(409, "CATEGORY_NOT_EMPTY")
    return ok({"deleted": True})


def load_product(product_id: int):
    with pool.connection() as conn:
        return conn.execute("SELECT * FROM products WHERE id = %s", (product_id,)).fetchone()


def category_exists(category_id: int) -> bool:
    with pool.connection() as conn:
        return conn.execute("SELECT id FROM categories WHERE id = %s", (category_id,)).fetchone() is not None


@app.post("/api/v1/products")
async def create_product(request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    payload = await read_json(request)
    known_fields(payload, {"name", "categoryId", "description", "price", "stockQuantity", "minStock"})
    missing = [field for field in ("name", "categoryId", "description", "price", "stockQuantity") if field not in payload]
    if missing:
        fail([detail(field, "Поле обязательно") for field in missing])
    name = validate_name(payload["name"], "name", 160)
    category_id = parse_int(payload["categoryId"], "categoryId", 1)
    description = validate_description(payload["description"])
    price = validate_price(payload["price"])
    stock = parse_int(payload["stockQuantity"], "stockQuantity", 0)
    min_stock = parse_int(payload["minStock"], "minStock", 0) if "minStock" in payload else 0
    if not category_exists(category_id):
        raise_error(404, "CATEGORY_NOT_FOUND")
    try:
        with pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO products (category_id, name, description, price, stock_quantity, min_stock)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (category_id, name, description, price, stock, min_stock),
            ).fetchone()
            conn.commit()
    except pg_errors.ForeignKeyViolation:
        raise_error(404, "CATEGORY_NOT_FOUND")
    return ok(product_staff(row), 201)


@app.patch("/api/v1/products/{product_id}")
async def update_product(product_id: str, request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    parsed = parse_path_int(product_id)
    payload = await read_json(request)
    reject_empty_patch(payload)
    known_fields(payload, {"name", "categoryId", "description", "price", "minStock"})
    if load_product(parsed) is None:
        raise_error(404, "PRODUCT_NOT_FOUND")
    updates = {}
    if "name" in payload:
        updates["name"] = validate_name(payload["name"], "name", 160)
    if "categoryId" in payload:
        category_id = parse_int(payload["categoryId"], "categoryId", 1)
        if not category_exists(category_id):
            raise_error(404, "CATEGORY_NOT_FOUND")
        updates["category_id"] = category_id
    if "description" in payload:
        updates["description"] = validate_description(payload["description"])
    if "price" in payload:
        updates["price"] = validate_price(payload["price"])
    if "minStock" in payload:
        updates["min_stock"] = parse_int(payload["minStock"], "minStock", 0)
    assignments = ", ".join(f"{column} = %s" for column in updates)
    values = list(updates.values()) + [parsed]
    try:
        with pool.connection() as conn:
            row = conn.execute(
                f"UPDATE products SET {assignments} WHERE id = %s RETURNING *",
                values,
            ).fetchone()
            conn.commit()
    except pg_errors.ForeignKeyViolation:
        raise_error(404, "CATEGORY_NOT_FOUND")
    if row is None:
        raise_error(404, "PRODUCT_NOT_FOUND")
    return ok(product_staff(row))


@app.delete("/api/v1/products/{product_id}")
def delete_product(product_id: str, request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    parsed = parse_path_int(product_id)
    if load_product(parsed) is None:
        raise_error(404, "PRODUCT_NOT_FOUND")
    with pool.connection() as conn:
        conn.execute("DELETE FROM products WHERE id = %s", (parsed,))
        conn.commit()
    return ok({"deleted": True})


@app.patch("/api/v1/products/{product_id}/stock")
async def update_stock(product_id: str, request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    parsed = parse_path_int(product_id)
    payload = await read_json(request)
    known_fields(payload, {"stockQuantity"})
    if "stockQuantity" not in payload:
        fail([detail("stockQuantity", "Поле обязательно")])
    stock = parse_int(payload["stockQuantity"], "stockQuantity", 0)
    if load_product(parsed) is None:
        raise_error(404, "PRODUCT_NOT_FOUND")
    with pool.connection() as conn:
        row = conn.execute(
            "UPDATE products SET stock_quantity = %s WHERE id = %s RETURNING *",
            (stock, parsed),
        ).fetchone()
        conn.commit()
    return ok(product_staff(row))


@app.get("/api/v1/users")
def list_users(request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM accounts WHERE role = 'USER' ORDER BY id"
        ).fetchall()
    return ok([user_row(row) for row in rows])


@app.patch("/api/v1/users/{user_id}/phone")
async def update_phone(user_id: str, request: Request):
    require_roles(request, {"OPERATOR", "ADMIN"})
    parsed = parse_uuid(user_id, "id")
    payload = await read_json(request)
    known_fields(payload, {"phone"})
    if "phone" not in payload:
        fail([detail("phone", "Поле обязательно")])
    phone = validate_phone(payload["phone"])
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM accounts WHERE id = %s AND role = 'USER'",
            (parsed,),
        ).fetchone()
        if row is None:
            raise_error(404, "ACCOUNT_NOT_FOUND")
        row = conn.execute(
            "UPDATE accounts SET phone = %s WHERE id = %s RETURNING *",
            (phone, parsed),
        ).fetchone()
        conn.commit()
    return ok(user_row(row))


@app.get("/api/v1/operators")
def list_operators(request: Request):
    require_roles(request, {"ADMIN"})
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM accounts WHERE role = 'OPERATOR' ORDER BY id"
        ).fetchall()
    return ok([operator_row(row) for row in rows])


@app.get("/api/v1/operators/{operator_id}")
def get_operator(operator_id: str, request: Request):
    require_roles(request, {"ADMIN"})
    parsed = parse_uuid(operator_id, "id")
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM accounts WHERE id = %s AND role = 'OPERATOR'",
            (parsed,),
        ).fetchone()
    if row is None:
        raise_error(404, "ACCOUNT_NOT_FOUND")
    return ok(operator_row(row))


@app.post("/api/v1/operators")
async def create_operator(request: Request):
    require_roles(request, {"ADMIN"})
    payload = await read_json(request)
    known_fields(payload, {"fullName", "email", "password"})
    missing = [field for field in ("fullName", "email", "password") if field not in payload]
    if missing:
        fail([detail(field, "Поле обязательно") for field in missing])
    full_name = validate_full_name(payload["fullName"])
    email = normalize_email(payload["email"])
    password = validate_password(payload["password"])
    if fetch_account_by_email(email) is not None:
        raise_error(409, "EMAIL_ALREADY_EXISTS")
    try:
        with pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO accounts (email, password_hash, full_name, role)
                VALUES (%s, %s, %s, 'OPERATOR')
                RETURNING *
                """,
                (email, hash_password(password), full_name),
            ).fetchone()
            conn.commit()
    except pg_errors.UniqueViolation:
        raise_error(409, "EMAIL_ALREADY_EXISTS")
    return ok(operator_row(row), 201)


@app.patch("/api/v1/operators/{operator_id}")
async def update_operator(operator_id: str, request: Request):
    require_roles(request, {"ADMIN"})
    parsed = parse_uuid(operator_id, "id")
    payload = await read_json(request)
    reject_empty_patch(payload)
    known_fields(payload, {"fullName", "email"})
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM accounts WHERE id = %s AND role = 'OPERATOR'",
            (parsed,),
        ).fetchone()
        if row is None:
            raise_error(404, "ACCOUNT_NOT_FOUND")
        full_name = row["full_name"]
        email = row["email"]
        email_changed = False
        if "fullName" in payload:
            full_name = validate_full_name(payload["fullName"])
        if "email" in payload:
            email = normalize_email(payload["email"])
            email_changed = email != row["email"]
        if email_changed:
            taken = conn.execute(
                "SELECT id FROM accounts WHERE email = %s AND id <> %s",
                (email, parsed),
            ).fetchone()
            if taken is not None:
                raise_error(409, "EMAIL_ALREADY_EXISTS")
            try:
                row = conn.execute(
                    """
                    UPDATE accounts
                    SET full_name = %s, email = %s, email_confirmed = false, is_logged_in = false
                    WHERE id = %s
                    RETURNING *
                    """,
                    (full_name, email, parsed),
                ).fetchone()
            except pg_errors.UniqueViolation:
                raise_error(409, "EMAIL_ALREADY_EXISTS")
        else:
            row = conn.execute(
                "UPDATE accounts SET full_name = %s WHERE id = %s RETURNING *",
                (full_name, parsed),
            ).fetchone()
        conn.commit()
    return ok(operator_row(row))


@app.patch("/api/v1/operators/{operator_id}/block")
async def block_operator(operator_id: str, request: Request):
    require_roles(request, {"ADMIN"})
    parsed = parse_uuid(operator_id, "id")
    payload = await read_json(request)
    known_fields(payload, {"isBlocked"})
    if "isBlocked" not in payload:
        fail([detail("isBlocked", "Поле обязательно")])
    blocked = validate_bool(payload["isBlocked"], "isBlocked")
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM accounts WHERE id = %s AND role = 'OPERATOR'",
            (parsed,),
        ).fetchone()
        if row is None:
            raise_error(404, "ACCOUNT_NOT_FOUND")
        if blocked:
            row = conn.execute(
                "UPDATE accounts SET is_blocked = true, is_logged_in = false WHERE id = %s RETURNING *",
                (parsed,),
            ).fetchone()
        else:
            row = conn.execute(
                "UPDATE accounts SET is_blocked = false WHERE id = %s RETURNING *",
                (parsed,),
            ).fetchone()
        conn.commit()
    return ok(operator_row(row))
