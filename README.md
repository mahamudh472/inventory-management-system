# StockPilot — Inventory Management System

A complete, web-based, multi-warehouse inventory management system built with **Django 6**, **Django REST Framework**, and **Bootstrap 5**. It combines a polished staff workspace, printable customer sales memos, a fully documented REST API, and an immutable stock ledger.

![StockPilot dashboard](docs/screenshots/dashboard.png)

## Highlights

**Inventory operations**
- Product catalogue with SKU, barcode, category, supplier, unit, measure type (pieces or weight), cost/selling price, reorder level and active flag.
- Stock balances per warehouse with multi-location support.
- Immutable stock ledger for **stock in**, **stock out**, and **stock-take adjustments**.
- Atomic stock updates: outbound movements are rejected when stock is insufficient.
- Low-stock and out-of-stock detection with suggested order quantities.
- CSV export of the full movement ledger.
- Customer sales memos with a type-ahead product picker, multiple product lines, per-line measure type and pricing, automatic `MEMO-YYYY-####` numbering, printable invoices, and atomic stock-out on save.

**Dashboard & reporting**
- KPI cards for stock value, units on hand, active products and reorder alerts.
- 7-day movement chart and value-by-category doughnut chart.
- Recent activity and a reorder-alert feed.
- Cost and retail valuation by category and warehouse, 30-day movement summary, and top products by value.
- Print-friendly report view.

**REST API**
- Full CRUD for products, categories, suppliers and warehouses.
- Read-only stock levels; create-only movements (the audit trail cannot be edited).
- Custom `adjust-stock` and `low-stock` product actions.
- Dashboard and valuation analytics endpoints.
- Token or session authentication, staff-only writes, filtering, search, ordering and pagination.
- OpenAPI 3 schema with **Swagger UI** and **ReDoc**.

**Workspace & security**
- Staff-only server-rendered workspace; Django admin for superusers.
- Responsive layout with a mobile sidebar and dashboard.
- Delete protection for records referenced by stock or history.
- Environment-driven configuration, SQLite by default, PostgreSQL-ready.
- Docker image, Docker Compose, health check, demo seed command and 88 tests.

<details>
<summary>More screenshots</summary>

| Products | Reports |
| --- | --- |
| ![Products](docs/screenshots/products.png) | ![Reports](docs/screenshots/reports.png) |

| Memos | New memo |
| --- | --- |
| ![Memos](docs/screenshots/memos.png) | ![New memo](docs/screenshots/memo-form.png) |

![Memo detail](docs/screenshots/memo-detail.png)

![Login](docs/screenshots/login.png)

</details>

---

## Tech stack

| Layer | Choice |
| --- | --- |
| Backend | Django 6.0, Python 3.12+ |
| API | Django REST Framework 3.18 |
| Filtering | django-filter |
| API docs | drf-spectacular (OpenAPI 3, Swagger UI, ReDoc) |
| Frontend | Django templates, Bootstrap 5, Bootstrap Icons, Chart.js |
| Auth | Django sessions, DRF token authentication |
| Static files | WhiteNoise |
| Database | SQLite (default) / PostgreSQL |
| Deployment | Gunicorn, Docker, Docker Compose |

---

## Quick start

### Requirements

- Python **3.12+** (3.12, 3.13 or 3.14)
- pip (or [uv](https://docs.astral.sh/uv/))

### 1. Install

```bash
cd inventory-system

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
```

Or with `uv`:

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
```

### 2. Migrate and seed demo data

```bash
python manage.py migrate
python manage.py seed_demo
```

The seed command creates:

- 6 categories, 3 suppliers and 3 warehouses
- 20 realistic products across 7 days of movements
- A staff/superuser account: **`admin` / `admin12345`**
- Examples of healthy stock, low stock and out-of-stock items

> Change the demo password immediately if you expose the instance publicly.

### 3. Run

```bash
python manage.py runserver
```

| URL | Purpose |
| --- | --- |
| <http://localhost:8000/> | Staff workspace (redirects to login) |
| <http://localhost:8000/memos/> | Sales memos |
| <http://localhost:8000/memos/add/> | Create a memo |
| <http://localhost:8000/api/docs/> | Swagger UI |
| <http://localhost:8000/api/redoc/> | ReDoc |
| <http://localhost:8000/api/schema/> | OpenAPI 3 schema |
| <http://localhost:8000/admin/> | Django admin |

---

## Docker

A turnkey image is included. It runs migrations, collects static files, seeds demo data on first start (when `SEED_DEMO=1`) and serves the app with Gunicorn:

```bash
docker compose up --build
```

Open <http://localhost:8000/> and sign in with `admin` / `admin12345`.

Data is stored in the `stockpilot_data` volume. To use a custom secret or disable demo seeding:

```bash
DJANGO_SECRET_KEY="$(openssl rand -hex 32)" SEED_DEMO=0 docker compose up --build
```

For a PostgreSQL deployment, set `DB_ENGINE=postgres` and the `DB_*` variables, and provide a PostgreSQL service. `psycopg` is already in `requirements.txt`.

---

## Configuration

Settings are read from environment variables (and an optional `.env` file).

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev key | **Set a strong random value in production.** |
| `DJANGO_DEBUG` | `True` | Use `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma-separated hostnames. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Comma-separated origins for proxied HTTPS deployments. |
| `DJANGO_TIME_ZONE` | `UTC` | Display timezone. |
| `DJANGO_LOG_LEVEL` | `INFO` | Root logger level. |
| `DJANGO_SECURE_SSL_REDIRECT` | `True` when `DEBUG=False` | Redirect HTTP to HTTPS (disable when not behind TLS). |
| `DJANGO_SESSION_COOKIE_SECURE` | `True` when `DEBUG=False` | Secure-only session cookie. |
| `DJANGO_CSRF_COOKIE_SECURE` | `True` when `DEBUG=False` | Secure-only CSRF cookie. |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` when `DEBUG=False` | HSTS max-age; `0` disables HSTS. |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `True` when `DEBUG=False` | Add subdomains to HSTS. |
| `DJANGO_SECURE_HSTS_PRELOAD` | `False` | Opt in to the HSTS preload list. |
| `DB_ENGINE` | `sqlite` | `sqlite` or `postgres`. |
| `DB_NAME` | `db.sqlite3` | SQLite filename or PostgreSQL database. |
| `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | — | PostgreSQL connection details. |
| `CORS_ALLOW_ALL_ORIGINS` | `True` when `DEBUG` | Allow any SPA origin (development only). |
| `CORS_ALLOWED_ORIGINS` | empty | Explicit allowed origins. |
| `DEMO_ADMIN_PASSWORD` | `admin12345` | Password used only when `seed_demo` creates the admin. |
| `SEED_DEMO` | `0` | Docker only: run `seed_demo` on container start. |

---

## How stock works

Stock is never edited directly in the web UI or API. Every change goes through `inventory.services.record_stock_movement()` inside a database transaction:

1. The product/warehouse balance row is locked with `select_for_update()`.
2. The resulting balance is computed:
   - **Stock in** — `previous + quantity`
   - **Stock out** — `previous - quantity`; rejected if `quantity > previous`
   - **Adjustment** — balance is set to the **counted** quantity entered after a stock take
3. The balance is saved and an immutable `StockMovement` row records:
   - the quantity, unit cost and value
   - the **previous** and **resulting** balances
   - reference, note, timestamp and the user responsible

This gives a complete audit trail and keeps the ledger and on-hand balances consistent. Movement rows cannot be updated or deleted through the API, the web UI, or Django admin.

### Sales memos

Memos use the same single write path. Saving a memo with *N* product lines creates *N* `OUT` movements inside one transaction, all referencing the memo number:

- The memo form starts with customer details, then a type-ahead product picker: type a name or SKU, then pick a suggestion. Quantity, measure, unit price and line total update live.
- Each product carries a **measure type** — `Pieces` or `Weight` — which is pre-selected on the line and can be overridden for that memo. Quantities are whole numbers and stock is always deducted in the product's stock unit.
- If any line lacks stock in the chosen warehouse, the memo and every movement are rolled back.
- Prices default to the product retail price and can be adjusted per line; totals are stored on the memo for a historical record.
- Memo numbers follow `MEMO-YYYY-####` and are assigned automatically.
- A memo cannot be edited or deleted after saving, just like the movement ledger. Create a corrective `IN` movement if stock needs to be returned.

The memo model already stores `discount_amount` (and the service supports it); the customer-facing form currently exposes the subtotal and total only, so discount UI can be added without a migration.

A product's reorder level applies to its **total on-hand quantity across all warehouses**. Low-stock alerts use `total <= reorder_level`; out-of-stock is `total == 0`.

Deletion rules:

- Products/categories/warehouses referenced by stock, movements or memos cannot be deleted (`PROTECT`) — deactivate them instead.
- Suppliers can be deleted; their products remain with no supplier (`SET_NULL`).

---

## REST API

### Authentication

API reads require authentication; writes require **staff** status.

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin12345"}' \
  | jq -r .token)

curl -H "Authorization: Token $TOKEN" \
  "http://localhost:8000/api/products/?low_stock=true"
```

Browsable API sessions work as well. The token endpoint is public, and `/api/health/` is public for monitoring.

### Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/api/auth/token/` | Exchange username/password for a token |
| `GET` | `/api/auth/me/` | Current user |
| `GET` | `/api/health/` | Liveness probe |
| `GET/POST` | `/api/categories/` | List / create categories |
| `GET/PUT/PATCH/DELETE` | `/api/categories/{id}/` | Category detail |
| `GET/POST` | `/api/suppliers/` | List / create suppliers |
| `GET/PUT/PATCH/DELETE` | `/api/suppliers/{id}/` | Supplier detail |
| `GET/POST` | `/api/warehouses/` | List / create warehouses |
| `GET/PUT/PATCH/DELETE` | `/api/warehouses/{id}/` | Warehouse detail |
| `GET/POST` | `/api/products/` | List / create products |
| `GET/PUT/PATCH/DELETE` | `/api/products/{id}/` | Product detail (includes stock levels) |
| `POST` | `/api/products/{id}/adjust-stock/` | Record in/out/adjustment for a product |
| `GET` | `/api/products/low-stock/` | Products at/below reorder level |
| `GET` | `/api/stock-levels/` | Per-warehouse balances |
| `GET/POST` | `/api/movements/` | Read the ledger / create a movement |
| `GET` | `/api/movements/{id}/` | Movement detail |
| `GET` | `/api/analytics/dashboard/` | Dashboard KPIs, charts, alerts |
| `GET` | `/api/analytics/valuation/` | Valuation by category and warehouse |

Movements are immutable: `PATCH`, `PUT` and `DELETE` return `405 Method Not Allowed`.

Sales memos are currently created in the staff workspace only. Their API endpoints can be added on top of `inventory.services.record_memo()` without duplicating stock logic.

### Example: create a movement

```bash
curl -X POST http://localhost:8000/api/movements/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "product": 1,
    "warehouse": 1,
    "movement_type": "IN",
    "quantity": 25,
    "unit_cost": "12.50",
    "reference": "PO-2026-0042",
    "note": "Weekly replenishment"
  }'
```

Movement types are `IN`, `OUT` and `ADJ`. For `ADJ`, `quantity` is the counted on-hand balance (it may be `0`).

### Example: stock-take adjustment

```bash
curl -X POST http://localhost:8000/api/products/1/adjust-stock/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"warehouse": 1, "movement_type": "ADJ", "quantity": 14, "note": "Cycle count"}'
```

### Filtering and pagination

Products support `category`, `supplier`, `is_active`, `low_stock`, `out_of_stock`, `min_price`, `max_price`, plus `search` (name/SKU/barcode/description) and `ordering`. Movements support `product`, `warehouse`, `movement_type`, `date_from`, `date_to`, `created_by`, `search` and `ordering`. Stock levels support `product`, `warehouse` and `in_stock`.

All list endpoints are paginated (`page`, `page_size`; default 20, maximum 100).

---

## Project layout

```
inventory-system/
├── config/                 # Django project settings and root URLs
├── inventory/
│   ├── models.py           # Category, Supplier, Warehouse, Product, StockLevel, StockMovement, Memo, MemoItem
│   ├── services.py         # Atomic stock-movement and memo services (single write path)
│   ├── analytics.py        # Dashboard/report aggregations
│   ├── forms.py            # Web UI forms and the memo line formset
│   ├── views.py            # Server-rendered web views
│   ├── api_views.py        # DRF viewsets and API endpoints
│   ├── serializers.py      # API serializers and validation
│   ├── filters.py          # API filtering
│   ├── permissions.py      # Staff-or-read-only permission
│   ├── admin.py            # Admin configuration (ledger and memos are read-only)
│   ├── templates/inventory # Bootstrap templates (products, movements, memos…)
│   ├── templatetags/       # Money, pagination and query-string helpers
│   ├── management/commands # seed_demo
│   └── tests/              # Service, API and web tests (incl. test_memos.py)
├── static/                 # App CSS and JavaScript
├── docs/screenshots/       # README images
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── docker-entrypoint.sh
├── Makefile
└── .env.example
```

---

## Testing

```bash
python manage.py test
```

The suite covers:

- stock-in/out/adjustment arithmetic and audit fields
- insufficient stock and invalid quantities
- per-warehouse balances and low-stock analytics
- authentication, token login, permissions and pagination
- movement creation, adjustment actions and immutability
- protected deletes
- every main web page, product/movement forms, CSV export and validation
- dashboard and valuation endpoints
- memo numbering, totals, per-line stock deduction, multi-line rollback and discount limits
- memo create/list/detail pages, duplicate-line validation, measure-type defaults and overrides, search and staff access

Validate the generated OpenAPI schema:

```bash
python manage.py spectacular --file schema.yml --validate
```

### Demo data

```bash
python manage.py seed_demo           # idempotent; skips if products exist
python manage.py seed_demo --reset   # rebuilds demo inventory data (users kept)
```

---

## Deployment checklist

- [ ] Set a long random `DJANGO_SECRET_KEY`.
- [ ] Set `DJANGO_DEBUG=False`.
- [ ] Set `DJANGO_ALLOWED_HOSTS` and, behind HTTPS, `DJANGO_CSRF_TRUSTED_ORIGINS`.
- [ ] Use PostgreSQL (`DB_ENGINE=postgres`) for production workloads.
- [ ] Run `python manage.py collectstatic --noinput`.
- [ ] Serve with Gunicorn (or the provided Docker image) behind a TLS-terminating reverse proxy.
- [ ] Do **not** run `seed_demo` on a production database; create a real superuser with `createsuperuser`.
- [ ] Change the demo admin password, or remove the account.
- [ ] Restrict CORS to your actual frontend origins.
- [ ] Terminate TLS and keep the secure-cookie/HSTS defaults (or set the `DJANGO_SECURE_*` variables for your topology).
- [ ] Confirm `python manage.py check --deploy` shows no unexpected warnings (HSTS preload is opt-in and reported until enabled).
- [ ] Back up the database and the movement ledger regularly.

---

## Scope and extension points

The system deliberately focuses on inventory control and lightweight sales memos rather than full purchasing/sales workflows. Natural next steps:

- Purchase orders and goods-receipt documents that generate `IN` movements.
- Memo discounts and taxes in the UI (the totals model already supports a discount).
- Memo cancellation with an automatically linked reversing `IN` movement.
- Warehouse-to-warehouse transfers (currently modelled as an outbound + inbound pair; a dedicated two-sided transfer service would keep them linked).
- Barcode scanning in the movement form (the `barcode` field and search are ready).
- Per-warehouse reorder levels, batch/lot tracking, expiry dates and serial numbers.
- Email/webhook notifications when products cross their reorder level.
- Multi-currency support (the UI currently formats amounts as USD).

All of these can be layered on the existing movement service without changing the ledger model.
