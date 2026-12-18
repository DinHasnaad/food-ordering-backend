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
    # CORS (#12): the frontend addresses allowed to call this API from a browser,
    # separated by commas. The default is the React site on the laptop; on AWS,
    # .env gets the real address instead (no code change needed).
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Kafka (#77): where the broker is. docker compose makes it localhost:9092 on the laptop.
    kafka_bootstrap_servers: str = "localhost:9092"
    # MongoDB (#32, #35): where the NoSQL database is (docker compose: localhost:27017),
    # and the name of SnackTrack's database inside it
    mongo_url: str = "mongodb://localhost:27017"
    mongo_db_name: str = "snacktrack"
    # Ordnance Survey OS Places (#71): finds exact addresses (Royal Mail and OS data).
    # The key comes from the OS Data Hub; only the backend knows it, never put it on GitHub.
    # Empty = address search switched off (the app falls back to the postcode area,
    # and the tests never need a key).
    os_places_api_key: str = ""
    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()