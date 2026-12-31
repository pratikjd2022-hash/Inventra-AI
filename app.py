import os
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, session, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key-before-deployment")
DB_PATH = os.getenv("DATABASE_PATH", "inventra.db")

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'customer',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT DEFAULT '',
        price REAL NOT NULL CHECK(price >= 0),
        stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
        reorder_level INTEGER NOT NULL DEFAULT 5,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        customer_name TEXT NOT NULL,
        customer_email TEXT NOT NULL,
        total REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'Placed',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        product_id INTEGER,
        product_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        FOREIGN KEY(order_id) REFERENCES orders(id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    );
    """)
    admin = db.execute("SELECT id FROM users WHERE email=?", ("admin@inventra.local",)).fetchone()
    if not admin:
        db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                   ("Inventra Admin", "admin@inventra.local",
                    generate_password_hash("Inventra@123"), "admin"))
    count = db.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"]
    if count == 0:
        sample = [
            ("Wireless Mouse", "Electronics", "Ergonomic wireless mouse", 799, 18, 8),
            ("Mechanical Keyboard", "Electronics", "Compact mechanical keyboard", 2499, 7, 8),
            ("USB-C Hub", "Accessories", "7-in-1 USB-C hub", 1899, 4, 6),
            ("Laptop Stand", "Accessories", "Adjustable aluminium stand", 1299, 22, 6),
            ("Notebook Set", "Stationery", "Pack of three notebooks", 249, 3, 10),
            ("Desk Lamp", "Home", "LED desk lamp", 999, 11, 5),
        ]
        db.executemany("INSERT INTO products(name,category,description,price,stock,reorder_level) VALUES(?,?,?,?,?,?)", sample)
    db.commit()

@app.before_request
def ensure_db():
    init_db()

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

@app.context_processor
def inject_user():
    return {"current_user": current_user()}

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

@app.route("/")
def home():
    db = get_db()
    products = db.execute("SELECT * FROM products ORDER BY id DESC LIMIT 6").fetchall()
    return render_template("home.html", products=products)

@app.route("/shop")
def shop():
    q = request.args.get("q", "").strip()
    db = get_db()
    products = db.execute("""SELECT * FROM products
        WHERE name LIKE ? OR category LIKE ? ORDER BY name""",
        (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("shop.html", products=products, q=q)

@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    product = get_db().execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("shop"))
    if product["stock"] < 1:
        flash("This item is currently out of stock.", "warning")
        return redirect(url_for("shop"))
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = min(int(cart.get(key, 0)) + 1, product["stock"])
    session["cart"] = cart
    flash(f'{product["name"]} added to your cart.', "success")
    return redirect(request.referrer or url_for("shop"))

@app.route("/cart")
def cart():
    db = get_db()
    cart_data = []
    total = 0
    cart_items = session.get("cart", {})
    for pid, qty in cart_items.items():
        product = db.execute("SELECT * FROM products WHERE id=?", (int(pid),)).fetchone()
        if product:
            quantity = min(int(qty), product["stock"])
            subtotal = product["price"] * quantity
            cart_data.append({"product": product, "quantity": quantity, "subtotal": subtotal})
            total += subtotal
    return render_template("cart.html", cart_items=cart_data, total=total)

@app.route("/cart/update", methods=["POST"])
def update_cart():
    cart_data = session.get("cart", {})
    for pid, qty in request.form.items():
        try:
            product = get_db().execute("SELECT stock FROM products WHERE id=?", (int(pid),)).fetchone()
            if product:
                amount = max(0, min(int(qty), product["stock"]))
                if amount:
                    cart_data[pid] = amount
                else:
                    cart_data.pop(pid, None)
        except ValueError:
            pass
    session["cart"] = cart_data
    flash("Cart updated.", "success")
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        cart_data = session.get("cart", {})
        if not name or not email or not cart_data:
            flash("Enter your details and add at least one product.", "warning")
            return redirect(url_for("checkout"))
        db = get_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            items, total = [], 0
            for pid, qty in cart_data.items():
                product = db.execute("SELECT * FROM products WHERE id=?", (int(pid),)).fetchone()
                quantity = int(qty)
                if not product or product["stock"] < quantity:
                    raise ValueError("Stock changed. Please review your cart.")
                subtotal = product["price"] * quantity
                total += subtotal
                items.append((product, quantity))
            user = current_user()
            cur = db.execute("INSERT INTO orders(user_id,customer_name,customer_email,total) VALUES(?,?,?,?)",
                             (user["id"] if user else None, name, email, total))
            order_id = cur.lastrowid
            for product, quantity in items:
                db.execute("INSERT INTO order_items(order_id,product_id,product_name,quantity,unit_price) VALUES(?,?,?,?,?)",
                           (order_id, product["id"], product["name"], quantity, product["price"]))
                db.execute("UPDATE products SET stock=stock-? WHERE id=?", (quantity, product["id"]))
            db.commit()
        except (ValueError, Exception) as exc:
            db.rollback()
            flash(str(exc) or "Could not place the order.", "danger")
            return redirect(url_for("cart"))
        session["cart"] = {}
        return render_template("order_success.html", order_id=order_id, total=total)
    return render_template("checkout.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter all details. Password must be at least 8 characters.", "warning")
            return redirect(url_for("register"))
        try:
            db = get_db()
            cur = db.execute("INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
                             (name, email, generate_password_hash(password)))
            db.commit()
            session["user_id"] = cur.lastrowid
            flash("Account created successfully.", "success")
            return redirect(url_for("shop"))
        except sqlite3.IntegrityError:
            flash("An account with that email already exists.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            flash("Welcome back.", "success")
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "shop"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    stats = {
        "products": db.execute("SELECT COUNT(*) n FROM products").fetchone()["n"],
        "orders": db.execute("SELECT COUNT(*) n FROM orders").fetchone()["n"],
        "revenue": db.execute("SELECT COALESCE(SUM(total),0) n FROM orders").fetchone()["n"],
        "low_stock": db.execute("SELECT COUNT(*) n FROM products WHERE stock <= reorder_level").fetchone()["n"],
    }
    recent = db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 7").fetchall()
    low = db.execute("SELECT * FROM products WHERE stock <= reorder_level ORDER BY stock ASC").fetchall()
    monthly = db.execute("""SELECT substr(created_at,1,7) month, SUM(total) revenue
        FROM orders GROUP BY substr(created_at,1,7) ORDER BY month DESC LIMIT 6""").fetchall()
    return render_template("admin.html", stats=stats, recent=recent, low=low, monthly=list(reversed(monthly)))

@app.route("/admin/products")
@admin_required
def admin_products():
    products = get_db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("admin_products.html", products=products)

@app.route("/admin/products/add", methods=["POST"])
@admin_required
def add_product():
    try:
        name = request.form["name"].strip()
        category = request.form["category"].strip()
        price = float(request.form["price"])
        stock = int(request.form["stock"])
        reorder = int(request.form["reorder_level"])
        if not name or not category or price < 0 or stock < 0 or reorder < 0:
            raise ValueError()
        db = get_db()
        db.execute("INSERT INTO products(name,category,description,price,stock,reorder_level) VALUES(?,?,?,?,?,?)",
                   (name, category, request.form.get("description","").strip(), price, stock, reorder))
        db.commit()
        flash("Product added.", "success")
    except (ValueError, KeyError):
        flash("Please enter valid product details.", "danger")
    return redirect(url_for("admin_products"))

@app.route("/admin/products/<int:pid>/edit", methods=["POST"])
@admin_required
def edit_product(pid):
    try:
        db = get_db()
        db.execute("""UPDATE products SET name=?,category=?,description=?,price=?,stock=?,reorder_level=?
                      WHERE id=?""",
                   (request.form["name"].strip(), request.form["category"].strip(),
                    request.form.get("description","").strip(), float(request.form["price"]),
                    int(request.form["stock"]), int(request.form["reorder_level"]), pid))
        db.commit()
        flash("Product updated.", "success")
    except (ValueError, KeyError):
        flash("Invalid product details.", "danger")
    return redirect(url_for("admin_products"))

@app.route("/admin/products/<int:pid>/delete", methods=["POST"])
@admin_required
def delete_product(pid):
    db = get_db()
    db.execute("DELETE FROM products WHERE id=?", (pid,))
    db.commit()
    flash("Product deleted.", "success")
    return redirect(url_for("admin_products"))

@app.route("/admin/orders")
@admin_required
def admin_orders():
    orders = get_db().execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    return render_template("admin_orders.html", orders=orders)

@app.route("/admin/orders/<int:oid>/status", methods=["POST"])
@admin_required
def update_order_status(oid):
    status = request.form.get("status")
    if status in {"Placed", "Processing", "Shipped", "Delivered", "Cancelled"}:
        db = get_db()
        db.execute("UPDATE orders SET status=? WHERE id=?", (status, oid))
        db.commit()
        flash("Order status updated.", "success")
    return redirect(url_for("admin_orders"))

@app.route("/admin/analytics")
@admin_required
def analytics():
    db = get_db()
    top = db.execute("""SELECT product_name, SUM(quantity) units, SUM(quantity*unit_price) revenue
        FROM order_items GROUP BY product_name ORDER BY revenue DESC LIMIT 8""").fetchall()
    category = db.execute("""SELECT p.category, SUM(oi.quantity*oi.unit_price) revenue
        FROM order_items oi LEFT JOIN products p ON p.id=oi.product_id
        GROUP BY p.category ORDER BY revenue DESC""").fetchall()
    daily = db.execute("""SELECT substr(created_at,1,10) day, SUM(total) revenue
        FROM orders GROUP BY substr(created_at,1,10) ORDER BY day DESC LIMIT 14""").fetchall()
    return render_template("analytics.html", top=top, category=category, daily=list(reversed(daily)))

@app.route("/admin/forecast")
@admin_required
def forecast():
    db = get_db()
    rows = db.execute("""SELECT substr(o.created_at,1,10) day, SUM(oi.quantity) units
        FROM orders o JOIN order_items oi ON oi.order_id=o.id
        GROUP BY substr(o.created_at,1,10) ORDER BY day""").fetchall()
    history = [{"day": r["day"], "units": r["units"]} for r in rows]
    prediction = []
    model_note = "Add more order history to improve the forecast."
    if len(history) >= 3:
        try:
            import numpy as np
            from sklearn.linear_model import LinearRegression
            x = np.arange(len(history)).reshape(-1,1)
            y = np.array([r["units"] for r in history])
            model = LinearRegression().fit(x, y)
            future_x = np.arange(len(history), len(history)+7).reshape(-1,1)
            values = model.predict(future_x)
            for i, val in enumerate(values, 1):
                prediction.append({"day": (datetime.now().date()+timedelta(days=i)).isoformat(),
                                   "units": max(0, round(float(val), 1))})
            model_note = "Baseline linear-regression forecast trained on daily units from your recorded orders. This is a small-data planning estimate, not a guaranteed prediction."
        except Exception:
            model_note = "Forecast library unavailable. Install scikit-learn and numpy, then restart the app."
    return render_template("forecast.html", history=history[-14:], prediction=prediction, model_note=model_note)

@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404

if __name__ == "__main__":
    app.run(debug=True)
