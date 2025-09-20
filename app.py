import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user,
)
from werkzeug.security import generate_password_hash, check_password_hash

# --- App setup ---
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "quickbite-secret-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///quickbite.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

# --- Models ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True)
    password_hash = db.Column(db.String(128))
    role = db.Column(db.String(20), default="customer")  # 'customer' or 'owner'
    name = db.Column(db.String(120))
    address = db.Column(db.String(200))
    phone = db.Column(db.String(30))

    restaurants = db.relationship("Restaurant", backref="owner", lazy=True)
    orders = db.relationship("Order", backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Restaurant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    cuisine = db.Column(db.String(80))
    address = db.Column(db.String(200))
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    menu_items = db.relationship("MenuItem", backref="restaurant", lazy=True)
    orders = db.relationship("Order", backref="restaurant", lazy=True)

class MenuItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    price = db.Column(db.Float, nullable=False)
    available = db.Column(db.Boolean, default=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurant.id"), nullable=False)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    restaurant_id = db.Column(db.Integer, db.ForeignKey("restaurant.id"), nullable=False)
    status = db.Column(db.String(50), default="Pending")  # Pending, Confirmed, Out for Delivery, Delivered, Cancelled
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    items = db.relationship("OrderItem", backref="order", lazy=True)

class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    menu_item_id = db.Column(db.Integer)  # store reference but keep copy of name/price below
    name = db.Column(db.String(140))
    price = db.Column(db.Float)
    quantity = db.Column(db.Integer, default=1)

# --- Login loader ---
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Routes ---

@app.route("/")
def index():
    q = request.args.get("q", "")
    cuisine = request.args.get("cuisine", "")
    query = Restaurant.query
    if q:
        query = query.filter(Restaurant.name.ilike(f"%{q}%"))
    if cuisine:
        query = query.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    restaurants = query.all()
    return render_template("index.html", restaurants=restaurants)

# User: register/login/logout/profile
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]
        role = request.form["role"]
        if User.query.filter((User.username == username) | (User.email == email)).first():
            flash("Username or email already exists", "danger")
            return redirect(url_for("register"))
        u = User(username=username, email=email, role=role)
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        flash("Registration successful — please login", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash(f"Welcome {user.username}", "success")
            return redirect(url_for("index"))
        flash("Invalid username/password", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out", "info")
    return redirect(url_for("index"))

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        current_user.name = request.form.get("name")
        current_user.address = request.form.get("address")
        current_user.phone = request.form.get("phone")
        db.session.commit()
        flash("Profile updated", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html")

# Restaurant: add/view
@app.route("/restaurant/add", methods=["GET", "POST"])
@login_required
def add_restaurant():
    if current_user.role != "owner":
        flash("Only restaurant owners can add restaurants", "warning")
        return redirect(url_for("index"))
    if request.method == "POST":
        name = request.form["name"].strip()
        cuisine = request.form.get("cuisine")
        address = request.form.get("address")
        r = Restaurant(name=name, cuisine=cuisine, address=address, owner_id=current_user.id)
        db.session.add(r)
        db.session.commit()
        flash("Restaurant added successfully", "success")
        return redirect(url_for("index"))
    return render_template("add_restaurant.html")

@app.route("/restaurant/<int:rest_id>")
def restaurant_detail(rest_id):
    r = Restaurant.query.get_or_404(rest_id)
    return render_template("restaurant_detail.html", restaurant=r)

@app.route("/restaurant/<int:rest_id>/add_item", methods=["GET", "POST"])
@login_required
def add_menu_item(rest_id):
    r = Restaurant.query.get_or_404(rest_id)
    if r.owner_id != current_user.id:
        flash("Not authorized", "danger")
        return redirect(url_for("restaurant_detail", rest_id=rest_id))
    if request.method == "POST":
        name = request.form["name"].strip()
        price = float(request.form["price"])
        item = MenuItem(name=name, price=price, available=True, restaurant_id=rest_id)
        db.session.add(item)
        db.session.commit()
        flash("Menu item added", "success")
        return redirect(url_for("restaurant_detail", rest_id=rest_id))
    return render_template("add_menu_item.html", restaurant=r)

@app.route("/menu_item/<int:item_id>/toggle")
@login_required
def toggle_menu_item(item_id):
    item = MenuItem.query.get_or_404(item_id)
    if item.restaurant.owner_id != current_user.id:
        flash("Not authorized", "danger")
        return redirect(url_for("restaurant_detail", rest_id=item.restaurant_id))
    item.available = not item.available
    db.session.commit()
    flash("Item availability updated", "info")
    return redirect(url_for("restaurant_detail", rest_id=item.restaurant_id))

# Orders: create, view, cancel, owner update
@app.route("/order/create/<int:rest_id>", methods=["GET", "POST"])
@login_required
def create_order(rest_id):
    r = Restaurant.query.get_or_404(rest_id)
    items = r.menu_items
    if request.method == "POST":
        # collect quantities from form (qty_<item.id>)
        selections = []
        for item in items:
            qty = int(request.form.get(f"qty_{item.id}", 0) or 0)
            if qty > 0 and item.available:
                selections.append((item, qty))
        if not selections:
            flash("Select at least one menu item (with qty > 0).", "warning")
            return redirect(url_for("create_order", rest_id=rest_id))
        order = Order(user_id=current_user.id, restaurant_id=rest_id, status="Pending")
        db.session.add(order)
        db.session.commit()  # create order to get id
        for item, qty in selections:
            oi = OrderItem(
                order_id=order.id,
                menu_item_id=item.id,
                name=item.name,
                price=item.price,
                quantity=qty,
            )
            db.session.add(oi)
        db.session.commit()
        flash("Order created successfully", "success")
        return redirect(url_for("my_orders"))
    return render_template("create_order.html", restaurant=r, items=items)

@app.route("/my_orders")
@login_required
def my_orders():
    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    return render_template("my_orders.html", orders=orders)

@app.route("/order/<int:order_id>/cancel")
@login_required
def cancel_order(order_id):
    o = Order.query.get_or_404(order_id)
    if o.user_id != current_user.id:
        flash("Not authorized", "danger")
        return redirect(url_for("my_orders"))
    if o.status != "Pending":
        flash("Only pending orders can be cancelled", "warning")
        return redirect(url_for("my_orders"))
    o.status = "Cancelled"
    db.session.commit()
    flash("Order cancelled", "info")
    return redirect(url_for("my_orders"))

@app.route("/owner/orders", methods=["GET", "POST"])
@login_required
def owner_orders():
    if current_user.role != "owner":
        flash("Only owners can view this page", "warning")
        return redirect(url_for("index"))
    # all restaurants owned by this user
    rest_ids = [r.id for r in current_user.restaurants]
    orders = Order.query.filter(Order.restaurant_id.in_(rest_ids)).order_by(Order.created_at.desc()).all()
    return render_template("owner_orders.html", orders=orders)

@app.route("/order/<int:order_id>/update_status", methods=["POST"])
@login_required
def update_order_status(order_id):
    o = Order.query.get_or_404(order_id)
    # ensure current user owns the restaurant for this order
    if o.restaurant.owner_id != current_user.id:
        flash("Not authorized", "danger")
        return redirect(url_for("owner_orders"))
    new_status = request.form.get("status")
    if new_status:
        o.status = new_status
        db.session.commit()
        flash("Order status updated", "success")
    return redirect(url_for("owner_orders"))

# --- Create DB if not exists ---
@app.before_first_request
def create_tables():
    db.create_all()

# --- Start server ---
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
