SET TIME ZONE 'UTC';

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE categories (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(120) COLLATE "C" NOT NULL,
    description text NOT NULL,
    CONSTRAINT categories_id_positive CHECK (id > 0),
    CONSTRAINT categories_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT categories_description_len CHECK (char_length(description) <= 2000),
    CONSTRAINT categories_name_unique UNIQUE (name)
);

CREATE TABLE products (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id integer NOT NULL REFERENCES categories (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    name varchar(160) NOT NULL,
    description text NOT NULL,
    price numeric(12, 2) NOT NULL,
    stock_quantity integer NOT NULL,
    min_stock integer NOT NULL DEFAULT 0,
    created_at date NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT products_id_positive CHECK (id > 0),
    CONSTRAINT products_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT products_description_len CHECK (char_length(description) <= 2000),
    CONSTRAINT products_price_range CHECK (price >= 0.01 AND price <= 9999999999.99),
    CONSTRAINT products_stock_nonnegative CHECK (stock_quantity >= 0),
    CONSTRAINT products_min_stock_nonnegative CHECK (min_stock >= 0)
);

CREATE INDEX products_category_id_idx ON products (category_id);

CREATE TABLE accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email varchar(320) NOT NULL,
    password_hash text NOT NULL,
    full_name varchar(200) NOT NULL,
    role varchar(16) NOT NULL,
    email_confirmed boolean NOT NULL DEFAULT false,
    is_logged_in boolean NOT NULL DEFAULT false,
    is_blocked boolean NOT NULL DEFAULT false,
    phone varchar(20),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT accounts_email_unique UNIQUE (email),
    CONSTRAINT accounts_email_normalized CHECK (email <> '' AND email = lower(email) AND email = btrim(email)),
    CONSTRAINT accounts_full_name_not_blank CHECK (length(btrim(full_name)) > 0),
    CONSTRAINT accounts_role_allowed CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')),
    CONSTRAINT accounts_phone_format CHECK (phone IS NULL OR (role = 'USER' AND phone ~ '^\+[1-9][0-9]{7,14}$')),
    CONSTRAINT accounts_login_requires_access CHECK (NOT is_logged_in OR (email_confirmed AND NOT is_blocked))
);

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS trigger AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER accounts_set_updated_at
BEFORE UPDATE ON accounts
FOR EACH ROW
EXECUTE FUNCTION set_updated_at();

INSERT INTO categories (id, name, description) OVERRIDING SYSTEM VALUE VALUES
    (1, 'Гантели', 'Инвентарь для силовых тренировок'),
    (2, 'Диски', 'Диски для штанг'),
    (3, 'Скамьи', 'Скамьи для тренировок');

SELECT setval(pg_get_serial_sequence('categories', 'id'), (SELECT MAX(id) FROM categories), true);

INSERT INTO products (id, category_id, name, description, price, stock_quantity, min_stock, created_at)
OVERRIDING SYSTEM VALUE VALUES
    (101, 1, 'Гантель 5 кг', 'Обрезиненная', 35.50, 12, 5, DATE '2026-12-10'),
    (102, 1, 'Гантель 10 кг', 'Обрезиненная', 58.90, 2, 4, DATE '2026-12-10'),
    (103, 2, 'Диск 10 кг', 'Посадочный диаметр 50 мм', 49.00, 0, 3, DATE '2026-12-11');

SELECT setval(pg_get_serial_sequence('products', 'id'), (SELECT MAX(id) FROM products), true);
