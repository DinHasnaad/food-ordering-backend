# main.py
# Starting point of the backend. Creates the FastAPI app and plugs in the routers.

from fastapi import FastAPI

from app.routers import users
from app.routers import admin
from app.routers import profile
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="SnackTrack API")

# CORS: which websites may call this API from a browser.
# Our React site runs on port 5173 on the laptop. On AWS we'll add its real address here.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,       # allow the login token to be sent
    allow_methods=["*"],          # GET, POST, PUT, DELETE...
    allow_headers=["*"],          # e.g. the Authorization header with the token
)

# Add the /api/auth routes from routers/users.py
app.include_router(users.router)

app.include_router(admin.router)    # /api/admin routes (admins only)
app.include_router(profile.router)  # /api/users/me (view and edit own profile)
from app.routers import restaurants
app.include_router(restaurants.router)  # /api/restaurants (browse menus, no login)
from app.routers import location
app.include_router(location.router)     # /api/location (postcode search, no login) (#17)
from app.routers import cart
app.include_router(cart.router)         # /api/cart (the logged-in customer's cart) (#15)
from app.routers import orders
app.include_router(orders.router)       # /api/checkout and /api/orders (#41)