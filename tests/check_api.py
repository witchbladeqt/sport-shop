"""Проверка REST API на соответствие ТЗ (раздел 5 и 6).

Запускать на свежей базе (docker compose down -v && docker compose up --build -d):
    python3 tests/check_api.py [http://localhost:8080]
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"
API = BASE + "/api/v1"

U = "77000000-0000-4000-8000-000000000101"  # USER, вход активен
O = "77000000-0000-4000-8000-000000000201"  # OPERATOR, вход активен
B = "77000000-0000-4000-8000-000000000202"  # OPERATOR, заблокирован
A = "77000000-0000-4000-8000-000000000301"  # ADMIN, вход активен
NOBODY = "77000000-0000-4000-8000-0000000009ff"

passed = 0
failed = []


def call(method, path, body=None, uid=None, ctype="application/json", raw=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(API + path, data=data, method=method)
    if data is not None and ctype:
        req.add_header("Content-Type", ctype)
    if uid is not None:
        req.add_header("X-User-Id", uid)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode() or "null"), resp.headers
    except urllib.error.HTTPError as exc:
        text = exc.read().decode()
        try:
            return exc.code, json.loads(text), exc.headers
        except ValueError:
            return exc.code, {"raw": text}, exc.headers


def check(name, result, status, code=None, data=None, keys=None):
    """status/code/data(точное совпадение data)/keys(точный набор ключей объекта или элементов)."""
    global passed
    got_status, payload, headers = result
    problems = []
    if got_status != status:
        problems.append(f"HTTP {got_status}, ожидали {status}")
    if code is not None:
        err = payload.get("error", {}) if isinstance(payload, dict) else {}
        if err.get("code") != code:
            problems.append(f"код {err.get('code')}, ожидали {code}")
        if "details" not in err or not isinstance(err["details"], list):
            problems.append("в error нет массива details")
    if code is None and status < 400:
        if "data" not in payload:
            problems.append("нет поля data")
        if "application/json" not in (headers.get("Content-Type") or ""):
            problems.append("Content-Type ответа не application/json")
    if data is not None and payload.get("data") != data:
        problems.append(f"data={json.dumps(payload.get('data'), ensure_ascii=False)}, ожидали {json.dumps(data, ensure_ascii=False)}")
    if keys is not None:
        body = payload.get("data")
        items = body if isinstance(body, list) else [body]
        for item in items:
            if set(item) != set(keys):
                problems.append(f"поля {sorted(item)}, ожидали {sorted(keys)}")
                break
    if problems:
        failed.append((name, problems))
        print(f"FAIL  {name}: {'; '.join(problems)}")
    else:
        passed += 1
        print(f"ok    {name}")
    return payload.get("data") if isinstance(payload, dict) else None


ACCOUNT_KEYS = ["id", "email", "fullName", "role"]
OPERATOR_KEYS = ACCOUNT_KEYS + ["emailConfirmed", "isLoggedIn", "isBlocked"]
USER_KEYS = ACCOUNT_KEYS + ["phone"]
PRODUCT_PUBLIC = ["id", "categoryId", "name", "description", "price", "inStock"]
PRODUCT_STAFF = PRODUCT_PUBLIC + ["stockQuantity", "minStock", "createdAt"]
CATEGORY_KEYS = ["id", "name", "description"]

print("== 3.1 Идентификация ==")
check("X-User-Id неверного формата -> 400", call("GET", "/categories", uid="not-a-uuid"), 400, "VALIDATION_ERROR")
check("X-User-Id пустой -> 400", call("GET", "/categories", uid=""), 400, "VALIDATION_ERROR")
check("неизвестный UUID на публичном маршруте -> 401", call("GET", "/categories", uid=NOBODY), 401, "UNAUTHORIZED")
check("заблокированный UUID на публичном маршруте -> 403", call("GET", "/categories", uid=B), 403, "ACCOUNT_BLOCKED")
check("защищённый маршрут без заголовка -> 401", call("GET", "/account"), 401, "UNAUTHORIZED")
check("защищённый маршрут, заблокированный -> 403", call("GET", "/account", uid=B), 403, "ACCOUNT_BLOCKED")
check("гостевой маршрут, UUID без входа -> 401", call("POST", "/auth/login", {"email": "a@b.cc", "password": "Password1"}, uid=NOBODY), 401, "UNAUTHORIZED")
check("гостевой маршрут, действующий вход -> 403", call("POST", "/auth/register", {"email": "z@z.zz", "password": "Password1", "fullName": "Z"}, uid=U), 403, "ALREADY_AUTHENTICATED")

print("== 5.1 Авторизация (№1) ==")
good = {"email": "user@sport.example", "password": "DemoUser2026!"}
check("415 без Content-Type", call("POST", "/auth/login", raw=json.dumps(good).encode(), ctype=None), 415, "UNSUPPORTED_MEDIA_TYPE")
check("415 text/plain", call("POST", "/auth/login", raw=json.dumps(good).encode(), ctype="text/plain"), 415, "UNSUPPORTED_MEDIA_TYPE")
check("400 некорректный email", call("POST", "/auth/login", {"email": "nope", "password": "DemoUser2026!"}), 400, "VALIDATION_ERROR")
check("400 короткий пароль", call("POST", "/auth/login", {"email": "user@sport.example", "password": "a1"}), 400, "VALIDATION_ERROR")
check("400 пароль без цифры", call("POST", "/auth/login", {"email": "user@sport.example", "password": "OnlyLetters"}), 400, "VALIDATION_ERROR")
check("400 неизвестное поле", call("POST", "/auth/login", {**good, "extra": 1}), 400, "VALIDATION_ERROR")
check("400 нет password", call("POST", "/auth/login", {"email": "user@sport.example"}), 400, "VALIDATION_ERROR")
check("401 неверный пароль", call("POST", "/auth/login", {"email": "user@sport.example", "password": "Wrong2026pass"}), 401, "INVALID_CREDENTIALS")
check("401 нет такого email", call("POST", "/auth/login", {"email": "ghost@sport.example", "password": "DemoUser2026!"}), 401, "INVALID_CREDENTIALS")
check("403 заблокирован", call("POST", "/auth/login", {"email": "blocked@sport.example", "password": "DemoBlocked2026!"}), 403, "ACCOUNT_BLOCKED")
check("403 вход уже активен", call("POST", "/auth/login", good), 403, "ALREADY_AUTHENTICATED")
check("[доп.] end-session: 401 неверный пароль", call("POST", "/auth/end-session", {"email": "user@sport.example", "password": "Wrong2026pass"}), 401, "INVALID_CREDENTIALS")
check("[доп.] end-session: 200 завершает вход", call("POST", "/auth/end-session", good), 200, data={"loggedOut": True})
check("[доп.] после end-session вход снова возможен", call("POST", "/auth/login", good), 200, keys=ACCOUNT_KEYS)
check("нормализация email при входе (после выхода)", call("POST", "/auth/logout", uid=U), 200, data={"loggedOut": True})
check("200 вход, регистр и пробелы email", call("POST", "/auth/login", {"email": "  USER@Sport.Example ", "password": "DemoUser2026!"}), 200, data={"id": U, "email": "user@sport.example", "fullName": "Иванов Иван Иванович", "role": "USER"}, keys=ACCOUNT_KEYS)

print("== 5.2 Регистрация (№2) ==")
new = {"email": "new.user@sport.example", "password": "DemoNewUser2026!", "fullName": "Волков Алексей Игоревич"}
check("415", call("POST", "/auth/register", raw=json.dumps(new).encode(), ctype="text/plain"), 415, "UNSUPPORTED_MEDIA_TYPE")
check("400 пустое ФИО", call("POST", "/auth/register", {**new, "fullName": "   "}), 400, "VALIDATION_ERROR")
check("400 ФИО длиннее 200", call("POST", "/auth/register", {**new, "fullName": "я" * 201}), 400, "VALIDATION_ERROR")
check("400 email длиннее 320", call("POST", "/auth/register", {**new, "email": "a" * 320 + "@b.cc"}), 400, "VALIDATION_ERROR")
check("400 пароль 129 символов", call("POST", "/auth/register", {**new, "password": "a1" * 65}), 400, "VALIDATION_ERROR")
reg = check("201 регистрация", call("POST", "/auth/register", new), 201, keys=["accountId", "email", "emailConfirmed"])
assert reg["emailConfirmed"] is False
check("409 email занят (после нормализации)", call("POST", "/auth/register", {**new, "email": " NEW.user@sport.example "}), 409, "EMAIL_ALREADY_EXISTS")
check("409 email занят оператором", call("POST", "/auth/register", {**new, "email": "operator@sport.example"}), 409, "EMAIL_ALREADY_EXISTS")

print("== 5.3 Подтверждение email (№3) ==")
check("403 вход до подтверждения", call("POST", "/auth/login", {"email": new["email"], "password": new["password"]}), 403, "EMAIL_NOT_CONFIRMED")
check("403 сброс пароля до подтверждения", call("POST", "/auth/password-reset", {"email": new["email"], "newPassword": "Another2026"}), 403, "EMAIL_NOT_CONFIRMED")
check("404 неизвестный email", call("POST", "/auth/confirm-email", {"email": "ghost@sport.example"}), 404, "ACCOUNT_NOT_FOUND")
check("400 неверный email", call("POST", "/auth/confirm-email", {"email": "x"}), 400, "VALIDATION_ERROR")
check("200 подтверждение", call("POST", "/auth/confirm-email", {"email": new["email"]}), 200, data={"emailConfirmed": True})
check("409 повторное подтверждение", call("POST", "/auth/confirm-email", {"email": new["email"]}), 409, "EMAIL_ALREADY_CONFIRMED")

print("== 5.4 Восстановление пароля (№4) ==")
check("404 неизвестный email", call("POST", "/auth/password-reset", {"email": "ghost@sport.example", "newPassword": "Another2026"}), 404, "ACCOUNT_NOT_FOUND")
check("400 слабый пароль", call("POST", "/auth/password-reset", {"email": new["email"], "newPassword": "short"}), 400, "VALIDATION_ERROR")
newuser = check("200 вход нового пользователя", call("POST", "/auth/login", {"email": new["email"], "password": new["password"]}), 200, keys=ACCOUNT_KEYS)
NU = newuser["id"]
check("новый пользователь вошёл", call("GET", "/account", uid=NU), 200, keys=ACCOUNT_KEYS + ["emailConfirmed", "phone"])
check("200 смена пароля", call("POST", "/auth/password-reset", {"email": new["email"], "newPassword": "DemoNewPass2026!"}), 200, data={"passwordChanged": True})
check("смена пароля выключила вход", call("GET", "/account", uid=NU), 401, "UNAUTHORIZED")
check("старый пароль не подходит", call("POST", "/auth/login", {"email": new["email"], "password": new["password"]}), 401, "INVALID_CREDENTIALS")
check("новый пароль подходит", call("POST", "/auth/login", {"email": new["email"], "password": "DemoNewPass2026!"}), 200)

print("== 5.5 / 5.6 Профиль и выход (№5, №6) ==")
check("200 профиль USER", call("GET", "/account", uid=U), 200, data={"id": U, "email": "user@sport.example", "fullName": "Иванов Иван Иванович", "role": "USER", "emailConfirmed": True, "phone": "+375291001001"})
check("профиль оператора, phone null", call("GET", "/account", uid=O), 200, keys=ACCOUNT_KEYS + ["emailConfirmed", "phone"])
check("200 выход", call("POST", "/auth/logout", uid=NU), 200, data={"loggedOut": True})
check("401 повторный выход", call("POST", "/auth/logout", uid=NU), 401, "UNAUTHORIZED")
check("401 выход без заголовка", call("POST", "/auth/logout"), 401, "UNAUTHORIZED")
check("403 выход заблокированного", call("POST", "/auth/logout", uid=B), 403, "ACCOUNT_BLOCKED")

print("== 5.7 / 5.8 Категории (№7, №8) ==")
cats = [
    {"id": 1, "name": "Гантели", "description": "Инвентарь для силовых тренировок"},
    {"id": 2, "name": "Диски", "description": "Диски для штанг"},
    {"id": 3, "name": "Скамьи", "description": "Скамьи для тренировок"},
]
check("список категорий (гость)", call("GET", "/categories"), 200, data=cats, keys=CATEGORY_KEYS)
check("список категорий (роль)", call("GET", "/categories", uid=O), 200, data=cats)
check("одна категория", call("GET", "/categories/1"), 200, data=cats[0])
check("404 категория", call("GET", "/categories/999"), 404, "CATEGORY_NOT_FOUND")
for bad in ("0", "abc", "2147483648", "-1", "1.5"):
    check(f"400 id категории {bad!r}", call("GET", f"/categories/{bad}"), 400, "VALIDATION_ERROR")

print("== 5.9 / 5.10 Товары (№9, №10) ==")
check("список товаров, точные поля", call("GET", "/products"), 200, keys=PRODUCT_PUBLIC)
products = call("GET", "/products")[1]["data"]
assert [p["id"] for p in products] == [101, 102, 103], products
assert [p["inStock"] for p in products] == [True, True, False]
assert [p["price"] for p in products] == ["35.50", "58.90", "49.00"]
check("фильтр categoryId=1", call("GET", "/products?categoryId=1"), 200)
assert [p["id"] for p in call("GET", "/products?categoryId=1")[1]["data"]] == [101, 102]
check("categoryId без товаров -> []", call("GET", "/products?categoryId=3"), 200, data=[])
check("categoryId несуществующий -> []", call("GET", "/products?categoryId=777"), 200, data=[])
check("400 categoryId=abc", call("GET", "/products?categoryId=abc"), 400, "VALIDATION_ERROR")
check("400 categoryId=0", call("GET", "/products?categoryId=0"), 400, "VALIDATION_ERROR")
check("карточка 103 с нулевым остатком", call("GET", "/products/103"), 200, data={"id": 103, "categoryId": 2, "name": "Диск 10 кг", "description": "Посадочный диаметр 50 мм", "price": "49.00", "inStock": False})
check("оператор видит те же поля", call("GET", "/products/101", uid=O), 200, keys=PRODUCT_PUBLIC)
check("404 товар", call("GET", "/products/999"), 404, "PRODUCT_NOT_FOUND")
check("400 id товара 0", call("GET", "/products/0"), 400, "VALIDATION_ERROR")

print("== 5.11 Расчёт набора (№11) ==")
sc = "/products/set-cost"
check("пример ТЗ: 129.90", call("POST", sc, {"items": [{"productId": 101, "quantity": 2}, {"productId": 102, "quantity": 1}]}, uid=U), 200, data={"total": "129.90"})
check("повтор ID суммируется", call("POST", sc, {"items": [{"productId": 101, "quantity": 1}, {"productId": 101, "quantity": 1}]}, uid=U), 200, data={"total": "71.00"})
check("оператор может считать", call("POST", sc, {"items": [{"productId": 101, "quantity": 1}]}, uid=O), 200, data={"total": "35.50"})
check("администратор может считать", call("POST", sc, {"items": [{"productId": 101, "quantity": 1}]}, uid=A), 200, data={"total": "35.50"})
check("409 остатка не хватает (сумма повторов 13 > 12)", call("POST", sc, {"items": [{"productId": 101, "quantity": 7}, {"productId": 101, "quantity": 6}]}, uid=U), 409, "INSUFFICIENT_STOCK")
check("409 товар с остатком 0", call("POST", sc, {"items": [{"productId": 103, "quantity": 1}]}, uid=U), 409, "INSUFFICIENT_STOCK")
check("404 отсутствующий товар приоритетнее остатка", call("POST", sc, {"items": [{"productId": 103, "quantity": 5}, {"productId": 999, "quantity": 1}]}, uid=U), 404, "PRODUCT_NOT_FOUND")
check("400 пустой items", call("POST", sc, {"items": []}, uid=U), 400, "VALIDATION_ERROR")
check("400 quantity=0", call("POST", sc, {"items": [{"productId": 101, "quantity": 0}]}, uid=U), 400, "VALIDATION_ERROR")
check("400 quantity строкой", call("POST", sc, {"items": [{"productId": 101, "quantity": "1"}]}, uid=U), 400, "VALIDATION_ERROR")
check("400 productId=0", call("POST", sc, {"items": [{"productId": 0, "quantity": 1}]}, uid=U), 400, "VALIDATION_ERROR")
check("400 лишнее поле позиции", call("POST", sc, {"items": [{"productId": 101, "quantity": 1, "x": 1}]}, uid=U), 400, "VALIDATION_ERROR")
check("400 лишнее поле тела", call("POST", sc, {"items": [{"productId": 101, "quantity": 1}], "x": 1}, uid=U), 400, "VALIDATION_ERROR")
check("401 гость", call("POST", sc, {"items": [{"productId": 101, "quantity": 1}]}), 401, "UNAUTHORIZED")
check("415", call("POST", sc, raw=b'{"items": []}', ctype="text/plain", uid=U), 415, "UNSUPPORTED_MEDIA_TYPE")
assert call("GET", "/inventory/summary", uid=O)[1]["data"]["totalStockValue"] == "543.80", "расчёт набора изменил склад"
print("ok    склад после расчётов не изменился")

print("== 5.12 / 5.13 Складские отчёты (№12, №13) ==")
check("сводка: 3 позиции, 543.80", call("GET", "/inventory/summary", uid=O), 200, data={"positionCount": 3, "totalStockValue": "543.80"})
check("сводка для администратора", call("GET", "/inventory/summary", uid=A), 200)
check("403 сводка USER", call("GET", "/inventory/summary", uid=U), 403, "FORBIDDEN")
check("401 сводка гость", call("GET", "/inventory/summary"), 401, "UNAUTHORIZED")
check("403 сводка заблокированный", call("GET", "/inventory/summary", uid=B), 403, "ACCOUNT_BLOCKED")
low = [
    {"id": 102, "categoryId": 1, "name": "Гантель 10 кг", "stockQuantity": 2, "minStock": 4},
    {"id": 103, "categoryId": 2, "name": "Диск 10 кг", "stockQuantity": 0, "minStock": 3},
]
check("пополнение: 102 и 103", call("GET", "/inventory/low-stock", uid=O), 200, data=low)
check("403 пополнение USER", call("GET", "/inventory/low-stock", uid=U), 403, "FORBIDDEN")

print("== 5.14-5.16 Категории: запись (№14-16) ==")
check("401 создание гостем", call("POST", "/categories", {"name": "Эспандеры", "description": ""}), 401, "UNAUTHORIZED")
check("403 создание оператором", call("POST", "/categories", {"name": "Эспандеры", "description": ""}, uid=O), 403, "FORBIDDEN")
check("403 создание USER", call("POST", "/categories", {"name": "Эспандеры", "description": ""}, uid=U), 403, "FORBIDDEN")
check("400 нет description", call("POST", "/categories", {"name": "Эспандеры"}, uid=A), 400, "VALIDATION_ERROR")
check("400 пустое название", call("POST", "/categories", {"name": "  ", "description": ""}, uid=A), 400, "VALIDATION_ERROR")
check("400 название 121 символ", call("POST", "/categories", {"name": "я" * 121, "description": ""}, uid=A), 400, "VALIDATION_ERROR")
check("400 описание 2001 символ", call("POST", "/categories", {"name": "Х", "description": "я" * 2001}, uid=A), 400, "VALIDATION_ERROR")
check("415 создание", call("POST", "/categories", raw=b"{}", ctype="text/plain", uid=A), 415, "UNSUPPORTED_MEDIA_TYPE")
check("201 пример ТЗ", call("POST", "/categories", {"name": "Эспандеры", "description": "Инвентарь для упражнений"}, uid=A), 201, data={"id": 4, "name": "Эспандеры", "description": "Инвентарь для упражнений"})
check("409 название занято", call("POST", "/categories", {"name": "  Эспандеры ", "description": "x"}, uid=A), 409, "CATEGORY_NAME_TAKEN")
check("201 пустое описание допустимо", call("POST", "/categories", {"name": "Пустая", "description": ""}, uid=A), 201, data={"id": 5, "name": "Пустая", "description": ""})
check("400 PATCH пустой объект", call("PATCH", "/categories/1", {}, uid=A), 400, "VALIDATION_ERROR")
check("400 PATCH неизвестное поле", call("PATCH", "/categories/1", {"x": 1}, uid=A), 400, "VALIDATION_ERROR")
check("404 PATCH несуществующей", call("PATCH", "/categories/999", {"name": "Q"}, uid=A), 404, "CATEGORY_NOT_FOUND")
check("409 PATCH на занятое имя", call("PATCH", "/categories/4", {"name": "Гантели"}, uid=A), 409, "CATEGORY_NAME_TAKEN")
check("200 PATCH тем же именем", call("PATCH", "/categories/4", {"name": "Эспандеры"}, uid=A), 200)
check("200 PATCH описания (пример ТЗ)", call("PATCH", "/categories/1", {"description": "Гантели для домашних тренировок"}, uid=A), 200, data={"id": 1, "name": "Гантели", "description": "Гантели для домашних тренировок"})
check("403 PATCH оператором", call("PATCH", "/categories/1", {"name": "Z"}, uid=O), 403, "FORBIDDEN")
check("409 удаление категории с товарами", call("DELETE", "/categories/1", uid=A), 409, "CATEGORY_NOT_EMPTY")
check("200 удаление пустой категории", call("DELETE", "/categories/5", uid=A), 200, data={"deleted": True})
check("404 повторное удаление", call("DELETE", "/categories/5", uid=A), 404, "CATEGORY_NOT_FOUND")
check("403 удаление оператором", call("DELETE", "/categories/4", uid=O), 403, "FORBIDDEN")
check("категория 1 сохранилась", call("GET", "/categories/1"), 200)

print("== 5.17-5.20 Товары: запись (№17-20) ==")
today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
newp = {"name": "Гантель 8 кг", "categoryId": 1, "description": "Стальная", "price": "47.50", "stockQuantity": 8, "minStock": 3}
check("401 создание гостем", call("POST", "/products", newp), 401, "UNAUTHORIZED")
check("403 создание USER", call("POST", "/products", newp, uid=U), 403, "FORBIDDEN")
check("404 категория отсутствует", call("POST", "/products", {**newp, "categoryId": 999}, uid=O), 404, "CATEGORY_NOT_FOUND")
for bad_price in ("47.5", "0.00", "-1.00", "10000000000.00", "abc", ".50"):
    check(f"400 цена {bad_price!r}", call("POST", "/products", {**newp, "price": bad_price}, uid=O), 400, "VALIDATION_ERROR")
check("400 цена числом", call("POST", "/products", {**newp, "price": 47.5}, uid=O), 400, "VALIDATION_ERROR")
check("400 отрицательный остаток", call("POST", "/products", {**newp, "stockQuantity": -1}, uid=O), 400, "VALIDATION_ERROR")
check("400 отрицательный минимум", call("POST", "/products", {**newp, "minStock": -1}, uid=O), 400, "VALIDATION_ERROR")
check("400 нет stockQuantity", call("POST", "/products", {k: v for k, v in newp.items() if k != "stockQuantity"}, uid=O), 400, "VALIDATION_ERROR")
check("400 название 161 символ", call("POST", "/products", {**newp, "name": "я" * 161}, uid=O), 400, "VALIDATION_ERROR")
check("400 неизвестное поле", call("POST", "/products", {**newp, "createdAt": "2020-01-01"}, uid=O), 400, "VALIDATION_ERROR")
check("415", call("POST", "/products", raw=b"{}", ctype="text/plain", uid=O), 415, "UNSUPPORTED_MEDIA_TYPE")
created = check("201 пример ТЗ", call("POST", "/products", newp, uid=O), 201, data={"id": 104, "categoryId": 1, "name": "Гантель 8 кг", "description": "Стальная", "price": "47.50", "inStock": True, "stockQuantity": 8, "minStock": 3, "createdAt": today}, keys=PRODUCT_STAFF)
nomin = check("201 без minStock -> 0, остаток 0 -> inStock=false", call("POST", "/products", {"name": "Коврик", "categoryId": 3, "description": "", "price": "10.00", "stockQuantity": 0}, uid=A), 201, keys=PRODUCT_STAFF)
assert nomin["minStock"] == 0 and nomin["inStock"] is False and nomin["id"] == 105
check("400 PATCH пустой объект", call("PATCH", "/products/101", {}, uid=O), 400, "VALIDATION_ERROR")
check("400 PATCH stockQuantity запрещён (отдельная операция)", call("PATCH", "/products/101", {"stockQuantity": 5}, uid=O), 400, "VALIDATION_ERROR")
check("404 PATCH товара", call("PATCH", "/products/999", {"price": "1.00"}, uid=O), 404, "PRODUCT_NOT_FOUND")
check("404 PATCH в несуществующую категорию", call("PATCH", "/products/101", {"categoryId": 999}, uid=O), 404, "CATEGORY_NOT_FOUND")
check("400 PATCH цена", call("PATCH", "/products/101", {"price": "36.5"}, uid=O), 400, "VALIDATION_ERROR")
check("200 PATCH пример ТЗ", call("PATCH", "/products/101", {"price": "36.50", "minStock": 6}, uid=O), 200, data={"id": 101, "categoryId": 1, "name": "Гантель 5 кг", "description": "Обрезиненная", "price": "36.50", "inStock": True, "stockQuantity": 12, "minStock": 6, "createdAt": "2026-12-10"})
check("200 PATCH смена категории", call("PATCH", "/products/105", {"categoryId": 1}, uid=A), 200)
check("403 PATCH USER", call("PATCH", "/products/101", {"price": "1.00"}, uid=U), 403, "FORBIDDEN")
check("200 остаток 5 (пример ТЗ)", call("PATCH", "/products/102/stock", {"stockQuantity": 5}, uid=O), 200, data={"id": 102, "categoryId": 1, "name": "Гантель 10 кг", "description": "Обрезиненная", "price": "58.90", "inStock": True, "stockQuantity": 5, "minStock": 4, "createdAt": "2026-12-10"})
check("пересчёт сводки после правок", call("GET", "/inventory/summary", uid=O), 200, data={"positionCount": 5, "totalStockValue": "1112.50"})
low_ids = [p["id"] for p in call("GET", "/inventory/low-stock", uid=O)[1]["data"]]
assert low_ids == [103], low_ids
print("ok    после пополнения 102 из списка пополнения исчез, равенство порогу не считается")
check("200 остаток = минимум не попадает в пополнение", call("PATCH", "/products/102/stock", {"stockQuantity": 4}, uid=O), 200)
assert 102 not in [p["id"] for p in call("GET", "/inventory/low-stock", uid=O)[1]["data"]]
check("200 остаток 3 -> в списке пополнения", call("PATCH", "/products/102/stock", {"stockQuantity": 3}, uid=O), 200)
assert 102 in [p["id"] for p in call("GET", "/inventory/low-stock", uid=O)[1]["data"]]
check("400 остаток -1", call("PATCH", "/products/102/stock", {"stockQuantity": -1}, uid=O), 400, "VALIDATION_ERROR")
check("400 остаток строкой", call("PATCH", "/products/102/stock", {"stockQuantity": "5"}, uid=O), 400, "VALIDATION_ERROR")
check("400 остаток пустое тело", call("PATCH", "/products/102/stock", {}, uid=O), 400, "VALIDATION_ERROR")
check("404 остаток несуществующего", call("PATCH", "/products/999/stock", {"stockQuantity": 1}, uid=O), 404, "PRODUCT_NOT_FOUND")
check("403 остаток USER", call("PATCH", "/products/102/stock", {"stockQuantity": 1}, uid=U), 403, "FORBIDDEN")
check("200 удаление товара (пример ТЗ)", call("DELETE", "/products/103", uid=O), 200, data={"deleted": True})
check("товар 103 исчез из каталога", call("GET", "/products/103"), 404, "PRODUCT_NOT_FOUND")
check("404 повторное удаление", call("DELETE", "/products/103", uid=O), 404, "PRODUCT_NOT_FOUND")
check("403 удаление USER", call("DELETE", "/products/101", uid=U), 403, "FORBIDDEN")
check("категория 2 теперь пуста и удаляема", call("DELETE", "/categories/2", uid=A), 200)

print("== 5.21 / 5.22 Пользователи (№21, №22) ==")
users = call("GET", "/users", uid=O)
check("список пользователей (оператор)", users, 200, keys=USER_KEYS)
assert all(u["role"] == "USER" for u in users[1]["data"]) and len(users[1]["data"]) == 2, users
check("список пользователей (администратор)", call("GET", "/users", uid=A), 200)
check("403 список USER", call("GET", "/users", uid=U), 403, "FORBIDDEN")
check("401 список гость", call("GET", "/users"), 401, "UNAUTHORIZED")
pu = f"/users/{U}/phone"
check("200 телефон (пример ТЗ)", call("PATCH", pu, {"phone": "+375291001002"}, uid=O), 200, data={"id": U, "email": "user@sport.example", "fullName": "Иванов Иван Иванович", "role": "USER", "phone": "+375291001002"})
for bad in ("375291001002", "+0291001002", "+12345", "+1234567890123456", "+37529abc1002", ""):
    check(f"400 телефон {bad!r}", call("PATCH", pu, {"phone": bad}, uid=O), 400, "VALIDATION_ERROR")
check("400 телефон null", call("PATCH", pu, {"phone": None}, uid=O), 400, "VALIDATION_ERROR")
check("400 UUID в пути", call("PATCH", "/users/zzz/phone", {"phone": "+375291001002"}, uid=O), 400, "VALIDATION_ERROR")
check("404 пользователя нет", call("PATCH", f"/users/{NOBODY}/phone", {"phone": "+375291001002"}, uid=O), 404, "ACCOUNT_NOT_FOUND")
check("404 цель не USER (оператор)", call("PATCH", f"/users/{O}/phone", {"phone": "+375291001002"}, uid=A), 404, "ACCOUNT_NOT_FOUND")
check("403 телефон от USER", call("PATCH", pu, {"phone": "+375291001003"}, uid=U), 403, "FORBIDDEN")
check("200 телефон от администратора", call("PATCH", pu, {"phone": "+375291001001"}, uid=A), 200)

print("== 5.23-5.27 Операторы (№23-27) ==")
ops = call("GET", "/operators", uid=A)
check("список операторов", ops, 200, keys=OPERATOR_KEYS)
assert [o["id"] for o in ops[1]["data"]] == [O, B], ops
assert ops[1]["data"][1]["isBlocked"] is True and ops[1]["data"][0]["isLoggedIn"] is True
check("403 список оператором", call("GET", "/operators", uid=O), 403, "FORBIDDEN")
check("401 список гостем", call("GET", "/operators"), 401, "UNAUTHORIZED")
check("карточка заблокированного оператора", call("GET", f"/operators/{B}", uid=A), 200, data={"id": B, "email": "blocked@sport.example", "fullName": "Орлова Ольга Олеговна", "role": "OPERATOR", "emailConfirmed": True, "isLoggedIn": False, "isBlocked": True})
check("404 оператора нет", call("GET", f"/operators/{NOBODY}", uid=A), 404, "ACCOUNT_NOT_FOUND")
check("404 цель не OPERATOR (USER)", call("GET", f"/operators/{U}", uid=A), 404, "ACCOUNT_NOT_FOUND")
check("404 цель не OPERATOR (ADMIN)", call("GET", f"/operators/{A}", uid=A), 404, "ACCOUNT_NOT_FOUND")
check("400 UUID в пути", call("GET", "/operators/12345", uid=A), 400, "VALIDATION_ERROR")
op_new = {"fullName": "Смирнова Елена Петровна", "email": "new.operator@sport.example", "password": "DemoNewOperator2026!"}
check("403 создание оператором", call("POST", "/operators", op_new, uid=O), 403, "FORBIDDEN")
check("400 слабый пароль", call("POST", "/operators", {**op_new, "password": "short"}, uid=A), 400, "VALIDATION_ERROR")
check("400 нет ФИО", call("POST", "/operators", {k: v for k, v in op_new.items() if k != "fullName"}, uid=A), 400, "VALIDATION_ERROR")
check("415", call("POST", "/operators", raw=b"{}", ctype="text/plain", uid=A), 415, "UNSUPPORTED_MEDIA_TYPE")
co = check("201 создание оператора", call("POST", "/operators", op_new, uid=A), 201, keys=OPERATOR_KEYS)
assert co["role"] == "OPERATOR" and co["emailConfirmed"] is False and co["isLoggedIn"] is False and co["isBlocked"] is False
N = co["id"]
check("409 email занят", call("POST", "/operators", op_new, uid=A), 409, "EMAIL_ALREADY_EXISTS")
check("403 вход до подтверждения", call("POST", "/auth/login", {"email": op_new["email"], "password": op_new["password"]}), 403, "EMAIL_NOT_CONFIRMED")
call("POST", "/auth/confirm-email", {"email": op_new["email"]})
check("вход нового оператора", call("POST", "/auth/login", {"email": op_new["email"], "password": op_new["password"]}), 200, data={"id": N, "email": op_new["email"], "fullName": op_new["fullName"], "role": "OPERATOR"})
check("новый оператор видит склад", call("GET", "/inventory/summary", uid=N), 200)
check("400 PATCH пустой объект", call("PATCH", f"/operators/{N}", {}, uid=A), 400, "VALIDATION_ERROR")
check("400 PATCH неизвестное поле", call("PATCH", f"/operators/{N}", {"role": "ADMIN"}, uid=A), 400, "VALIDATION_ERROR")
check("404 PATCH не оператор", call("PATCH", f"/operators/{U}", {"fullName": "Х"}, uid=A), 404, "ACCOUNT_NOT_FOUND")
check("403 PATCH оператором", call("PATCH", f"/operators/{N}", {"fullName": "Х"}, uid=O), 403, "FORBIDDEN")
check("смена только ФИО: флаги сохраняются", call("PATCH", f"/operators/{N}", {"fullName": "Смирнова Елена Алексеевна"}, uid=A), 200, data={"id": N, "email": op_new["email"], "fullName": "Смирнова Елена Алексеевна", "role": "OPERATOR", "emailConfirmed": True, "isLoggedIn": True, "isBlocked": False})
check("тот же email (регистр): флаги сохраняются", call("PATCH", f"/operators/{N}", {"email": " NEW.Operator@sport.example "}, uid=A), 200, data={"id": N, "email": op_new["email"], "fullName": "Смирнова Елена Алексеевна", "role": "OPERATOR", "emailConfirmed": True, "isLoggedIn": True, "isBlocked": False})
check("409 email занят другой записью", call("PATCH", f"/operators/{N}", {"email": "admin@sport.example"}, uid=A), 409, "EMAIL_ALREADY_EXISTS")
check("400 некорректный email", call("PATCH", f"/operators/{N}", {"email": "nope"}, uid=A), 400, "VALIDATION_ERROR")
check("смена email сбрасывает confirmed и вход", call("PATCH", f"/operators/{N}", {"email": "changed.operator@sport.example"}, uid=A), 200, data={"id": N, "email": "changed.operator@sport.example", "fullName": "Смирнова Елена Алексеевна", "role": "OPERATOR", "emailConfirmed": False, "isLoggedIn": False, "isBlocked": False})
check("после смены email вход оператора недействителен", call("GET", "/inventory/summary", uid=N), 401, "UNAUTHORIZED")
call("POST", "/auth/confirm-email", {"email": "changed.operator@sport.example"})
call("POST", "/auth/login", {"email": "changed.operator@sport.example", "password": op_new["password"]})
bl = f"/operators/{N}/block"
check("403 блокировка оператором", call("PATCH", bl, {"isBlocked": True}, uid=O), 403, "FORBIDDEN")
check("400 isBlocked не boolean", call("PATCH", bl, {"isBlocked": "true"}, uid=A), 400, "VALIDATION_ERROR")
check("400 нет isBlocked", call("PATCH", bl, {}, uid=A), 400, "VALIDATION_ERROR")
check("404 блокировка не оператора", call("PATCH", f"/operators/{U}/block", {"isBlocked": True}, uid=A), 404, "ACCOUNT_NOT_FOUND")
check("блокировка выключает вход", call("PATCH", bl, {"isBlocked": True}, uid=A), 200, data={"id": N, "email": "changed.operator@sport.example", "fullName": "Смирнова Елена Алексеевна", "role": "OPERATOR", "emailConfirmed": True, "isLoggedIn": False, "isBlocked": True})
check("заблокированный оператор: 403", call("GET", "/inventory/summary", uid=N), 403, "ACCOUNT_BLOCKED")
check("заблокированный не может войти", call("POST", "/auth/login", {"email": "changed.operator@sport.example", "password": op_new["password"]}), 403, "ACCOUNT_BLOCKED")
check("повторная блокировка допустима", call("PATCH", bl, {"isBlocked": True}, uid=A), 200)
check("разблокировка: вход остаётся выключенным", call("PATCH", bl, {"isBlocked": False}, uid=A), 200, data={"id": N, "email": "changed.operator@sport.example", "fullName": "Смирнова Елена Алексеевна", "role": "OPERATOR", "emailConfirmed": True, "isLoggedIn": False, "isBlocked": False})
check("после разблокировки вход возможен", call("POST", "/auth/login", {"email": "changed.operator@sport.example", "password": op_new["password"]}), 200)

print("== 3. Общий контракт ==")
check("пример ошибки: details непустой только для VALIDATION_ERROR", call("POST", "/auth/login", {"email": "bad", "password": "DemoUser2026!"}, uid=None), 400, "VALIDATION_ERROR")
r = call("POST", "/auth/login", {"email": "bad", "password": "DemoUser2026!"})
assert r[1]["error"]["details"] and {"field", "message"} <= set(r[1]["error"]["details"][0]), r
r = call("GET", "/products/999")
assert r[1]["error"]["details"] == [], r
print("ok    details пуст для ошибок без привязки к полям")
r = call("POST", "/auth/login", raw=b"{broken", ctype="application/json")
check("400 битый JSON", r, 400, "VALIDATION_ERROR")
check("400 тело не объект", call("POST", "/auth/login", raw=b"[]", ctype="application/json"), 400, "VALIDATION_ERROR")
check("application/json; charset=utf-8 принимается", call("POST", "/auth/login", raw=json.dumps({"email": "ghost@sport.example", "password": "DemoUser2026!"}).encode(), ctype="application/json; charset=utf-8"), 401, "INVALID_CREDENTIALS")

print()
print(f"Пройдено: {passed}, провалено: {len(failed)}")
for name, problems in failed:
    print(f" - {name}: {'; '.join(problems)}")
sys.exit(1 if failed else 0)
