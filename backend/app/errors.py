from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []


def error_response(status: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details or []}},
    )


MESSAGES = {
    "VALIDATION_ERROR": "Переданные данные не прошли проверку",
    "UNAUTHORIZED": "Требуется действующий вход",
    "INVALID_CREDENTIALS": "Email или пароль неверны",
    "ALREADY_AUTHENTICATED": "Вход уже выполнен",
    "EMAIL_NOT_CONFIRMED": "Email не подтверждён",
    "ACCOUNT_BLOCKED": "Учётная запись заблокирована",
    "FORBIDDEN": "Недостаточно прав",
    "ACCOUNT_NOT_FOUND": "Учётная запись не найдена",
    "CATEGORY_NOT_FOUND": "Категория не найдена",
    "PRODUCT_NOT_FOUND": "Товар не найден",
    "EMAIL_ALREADY_EXISTS": "Email уже занят",
    "EMAIL_ALREADY_CONFIRMED": "Email уже подтверждён",
    "CATEGORY_NAME_TAKEN": "Название категории уже занято",
    "CATEGORY_NOT_EMPTY": "К категории привязаны товары",
    "INSUFFICIENT_STOCK": "Недостаточно товара на складе",
    "UNSUPPORTED_MEDIA_TYPE": "Ожидается Content-Type: application/json",
}
