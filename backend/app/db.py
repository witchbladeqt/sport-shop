import os
import time

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.security import hash_password

DATABASE_URL = os.environ["DATABASE_URL"]

pool = ConnectionPool(
    conninfo=DATABASE_URL,
    min_size=1,
    max_size=8,
    kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},
    open=False,
)

USER_HASH = "$2y$10$q1z2UvhtBhLnZ21lU/z9I.rCRFNNaFCq0aghSCwAjCUjR/8V5om5S"

# Данные из раздела 8 ТЗ: у покупателя, оператора и администратора вход активен,
# заблокированный оператор не вошёл. Хэш покупателя взят из ТЗ (пароль DemoUser2026!),
# для остальных пароли придуманы.
DEMO_ACCOUNTS = (
    {
        "id": "77000000-0000-4000-8000-000000000101",
        "email": "user@sport.example",
        "password": "DemoUser2026!",
        "hash": USER_HASH,
        "full_name": "Иванов Иван Иванович",
        "role": "USER",
        "phone": "+375291001001",
        "is_logged_in": True,
        "is_blocked": False,
        "created_at": "2026-12-10T09:00:00Z",
        "updated_at": "2026-12-12T10:00:00Z",
    },
    {
        "id": "77000000-0000-4000-8000-000000000201",
        "email": "operator@sport.example",
        "password": "DemoOperator2026!",
        "full_name": "Петров Пётр Петрович",
        "role": "OPERATOR",
        "phone": None,
        "is_logged_in": True,
        "is_blocked": False,
        "created_at": "2026-12-10T09:10:00Z",
        "updated_at": "2026-12-12T10:10:00Z",
    },
    {
        "id": "77000000-0000-4000-8000-000000000202",
        "email": "blocked@sport.example",
        "password": "DemoBlocked2026!",
        "full_name": "Орлова Ольга Олеговна",
        "role": "OPERATOR",
        "phone": None,
        "is_logged_in": False,
        "is_blocked": True,
        "created_at": "2026-12-10T09:20:00Z",
        "updated_at": "2026-12-12T10:20:00Z",
    },
    {
        "id": "77000000-0000-4000-8000-000000000301",
        "email": "admin@sport.example",
        "password": "DemoAdmin2026!",
        "full_name": "Сидоров Сергей Сергеевич",
        "role": "ADMIN",
        "phone": None,
        "is_logged_in": True,
        "is_blocked": False,
        "created_at": "2026-12-10T09:30:00Z",
        "updated_at": "2026-12-12T10:30:00Z",
    },
)


def wait_for_db() -> None:
    last_error = None
    pool.open()
    for _ in range(30):
        try:
            with pool.connection() as conn:
                conn.execute("SELECT 1")
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"PostgreSQL is unavailable: {last_error}")


def seed_accounts() -> None:
    with pool.connection() as conn:
        existing = conn.execute("SELECT COUNT(*) AS n FROM accounts").fetchone()["n"]
        if existing:
            return
        for account in DEMO_ACCOUNTS:
            conn.execute(
                """
                INSERT INTO accounts (
                    id, email, password_hash, full_name, role,
                    email_confirmed, is_logged_in, is_blocked, phone,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, true, %s, %s, %s, %s, %s)
                """,
                (
                    account["id"],
                    account["email"],
                    account.get("hash") or hash_password(account["password"]),
                    account["full_name"],
                    account["role"],
                    account["is_logged_in"],
                    account["is_blocked"],
                    account["phone"],
                    account["created_at"],
                    account["updated_at"],
                ),
            )
        conn.commit()
