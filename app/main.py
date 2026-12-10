# main.py
# Starting point of the backend. Creates the FastAPI app and plugs in the routers.

from fastapi import FastAPI

from app.routers import users
from app.routers import admin
from app.routers import profile

app = FastAPI(title="SnackTrack API")

# Add the /api/auth routes from routers/users.py
app.include_router(users.router)

app.include_router(admin.router)    # /api/admin routes (admins only)
app.include_router(profile.router)  # /api/users/me (view and edit own profile)