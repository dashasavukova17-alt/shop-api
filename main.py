from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from pydantic import BaseModel
import hashlib, os, jwt
from jwt import PyJWTError as JWTError
from datetime import datetime, timedelta
from typing import Optional

from models import Base, engine, SessionLocal, User, Product, CartItem, Order, OrderItem

Base.metadata.create_all(bind=engine)

SECRET_KEY = "supersecretkey_change_me"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

app = FastAPI(title="Shop REST API")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def hash_password(p: str) -> str:
    salt = os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 100000).hex()
    return f"{salt}${h}"

def verify_password(p: str, h: str) -> bool:
    try:
        salt, stored = h.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 100000).hex()
        return calc == stored
    except Exception:
        return False

def create_token(data: dict):
    to_encode = data.copy()
    to_encode.update({"exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user

class UserCreate(BaseModel):
    email: str
    password: str

class ProductCreate(BaseModel):
    name: str
    category: str
    price: float
    stock: int = 0

class CartAdd(BaseModel):
    product_id: int
    quantity: int = 1

@app.post("/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == user.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    new_user = User(email=user.email, hashed_password=hash_password(user.password))
    db.add(new_user)
    db.commit()
    return {"message": "User created"}

@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_token({"sub": user.email})
    return {"access_token": token, "token_type": "bearer"}

@app.post("/products")
def create_product(p: ProductCreate, db: Session = Depends(get_db)):
    prod = Product(**p.model_dump())
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod

@app.get("/products")
def list_products(search: Optional[str] = None, category: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(Product)
    if search:
        q = q.filter(Product.name.contains(search))
    if category:
        q = q.filter(Product.category == category)
    return q.all()

@app.put("/products/{product_id}")
def update_product_price(product_id: int, price: float, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Not found")
    p.price = price
    db.commit()
    return p

@app.post("/cart/add")
def add_to_cart(item: CartAdd, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == item.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")
    existing = db.query(CartItem).filter(CartItem.user_id == user.id, CartItem.product_id == prod.id).first()
    if existing:
        existing.quantity += item.quantity
    else:
        db.add(CartItem(user_id=user.id, product_id=prod.id, quantity=item.quantity))
    db.commit()
    return {"message": "Added to cart"}

@app.delete("/cart/remove/{product_id}")
def remove_from_cart(product_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(CartItem).filter(CartItem.user_id == user.id, CartItem.product_id == product_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not in cart")
    db.delete(item)
    db.commit()
    return {"message": "Removed"}

@app.get("/cart")
def view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    result = []
    total = 0
    for i in items:
        p = db.query(Product).filter(Product.id == i.product_id).first()
        subtotal = p.price * i.quantity
        total += subtotal
        result.append({"product": p.name, "quantity": i.quantity, "price": p.price, "subtotal": subtotal})
    return {"items": result, "total": total}

@app.post("/orders/checkout")
def checkout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if not cart_items:
        raise HTTPException(status_code=400, detail="Cart is empty")
    order = Order(user_id=user.id, total=0)
    db.add(order)
    db.flush()
    total = 0
    for ci in cart_items:
        prod = db.query(Product).filter(Product.id == ci.product_id).first()
        if prod.stock < ci.quantity:
            raise HTTPException(status_code=400, detail=f"Not enough stock for {prod.name}")
        prod.stock -= ci.quantity
        db.add(OrderItem(order_id=order.id, product_id=prod.id, product_name=prod.name,
                         quantity=ci.quantity, price_at_purchase=prod.price))
        total += prod.price * ci.quantity
        db.delete(ci)
    order.total = total
    db.commit()
    return {"order_id": order.id, "total": total}

@app.get("/orders")
def my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.query(Order).filter(Order.user_id == user.id).all()
    result = []
    for o in orders:
        items = db.query(OrderItem).filter(OrderItem.order_id == o.id).all()
        result.append({
            "order_id": o.id,
            "total": o.total,
            "created_at": o.created_at,
            "items": [{"name": i.product_name, "qty": i.quantity, "price_at_purchase": i.price_at_purchase} for i in items]
        })
    return result