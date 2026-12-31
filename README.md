# Inventra AI

**Smart Inventory Management & Business Analytics Platform**  
A Flask-based academic portfolio project combining a small demo storefront, inventory administration, sales analytics, and a baseline demand forecast.

## Features

- Customer registration and login
- Product catalogue, search, shopping cart, and demo checkout
- Admin dashboard with revenue, order, product, and low-stock metrics
- Product CRUD (create, update, delete)
- Order list and status updates
- Sales analytics by product and category
- Seven-day baseline demand forecast using scikit-learn Linear Regression
- SQLite database created automatically with sample products

## Tech stack

- Python, Flask, Jinja templates
- SQLite for zero-configuration local demo
- NumPy and scikit-learn for baseline forecasting
- HTML, CSS, JavaScript

> MySQL migration: the current runnable starter uses SQLite to make setup immediate. For the college deployment, migrate the database layer to MySQL and configure credentials through environment variables. Do not describe the current version as MySQL-backed until that migration is complete.

## Run locally

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start the app
python app.py
```

Open `http://127.0.0.1:5000`.

## Demo admin login

- Email: `admin@inventra.local`
- Password: `Inventra@123`

Change the password and `SECRET_KEY` before deploying. This demo is not production-hardened.

## Suggested demo flow

1. Sign in as admin.
2. Open Products and add or edit inventory.
3. Log out and create a customer account.
4. Browse products, add items to cart, and place a demo order.
5. Sign in as admin again and review Orders, Analytics, and Forecast.

## Important limitations / next improvements

- Checkout is a demo flow; no real payment gateway is connected.
- Forecast is a baseline daily-units linear regression, not a validated product-level demand model. It needs more data and evaluation before operational use.
- Add CSRF protection, rate limiting, stronger admin setup, pagination, audit logging, and production-grade database migrations before public deployment.
- Configure a real MySQL database for the final college version.
