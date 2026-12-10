# main.py
# Starting point of the backend. Creates the FastAPI app and plugs in the routers.

from fastapi import FastAPI

from app.routers import users
from app.routers import admin

app = FastAPI(title="SnackTrack API")

# Add the /api/auth routes from routers/users.py
app.include_router(users.router)

app.include_router(admin.router)    # /api/admin routes (admins only)