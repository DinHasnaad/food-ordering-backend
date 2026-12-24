# users.py (routes)
# Routes only: receive the request, call the service, return the answer.
# No rules and no SQL in here.

from fastapi import APIRouter, Depends, HTTPException, Request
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
from app.schemas.user import RefreshRequest
from app.security import read_user_id
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.services.token_service import InvalidRefreshTokenError, TokenService
from app.login_limiter import LoginLimiter   # NEW (#4)
from app.rate_limiter import RateLimiter     # NEW (#12)
from app.csrf import make_csrf_token, verify_csrf   # NEW (#12)
import redis                                          # NEW (#13): for redis.RedisError
from app.config import settings
from app.email_sender import EmailSendError, SmtpEmailSender
from app.redis_client import get_redis
from app.repositories.reset_code_repository import ResetCodeRepository
from app.schemas.user import ForgotPasswordRequest, MessageOut, ResetPasswordRequest
from app.services.password_reset_service import (CodeError, GoogleAccountError, PasswordResetService,
                                                 TooSoonError)

# All routes in this file start with /api/auth and appear under "Auth" in /docs
router = APIRouter(prefix="/api/auth", tags=["Auth"])


# NEW (#4): ONE limiter for the whole app, made once when the app starts,
# so it remembers failed logins across requests.
login_limiter = LoginLimiter(max_failures=5, window_seconds=60)

# NEW (#12): at most 3 sign-up requests per minute from the same address (IP).
# Also ONE for the whole app, so it remembers requests across requests.
signup_limiter = RateLimiter(max_requests=3, window_seconds=60)


# Dependency: builds the service for each request.
# get_db gives a database session -> UserRepository uses it -> UserService uses the repository
def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(UserRepository(db))


# Same idea for refresh tokens: database -> two repositories -> TokenService
def get_token_service(db: Session = Depends(get_db)) -> TokenService:
    return TokenService(RefreshTokenRepository(db), UserRepository(db))


# POST /api/auth/signup
# FastAPI checks the JSON against UserCreate first (bad email or short password = 422 error).
# response_model=UserOut means the password hash is never sent back.
# NEW (#12): GET /api/auth/csrf-token -> a new CSRF token for the React app.
# No login needed (sign up needs one too). See csrf.py for why this blocks CSRF.
@router.get("/csrf-token")
def csrf_token():
    return {"csrf_token": make_csrf_token()}


# NEW (#12): the 4th sign-up from the same address within a minute gets 429.
# request.client.host = the IP address the request came from. (Behind a load balancer
# on AWS, uvicorn needs --proxy-headers so this is the customer's IP, not the balancer's.)
# NEW (#12): dependencies=[Depends(verify_csrf)] -> no valid X-CSRF-Token header = 403
@router.post("/signup", response_model=UserOut, status_code=201, dependencies=[Depends(verify_csrf)])
def signup(data: UserCreate, request: Request, service: UserService = Depends(get_user_service)):
    address = request.client.host if request.client else "unknown"
    if not signup_limiter.allow(address):
        # 429 = "Too Many Requests"
        raise HTTPException(status_code=429,
                            detail="Too many sign-ups from this address. Please wait a minute and try again.")
    try:
        return service.sign_up(data)
    except EmailAlreadyUsedError as error:
        # Turn the service's error into a 400 response the frontend can show
        raise HTTPException(status_code=400, detail=str(error))

# NEW (#44): POST /api/auth/partner-signup -> "Become a partner": the same form and rules
# as sign up, but the account is a restaurant_owner. Same CSRF check and the SAME
# 3-per-minute limit (one shared count), so this door can't be used to get round it.
@router.post("/partner-signup", response_model=UserOut, status_code=201, dependencies=[Depends(verify_csrf)])
def partner_signup(data: UserCreate, request: Request, service: UserService = Depends(get_user_service)):
    address = request.client.host if request.client else "unknown"
    if not signup_limiter.allow(address):
        raise HTTPException(status_code=429,
                            detail="Too many sign-ups from this address. Please wait a minute and try again.")
    try:
        return service.sign_up(data, role="restaurant_owner")
    except EmailAlreadyUsedError as error:
        raise HTTPException(status_code=400, detail=str(error))

# POST /api/auth/login
# OAuth2PasswordRequestForm expects form fields called "username" and "password".
# We put the EMAIL in "username" (that's the OAuth2 standard name, we can't rename it).
@router.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), service: UserService = Depends(get_user_service),
          token_service: TokenService = Depends(get_token_service)):
    # NEW (#4): lower case, so "Sam@x.com" and "sam@x.com" count as the same email
    email = form.username.strip().lower()
    # NEW (#4): too many wrong passwords for this email in the last minute -> 429, don't even check
    if login_limiter.is_blocked(email):
        # 429 = "Too Many Requests"
        raise HTTPException(status_code=429,
                            detail="Too many failed tries. Please wait a minute and try again.")
    try:
        token = service.log_in(form.username, form.password)
    except WrongLoginError as error:
        login_limiter.record_failure(email)   # NEW (#4): count this failure
        # 401 = "Unauthorized": we don't know who you are
        raise HTTPException(status_code=401, detail=str(error))
    login_limiter.record_success(email)       # NEW (#4): correct login clears the failures
    # Also give a 7-day refresh token (#8)
    new_refresh = token_service.create_refresh_token(read_user_id(token))
    return Token(access_token=token, refresh_token=new_refresh)

# GET /api/auth/me -> any logged-in user. Returns the id and role from their token.
# No token or a bad token -> 401 (get_current_user handles that)
@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return user

# POST /api/auth/google
# The browser sends the token Google gave it. We check it with Google,
# then log in (or create) the customer and return OUR token, like /login does.
@router.post("/google", response_model=Token)
def google_login(data: GoogleLogin, service: UserService = Depends(get_user_service),
                 token_service: TokenService = Depends(get_token_service)):
    try:
        credential = id_token_from_code(data.code)       # swap the code for an ID token
        google_info = verify_google_token(credential)    # then check the ID token as before
    except ValueError:
        # Fake, expired, or made for a different Client ID
        raise HTTPException(status_code=401, detail="Invalid Google token")
    token = service.google_log_in(google_info)
    new_refresh = token_service.create_refresh_token(read_user_id(token))   # same as /login
    return Token(access_token=token, refresh_token=new_refresh)


# POST /api/auth/refresh
# The browser sends its refresh token and gets a NEW access token + NEW refresh token.
# The old refresh token stops working (rotation).
@router.post("/refresh", response_model=Token)
def refresh(data: RefreshRequest, token_service: TokenService = Depends(get_token_service)):
    try:
        access, new_refresh = token_service.refresh(data.refresh_token)
    except InvalidRefreshTokenError as error:
        raise HTTPException(status_code=401, detail=str(error))
    return Token(access_token=access, refresh_token=new_refresh)


# POST /api/auth/logout
# Revokes the refresh token in the database. 204 = "done, nothing to send back".
# NEW (#12): needs a CSRF token too (403 without one)
@router.post("/logout", status_code=204, dependencies=[Depends(verify_csrf)])
def logout(data: RefreshRequest, token_service: TokenService = Depends(get_token_service)):
    token_service.log_out(data.refresh_token)


# NEW (#13) FORGOT PASSWORD
# Builds the service for each request: users + refresh tokens (PostgreSQL),
# codes (Redis) and the email sender (Mailpit on the laptop).
def get_password_reset_service(db: Session = Depends(get_db)) -> PasswordResetService:
    sender = SmtpEmailSender(settings.smtp_host, settings.smtp_port, settings.email_from,
                             use_tls=settings.smtp_use_tls, username=settings.smtp_username,
                             password=settings.smtp_password)
    return PasswordResetService(UserRepository(db), ResetCodeRepository(get_redis()),
                                RefreshTokenRepository(db), sender)


# 503 = "Service Unavailable": Redis or Mailpit is not running
NOT_AVAILABLE = "Password reset is not available right now. Please try again later."


# POST /api/auth/forgot-password -> email a 6-digit code (if the account exists).
# Always the SAME answer for known and unknown emails, so nobody can test which emails exist.
@router.post("/forgot-password", response_model=MessageOut, dependencies=[Depends(verify_csrf)])
def forgot_password(data: ForgotPasswordRequest,
                    service: PasswordResetService = Depends(get_password_reset_service)):
    try:
        service.request_code(data.email)
    except TooSoonError as error:
        raise HTTPException(status_code=429, detail=str(error))
    except GoogleAccountError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except (redis.RedisError, EmailSendError):
        raise HTTPException(status_code=503, detail=NOT_AVAILABLE)
    return MessageOut(message="If that email is registered, we've sent a code.")


# POST /api/auth/reset-password -> check the code and save the new password
@router.post("/reset-password", response_model=MessageOut, dependencies=[Depends(verify_csrf)])
def reset_password(data: ResetPasswordRequest,
                   service: PasswordResetService = Depends(get_password_reset_service)):
    try:
        service.reset_password(data.email, data.code, data.new_password)
    except CodeError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except redis.RedisError:
        raise HTTPException(status_code=503, detail=NOT_AVAILABLE)
    return MessageOut(message="Password changed, please log in.")
