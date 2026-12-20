import re
from decimal import Decimal, InvalidOperation

from app.errors import ApiError, MESSAGES

INT_MAX = 2_147_483_647
UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
PRICE_RE = re.compile(r"^(0|[1-9][0-9]*)\.[0-9]{2}$")


def fail(details: list[dict]) -> None:
    raise ApiError(400, "VALIDATION_ERROR", MESSAGES["VALIDATION_ERROR"], details)


def detail(field: str, message: str) -> dict:
    return {"field": field, "message": message}


def require_object(payload) -> dict:
    if not isinstance(payload, dict):
        fail([detail("body", "Ожидается JSON-объект")])
    return payload


def reject_empty_patch(payload: dict) -> None:
    if not payload:
        fail([detail("body", "Пустой объект PATCH не допускается")])


def parse_uuid(value, field: str) -> str:
    if not isinstance(value, str) or not UUID_RE.fullmatch(value):
        fail([detail(field, "Ожидается UUID")])
    return value.lower()


def parse_int(value, field: str, minimum: int, maximum: int = INT_MAX) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        fail([detail(field, "Ожидается целое число")])
    if value < minimum or value > maximum:
        fail([detail(field, f"Допустимый диапазон: {minimum}–{maximum}")])
    return value


def parse_path_int(raw: str, field: str = "id") -> int:
    if not re.fullmatch(r"[0-9]+", raw or ""):
        fail([detail(field, "Ожидается целое число")])
    return parse_int(int(raw), field, 1)


def parse_query_int(raw: str | None, field: str) -> int | None:
    if raw is None:
        return None
    if not re.fullmatch(r"[0-9]+", raw):
        fail([detail(field, "Ожидается целое число")])
    return parse_int(int(raw), field, 1)


def normalize_email(value) -> str:
    if not isinstance(value, str):
        fail([detail("email", "Ожидается строка")])
    email = value.strip().lower()
    if not email or len(email) > 320 or not EMAIL_RE.fullmatch(email):
        fail([detail("email", "Некорректный формат email")])
    return email


def validate_password(value, field: str = "password") -> str:
    if not isinstance(value, str):
        fail([detail(field, "Ожидается строка")])
    if not 8 <= len(value) <= 128:
        fail([detail(field, "Пароль должен содержать от 8 до 128 символов")])
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        fail([detail(field, "Пароль должен содержать букву и цифру")])
    return value


def validate_full_name(value) -> str:
    if not isinstance(value, str):
        fail([detail("fullName", "Ожидается строка")])
    name = value.strip()
    if not 1 <= len(name) <= 200:
        fail([detail("fullName", "ФИО должно содержать от 1 до 200 символов")])
    return name


def validate_name(value, field: str, maximum: int) -> str:
    if not isinstance(value, str):
        fail([detail(field, "Ожидается строка")])
    name = value.strip()
    if not 1 <= len(name) <= maximum:
        fail([detail(field, f"Название должно содержать от 1 до {maximum} символов")])
    return name


def validate_description(value) -> str:
    if not isinstance(value, str):
        fail([detail("description", "Ожидается строка")])
    if len(value) > 2000:
        fail([detail("description", "Описание не длиннее 2000 символов")])
    return value


def validate_price(value) -> Decimal:
    if not isinstance(value, str) or not PRICE_RE.fullmatch(value):
        fail([detail("price", "Цена должна быть строкой с двумя знаками после точки")])
    try:
        price = Decimal(value)
    except InvalidOperation:
        fail([detail("price", "Некорректная цена")])
    if price < Decimal("0.01") or price > Decimal("9999999999.99"):
        fail([detail("price", "Цена вне допустимого диапазона")])
    return price


def validate_phone(value) -> str:
    if not isinstance(value, str) or not PHONE_RE.fullmatch(value):
        fail([detail("phone", "Телефон: + и от 8 до 15 цифр, первая цифра от 1 до 9")])
    return value


def validate_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        fail([detail(field, "Ожидается логическое значение")])
    return value


def money(value) -> str:
    return f"{Decimal(value):.2f}"
