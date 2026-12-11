# users.py (routes)
# Routes only: receive the request, call the service, return the answer.
# No rules and no SQL in here.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate, UserOut
from app.services.user_service import EmailAlreadyUsedError, UserService
from fastapi.security import OAuth2PasswordRequestForm   # standard login form: username + password
from app.schemas.user import Token
from app.services.user_service import WrongLoginError
from app.dependencies import get_current_user
from app.schemas.user import GoogleLogin
from app.google_auth import verify_google_token
from app.google_auth import id_token_from_code

# All routes in this file start with /api/auth and appear under "Auth" in /docs
router = APIRouter(prefix="/api/auth", tags=["Auth"])


# Dependency: builds the service for each request.
# get_db gives a database session -> UserRepository uses it -> UserService uses the repository
def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(UserRepository(db))


# POST /api/auth/signup
# FastAPI checks the JSON against UserCreate first (bad email or short password = 422 error).
# response_model=UserOut means the password hash is never sent back.
@router.post("/signup", response_model=UserOut, status_code=201)
def signup(data: UserCreate, service: UserService = Depends(get_user_service)):
    try:
        return service.sign_up(data)
    except EmailAlreadyUsedError as error:
        # Turn the service's error into a 400 response the frontend can show
        raise HTTPException(status_code=400, detail=str(error))

# POST /api/auth/login
# OAuth2PasswordRequestForm expects form fields called "username" and "password".
# We put the EMAIL in "username" (that's the OAuth2 standard name, we can't rename it).
@router.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), service: UserService = Depends(get_user_service)):
    try:
        token = service.log_in(form.username, form.password)
    except WrongLoginError as error:
        # 401 = "Unauthorized": we don't know who you are
        raise HTTPException(status_code=401, detail=str(error))
    return Token(access_token=token)

# GET /api/auth/me -> any logged-in user. Returns the id and role from their token.
# No token or a bad token -> 401 (get_current_user handles that)
@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return user

# POST /api/auth/google
# The browser sends the token Google gave it. We check it with Google,
# then log in (or create) the customer and return OUR token, like /login does.
@router.post("/google", response_model=Token)
def google_login(data: GoogleLogin, service: UserService = Depends(get_user_service)):
    try:
        credential = id_token_from_code(data.code)       # swap the code for an ID token
        google_info = verify_google_token(credential)    # then check the ID token as before
    except ValueError:
        # Fake, expired, or made for a different Client ID
        raise HTTPException(status_code=401, detail="Invalid Google token")
    token = service.google_log_in(google_info)
    return Token(access_token=token)