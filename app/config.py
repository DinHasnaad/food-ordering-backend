from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_user: str
    db_password: str
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str
    # Settings for login tokens (JWT), read from .env
    jwt_secret_key: str                 # secret used to sign tokens; never put it on GitHub
    jwt_algorithm: str = "HS256"        # the signing method
    access_token_minutes: int = 15      # how long a login token lasts
    refresh_token_days: int = 7         # how long a refresh token lasts
    # Google login: the Client ID from Google Cloud (same one the React Google button uses)
    google_client_id: str
    # Google login: the Client SECRET (only the backend knows it; never put it on GitHub)
    google_client_secret: str
    # Stripe TEST secret key (starts sk_test_). Only the backend knows it; never put it on GitHub (#41)
    stripe_secret_key: str
    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()