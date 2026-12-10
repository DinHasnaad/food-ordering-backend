# main.py
# Starting point of the backend. Creates the FastAPI app and plugs in the routers.

from fastapi import FastAPI

from app.routers import users

app = FastAPI(title="SnackTrack API")

# Add the /api/auth routes from routers/users.py
app.include_router(users.router)