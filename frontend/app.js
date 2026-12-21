const app = document.getElementById("app");
const navEl = document.getElementById("nav");
const userEl = document.getElementById("user");
const toastEl = document.getElementById("toast");

const state = {
  userId: localStorage.getItem("userId"),
  account: null,
};

const ROLE_NAMES = { USER: "Покупатель", OPERATOR: "Оператор", ADMIN: "Администратор" };

/* ---------- helpers ---------- */

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

const byn = (value) => `${value} BYN`;

class ApiErr extends Error {
  constructor(message, code, status) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const sendId = auth && state.userId;
  if (sendId) headers["X-User-Id"] = state.userId;

  const response = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let payload = {};
  try {
    payload = await response.json();
  } catch {}

  if (!response.ok) {
    const error = payload.error || { code: "ERROR", message: "Ошибка запроса", details: [] };
    const details = (error.details || []).map((d) => d.message).join("; ");
    if (response.status === 401 && sendId) {
      setSession(null);
    }
    throw new ApiErr(details || error.message, error.code, response.status);
  }
  return payload.data;
}

function toast(text, isError = false) {
  toastEl.textContent = text;
  toastEl.className = isError ? "toast err" : "toast";
  toastEl.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (toastEl.hidden = true), 3000);
}

function setSession(account) {
  state.account = account;
  state.userId = account ? account.id : null;
  if (account) localStorage.setItem("userId", account.id);
  else localStorage.removeItem("userId");
  renderHeader();
}

async function loadAccount() {
  if (!state.userId) return;
  try {
    state.account = await api("/api/v1/account");
  } catch {
    setSession(null);
  }
}

/* ---------- header ---------- */

function renderHeader() {
  const role = state.account?.role;
  const path = (location.hash || "#/").split("?")[0];
  const links = [["#/", "Каталог"]];
  if (role === "OPERATOR" || role === "ADMIN") {
    links.push(["#/staff", "Склад"], ["#/users", "Покупатели"]);
  }
  if (role === "ADMIN") {
    links.push(["#/categories", "Категории"], ["#/operators", "Операторы"]);
  }
  navEl.innerHTML = links
    .map(([href, label]) => `<a href="${href}" class="${path === href ? "on" : ""}">${label}</a>`)
    .join("");

  if (state.account) {
    userEl.innerHTML = `<a class="who" href="#/account">${esc(state.account.fullName)}</a><button type="button" id="logout">Выйти</button>`;
    document.getElementById("logout").onclick = async () => {
      try {
        await api("/api/v1/auth/logout", { method: "POST" });
      } catch {}
      setSession(null);
      location.hash = "#/";
      route();
    };
  } else {
    userEl.innerHTML = `<a href="#/login">Войти</a><a href="#/register">Регистрация</a>`;
  }
}

/* ---------- dialog form ---------- */

function fieldHtml(field, value) {
  const v = value ?? field.value ?? "";
  const req = field.required ? "required" : "";
  let control;
  if (field.type === "select") {
    control = `<select name="${field.name}" ${req}>${field.options
      .map((o) => `<option value="${esc(o.value)}" ${String(o.value) === String(v) ? "selected" : ""}>${esc(o.label)}</option>`)
      .join("")}</select>`;
  } else if (field.type === "textarea") {
    control = `<textarea name="${field.name}" ${req}>${esc(v)}</textarea>`;
  } else {
    const extra = field.type === "number" ? `min="${field.min ?? 0}"` : "";
    control = `<input name="${field.name}" type="${field.type || "text"}" value="${esc(v)}" placeholder="${esc(field.placeholder || "")}" ${extra} ${req} />`;
  }
  return `<label>${esc(field.label)}${control}</label>`;
}

function formDialog({ title, fields, values = {}, submit = "Сохранить", onSubmit }) {
  const dlg = document.createElement("dialog");
  dlg.innerHTML = `
    <form>
      <h2>${esc(title)}</h2>
      ${fields.map((f) => fieldHtml(f, values[f.name])).join("")}
      <p class="msg err" hidden></p>
      <div class="actions">
        <button type="button" class="ghost" data-cancel>Отмена</button>
        <button type="submit">${esc(submit)}</button>
      </div>
    </form>`;
  document.body.appendChild(dlg);
  const form = dlg.querySelector("form");
  const err = dlg.querySelector(".msg");
  dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
  dlg.addEventListener("close", () => dlg.remove());
  form.onsubmit = async (event) => {
    event.preventDefault();
    err.hidden = true;
    const data = {};
    for (const f of fields) {
      const raw = new FormData(form).get(f.name);
      data[f.name] = f.type === "number" || f.number ? Number(raw) : raw;
    }
    try {
      await onSubmit(data);
      dlg.close();
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
  };
  dlg.showModal();
}

/* ---------- guards ---------- */

function needRole(roles) {
  if (!state.account) {
    location.hash = "#/login";
    return false;
  }
  if (roles && !roles.includes(state.account.role)) {
    app.innerHTML = `<h1>Нет доступа</h1><p class="muted">Этот раздел недоступен для вашей роли.</p>`;
    return false;
  }
  return true;
}

function guestOnly() {
  if (state.account) {
    location.hash = "#/";
    return false;
  }
  return true;
}

/* ---------- catalog ---------- */

async function pageCatalog(query) {
  const categoryId = query.get("categoryId");
  const [categories, products] = await Promise.all([
    api("/api/v1/categories"),
    api(`/api/v1/products${categoryId ? `?categoryId=${encodeURIComponent(categoryId)}` : ""}`),
  ]);
  const names = Object.fromEntries(categories.map((c) => [c.id, c.name]));
  const canCalc = Boolean(state.account);

  const filter = [`<a href="#/" class="${categoryId ? "" : "on"}">Все</a>`]
    .concat(categories.map((c) => `<a href="#/?categoryId=${c.id}" class="${String(c.id) === categoryId ? "on" : ""}">${esc(c.name)}</a>`))
    .join("");

  const rows = products
    .map(
      (p) => `
      <div class="item">
        <div>
          <a class="name" href="#/product/${p.id}">${esc(p.name)}</a>
          <div class="meta">${esc(names[p.categoryId] || "")}${p.description ? " · " + esc(p.description) : ""}</div>
        </div>
        <div class="price">${byn(p.price)}</div>
        <div class="tag ${p.inStock ? "" : "no"}">${p.inStock ? "В наличии" : "Нет в наличии"}</div>
        ${canCalc ? `<input type="number" min="0" value="0" data-qty="${p.id}" aria-label="Количество" ${p.inStock ? "" : "disabled"} />` : ""}
      </div>`
    )
    .join("");

  app.innerHTML = `
    <h1>Каталог</h1>
    <div class="filter">${filter}</div>
    <div class="list ${canCalc ? "qty" : ""}">${rows || `<div class="empty">Товаров нет.</div>`}</div>
    ${
      canCalc
        ? `<div class="calc"><button type="button" id="calc">Рассчитать набор</button><span class="total muted" id="total">Укажите количество у нужных товаров</span></div>`
        : `<p class="muted small" style="margin-top:16px"><a href="#/login">Войдите</a>, чтобы рассчитать стоимость набора.</p>`
    }`;

  if (canCalc) {
    document.getElementById("calc").onclick = async () => {
      const total = document.getElementById("total");
      const items = [...app.querySelectorAll("[data-qty]")]
        .map((el) => ({ productId: Number(el.dataset.qty), quantity: Number(el.value) }))
        .filter((item) => item.quantity > 0);
      if (!items.length) {
        total.className = "total err";
        total.textContent = "Выберите хотя бы один товар";
        return;
      }
      try {
        const result = await api("/api/v1/products/set-cost", { method: "POST", body: { items } });
        total.className = "total";
        total.textContent = `Итого: ${byn(result.total)}`;
      } catch (e) {
        total.className = "total err";
        total.textContent = e.message;
      }
    };
  }
}

async function pageProduct(id) {
  const product = await api(`/api/v1/products/${id}`);
  const category = await api(`/api/v1/categories/${product.categoryId}`);
  app.innerHTML = `
    <a class="back" href="#/">← Каталог</a>
    <div class="card">
      <h1 style="margin-bottom:6px">${esc(product.name)}</h1>
      <p class="muted">${esc(category.name)}</p>
      <p>${esc(product.description || "Без описания")}</p>
      <p class="price" style="font-size:20px">${byn(product.price)}</p>
      <p class="tag ${product.inStock ? "" : "no"}">${product.inStock ? "В наличии" : "Нет в наличии"}</p>
    </div>`;
}

/* ---------- auth ---------- */

function pageLogin(query) {
  if (!guestOnly()) return;
  app.innerHTML = `
    <div class="auth">
      <h1>Вход</h1>
      <form id="form">
        <label>Email<input name="email" type="email" autocomplete="username" required value="${esc(query.get("email") || "")}" /></label>
        <label>Пароль<input name="password" type="password" autocomplete="current-password" required /></label>
        <button type="submit">Войти</button>
        <div id="msg"></div>
        <div class="links"><a href="#/reset">Забыли пароль?</a><a href="#/register">Регистрация</a></div>
      </form>
    </div>`;
  const form = document.getElementById("form");
  const msg = document.getElementById("msg");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    try {
      const credentials = { email: data.get("email"), password: data.get("password") };
      const login = () => api("/api/v1/auth/login", { method: "POST", auth: false, body: credentials });
      let account;
      try {
        account = await login();
      } catch (e) {
        if (e.code !== "ALREADY_AUTHENTICATED") throw e;
        // Пароль уже проверен сервером. Вход общий для всех устройств, поэтому закрываем прежний сеанс.
        await api("/api/v1/auth/end-session", { method: "POST", auth: false, body: credentials });
        account = await login();
      }
      state.userId = account.id;
      localStorage.setItem("userId", account.id);
      await loadAccount();
      location.hash = "#/";
    } catch (e) {
      msg.className = "msg err";
      msg.textContent = e.message;
      if (e.code === "EMAIL_NOT_CONFIRMED") {
        msg.innerHTML = `Email не подтверждён. <br /><button type="button" class="ghost sm" id="confirm">Подтвердить email</button>`;
        document.getElementById("confirm").onclick = async () => {
          try {
            await api("/api/v1/auth/confirm-email", { method: "POST", auth: false, body: { email: data.get("email") } });
            msg.className = "msg ok";
            msg.textContent = "Email подтверждён. Теперь можно войти.";
          } catch (err) {
            msg.className = "msg err";
            msg.textContent = err.message;
          }
        };
      }
    }
  };
}

function pageRegister() {
  if (!guestOnly()) return;
  app.innerHTML = `
    <div class="auth">
      <h1>Регистрация</h1>
      <form id="form">
        <label>ФИО<input name="fullName" autocomplete="name" required /></label>
        <label>Email<input name="email" type="email" autocomplete="username" required /></label>
        <label>Пароль<input name="password" type="password" autocomplete="new-password" required /><span class="muted small" style="font-weight:400">От 8 символов, буква и цифра</span></label>
        <button type="submit">Создать аккаунт</button>
        <div id="msg"></div>
        <div class="links"><a href="#/login">Уже есть аккаунт</a></div>
      </form>
    </div>`;
  const form = document.getElementById("form");
  const msg = document.getElementById("msg");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    try {
      const result = await api("/api/v1/auth/register", {
        method: "POST",
        auth: false,
        body: { fullName: data.get("fullName"), email: data.get("email"), password: data.get("password") },
      });
      form.innerHTML = `
        <p><b>Аккаунт создан.</b></p>
        <p class="muted">Нужно подтвердить email ${esc(result.email)}. В этой версии письма не отправляются, подтвердить можно кнопкой.</p>
        <button type="button" id="confirm">Подтвердить email</button>
        <div id="msg"></div>`;
      document.getElementById("confirm").onclick = async () => {
        const out = document.getElementById("msg");
        try {
          await api("/api/v1/auth/confirm-email", { method: "POST", auth: false, body: { email: result.email } });
          location.hash = `#/login?email=${encodeURIComponent(result.email)}`;
          toast("Email подтверждён, войдите");
        } catch (e) {
          out.className = "msg err";
          out.textContent = e.message;
        }
      };
    } catch (e) {
      msg.className = "msg err";
      msg.textContent = e.message;
    }
  };
}

function pageReset() {
  if (!guestOnly()) return;
  app.innerHTML = `
    <div class="auth">
      <h1>Новый пароль</h1>
      <form id="form">
        <label>Email<input name="email" type="email" required /></label>
        <label>Новый пароль<input name="newPassword" type="password" autocomplete="new-password" required /></label>
        <button type="submit">Сменить пароль</button>
        <div id="msg"></div>
        <div class="links"><a href="#/login">Назад ко входу</a></div>
      </form>
    </div>`;
  const form = document.getElementById("form");
  const msg = document.getElementById("msg");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    try {
      await api("/api/v1/auth/password-reset", {
        method: "POST",
        auth: false,
        body: { email: data.get("email"), newPassword: data.get("newPassword") },
      });
      location.hash = `#/login?email=${encodeURIComponent(data.get("email"))}`;
      toast("Пароль изменён, войдите");
    } catch (e) {
      msg.className = "msg err";
      msg.textContent = e.message;
    }
  };
}

async function pageAccount() {
  if (!needRole()) return;
  const a = await api("/api/v1/account");
  app.innerHTML = `
    <h1>Профиль</h1>
    <div class="card">
      <dl class="dl">
        <dt>ФИО</dt><dd>${esc(a.fullName)}</dd>
        <dt>Email</dt><dd>${esc(a.email)}</dd>
        <dt>Роль</dt><dd>${ROLE_NAMES[a.role] || a.role}</dd>
        <dt>Телефон</dt><dd>${esc(a.phone || "не указан")}</dd>
        <dt>Email подтверждён</dt><dd>${a.emailConfirmed ? "да" : "нет"}</dd>
      </dl>
    </div>`;
}

/* ---------- staff: stock ---------- */

async function pageStaff() {
  if (!needRole(["OPERATOR", "ADMIN"])) return;
  const [summary, low, products, categories] = await Promise.all([
    api("/api/v1/inventory/summary"),
    api("/api/v1/inventory/low-stock"),
    api("/api/v1/inventory/products"),
    api("/api/v1/categories"),
  ]);
  const names = Object.fromEntries(categories.map((c) => [c.id, c.name]));
  const lowIds = new Set(low.map((p) => p.id));
  const catOptions = categories.map((c) => ({ value: c.id, label: c.name }));

  app.innerHTML = `
    <h1>Склад</h1>
    <div class="stats">
      <div class="stat"><b>${summary.positionCount}</b><span>позиций в каталоге</span></div>
      <div class="stat"><b>${byn(summary.totalStockValue)}</b><span>стоимость остатков</span></div>
      <div class="stat"><b>${low.length}</b><span>требуют пополнения</span></div>
    </div>

    <div class="toolbar"><h2>Товары</h2><button type="button" id="add">Добавить товар</button></div>
    <div class="table-wrap"><table>
      <thead><tr><th>Название</th><th>Категория</th><th class="num">Цена</th><th>Остаток</th><th class="num">Минимум</th><th></th></tr></thead>
      <tbody>
        ${
          products
            .map(
              (p) => `
          <tr>
            <td>${esc(p.name)} ${lowIds.has(p.id) ? `<span class="badge warn">пополнить</span>` : ""}</td>
            <td>${esc(names[p.categoryId] || "")}</td>
            <td class="num">${byn(p.price)}</td>
            <td><div class="inline"><input type="number" min="0" value="${p.stockQuantity}" data-stock-input="${p.id}" aria-label="Остаток" /><button class="ghost sm" data-stock="${p.id}" type="button">ОК</button></div></td>
            <td class="num">${p.minStock}</td>
            <td class="act"><button class="ghost sm" data-edit="${p.id}" type="button">Изменить</button><button class="danger sm" data-del="${p.id}" type="button">Удалить</button></td>
          </tr>`
            )
            .join("") || `<tr><td colspan="6" class="muted">Товаров нет.</td></tr>`
        }
      </tbody>
    </table></div>`;

  const fields = (withStock) => [
    { name: "name", label: "Название", required: true },
    { name: "categoryId", label: "Категория", type: "select", options: catOptions, number: true },
    { name: "description", label: "Описание", type: "textarea" },
    { name: "price", label: "Цена, BYN", placeholder: "47.50", required: true },
    ...(withStock ? [{ name: "stockQuantity", label: "Остаток", type: "number", required: true }] : []),
    { name: "minStock", label: "Минимальный остаток", type: "number", required: true },
  ];

  document.getElementById("add").onclick = () =>
    formDialog({
      title: "Новый товар",
      submit: "Создать",
      fields: fields(true),
      values: { minStock: 0, stockQuantity: 0 },
      onSubmit: async (data) => {
        await api("/api/v1/products", { method: "POST", body: data });
        toast("Товар создан");
        route();
      },
    });

  app.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.onclick = () => {
      const p = products.find((x) => String(x.id) === btn.dataset.edit);
      formDialog({
        title: "Изменить товар",
        fields: fields(false),
        values: p,
        onSubmit: async (data) => {
          await api(`/api/v1/products/${p.id}`, { method: "PATCH", body: data });
          toast("Сохранено");
          route();
        },
      });
    };
  });

  app.querySelectorAll("[data-stock]").forEach((btn) => {
    btn.onclick = async () => {
      const input = app.querySelector(`[data-stock-input="${btn.dataset.stock}"]`);
      try {
        await api(`/api/v1/products/${btn.dataset.stock}/stock`, { method: "PATCH", body: { stockQuantity: Number(input.value) } });
        toast("Остаток обновлён");
        route();
      } catch (e) {
        toast(e.message, true);
      }
    };
  });

  app.querySelectorAll("[data-del]").forEach((btn) => {
    btn.onclick = async () => {
      const p = products.find((x) => String(x.id) === btn.dataset.del);
      if (!confirm(`Удалить «${p.name}»?`)) return;
      try {
        await api(`/api/v1/products/${p.id}`, { method: "DELETE" });
        toast("Товар удалён");
        route();
      } catch (e) {
        toast(e.message, true);
      }
    };
  });
}

/* ---------- staff: buyers ---------- */

async function pageUsers() {
  if (!needRole(["OPERATOR", "ADMIN"])) return;
  const users = await api("/api/v1/users");
  app.innerHTML = `
    <h1>Покупатели</h1>
    <div class="table-wrap"><table>
      <thead><tr><th>ФИО</th><th>Email</th><th>Телефон</th></tr></thead>
      <tbody>
        ${
          users
            .map(
              (u) => `
          <tr>
            <td>${esc(u.fullName)}</td>
            <td>${esc(u.email)}</td>
            <td><div class="inline"><input class="wide" value="${esc(u.phone || "")}" placeholder="+375291234567" data-phone-input="${u.id}" aria-label="Телефон" /><button class="ghost sm" data-phone="${u.id}" type="button">Сохранить</button></div></td>
          </tr>`
            )
            .join("") || `<tr><td colspan="3" class="muted">Покупателей пока нет.</td></tr>`
        }
      </tbody>
    </table></div>`;

  app.querySelectorAll("[data-phone]").forEach((btn) => {
    btn.onclick = async () => {
      const input = app.querySelector(`[data-phone-input="${btn.dataset.phone}"]`);
      try {
        await api(`/api/v1/users/${btn.dataset.phone}/phone`, { method: "PATCH", body: { phone: input.value.trim() } });
        toast("Телефон сохранён");
      } catch (e) {
        toast(e.message, true);
      }
    };
  });
}

/* ---------- admin: categories ---------- */

async function pageCategories() {
  if (!needRole(["ADMIN"])) return;
  const categories = await api("/api/v1/categories");
  app.innerHTML = `
    <div class="toolbar" style="margin-top:0"><h1 style="margin:0">Категории</h1><button type="button" id="add">Добавить категорию</button></div>
    <div class="table-wrap"><table>
      <thead><tr><th>Название</th><th>Описание</th><th></th></tr></thead>
      <tbody>
        ${
          categories
            .map(
              (c) => `
          <tr>
            <td>${esc(c.name)}</td>
            <td class="muted">${esc(c.description)}</td>
            <td class="act"><button class="ghost sm" data-edit="${c.id}" type="button">Изменить</button><button class="danger sm" data-del="${c.id}" type="button">Удалить</button></td>
          </tr>`
            )
            .join("") || `<tr><td colspan="3" class="muted">Категорий нет.</td></tr>`
        }
      </tbody>
    </table></div>`;

  const fields = [
    { name: "name", label: "Название", required: true },
    { name: "description", label: "Описание", type: "textarea" },
  ];

  document.getElementById("add").onclick = () =>
    formDialog({
      title: "Новая категория",
      submit: "Создать",
      fields,
      onSubmit: async (data) => {
        await api("/api/v1/categories", { method: "POST", body: data });
        toast("Категория создана");
        route();
      },
    });

  app.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.onclick = () => {
      const c = categories.find((x) => String(x.id) === btn.dataset.edit);
      formDialog({
        title: "Изменить категорию",
        fields,
        values: c,
        onSubmit: async (data) => {
          await api(`/api/v1/categories/${c.id}`, { method: "PATCH", body: data });
          toast("Сохранено");
          route();
        },
      });
    };
  });

  app.querySelectorAll("[data-del]").forEach((btn) => {
    btn.onclick = async () => {
      const c = categories.find((x) => String(x.id) === btn.dataset.del);
      if (!confirm(`Удалить категорию «${c.name}»?`)) return;
      try {
        await api(`/api/v1/categories/${c.id}`, { method: "DELETE" });
        toast("Категория удалена");
        route();
      } catch (e) {
        toast(e.code === "CATEGORY_NOT_EMPTY" ? "В категории есть товары, удалять нельзя" : e.message, true);
      }
    };
  });
}

/* ---------- admin: operators ---------- */

async function pageOperators() {
  if (!needRole(["ADMIN"])) return;
  const operators = await api("/api/v1/operators");
  app.innerHTML = `
    <div class="toolbar" style="margin-top:0"><h1 style="margin:0">Операторы</h1><button type="button" id="add">Добавить оператора</button></div>
    <div class="table-wrap"><table>
      <thead><tr><th>ФИО</th><th>Email</th><th>Статус</th><th></th></tr></thead>
      <tbody>
        ${
          operators
            .map(
              (o) => `
          <tr>
            <td>${esc(o.fullName)}</td>
            <td>${esc(o.email)}</td>
            <td>${o.isBlocked ? `<span class="badge bad">заблокирован</span>` : `<span class="badge">активен</span>`} ${o.emailConfirmed ? "" : `<span class="badge warn">email не подтверждён</span>`}</td>
            <td class="act"><button class="ghost sm" data-edit="${o.id}" type="button">Изменить</button><button class="${o.isBlocked ? "ghost" : "danger"} sm" data-block="${o.id}" data-blocked="${o.isBlocked}" type="button">${o.isBlocked ? "Разблокировать" : "Заблокировать"}</button></td>
          </tr>`
            )
            .join("") || `<tr><td colspan="4" class="muted">Операторов нет.</td></tr>`
        }
      </tbody>
    </table></div>`;

  document.getElementById("add").onclick = () =>
    formDialog({
      title: "Новый оператор",
      submit: "Создать",
      fields: [
        { name: "fullName", label: "ФИО", required: true },
        { name: "email", label: "Email", type: "email", required: true },
        { name: "password", label: "Начальный пароль", type: "password", required: true },
      ],
      onSubmit: async (data) => {
        await api("/api/v1/operators", { method: "POST", body: data });
        toast("Оператор создан");
        route();
      },
    });

  app.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.onclick = () => {
      const o = operators.find((x) => x.id === btn.dataset.edit);
      formDialog({
        title: "Изменить оператора",
        fields: [
          { name: "fullName", label: "ФИО", required: true },
          { name: "email", label: "Email", type: "email", required: true },
        ],
        values: o,
        onSubmit: async (data) => {
          await api(`/api/v1/operators/${o.id}`, { method: "PATCH", body: data });
          toast("Сохранено");
          route();
        },
      });
    };
  });

  app.querySelectorAll("[data-block]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        await api(`/api/v1/operators/${btn.dataset.block}/block`, {
          method: "PATCH",
          body: { isBlocked: btn.dataset.blocked !== "true" },
        });
        route();
      } catch (e) {
        toast(e.message, true);
      }
    };
  });
}

/* ---------- router ---------- */

async function route() {
  const hash = location.hash || "#/";
  const [path, queryString = ""] = hash.split("?");
  const query = new URLSearchParams(queryString);
  renderHeader();
  try {
    if (path === "#/" || path === "") await pageCatalog(query);
    else if (path.startsWith("#/product/")) await pageProduct(path.split("/")[2]);
    else if (path === "#/login") pageLogin(query);
    else if (path === "#/register") pageRegister();
    else if (path === "#/reset") pageReset();
    else if (path === "#/account") await pageAccount();
    else if (path === "#/staff") await pageStaff();
    else if (path === "#/users") await pageUsers();
    else if (path === "#/categories") await pageCategories();
    else if (path === "#/operators") await pageOperators();
    else app.innerHTML = `<h1>Страница не найдена</h1><p><a href="#/">В каталог</a></p>`;
  } catch (e) {
    if (e.status === 401) {
      location.hash = "#/login";
      return;
    }
    app.innerHTML = `<p class="msg err">${esc(e.message)}</p>`;
  }
}

window.addEventListener("hashchange", route);
loadAccount().then(route);
