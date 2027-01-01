# config.py (notification-service)
# The settings of THIS service only, read from notification-service/.env
# (NOT the main API's .env: each microservice has its own settings).
# Only what this service needs is here: Kafka, its own MongoDB database, the JWT secret
# (to check login tokens), CORS and observability. No PostgreSQL, no Stripe, no OpenAI.

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# notification-service/.env, found from THIS file's place, so it is the right .env
# wherever the program is started from (the repo root, this folder, or Docker)
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    # The SAME secret the main API signs login tokens with. This service never makes tokens,
    # it only CHECKS them, so a customer logged in on the main API is also logged in here.
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    # Kafka: where the order events come from. On the laptop localhost:9092;
    # inside docker compose kafka:29092 (set in docker-compose.yml).
    kafka_bootstrap_servers: str = "localhost:9092"
    # This service's OWN consumer group (Kafka gives every group its own copy of every event)
    kafka_group_id: str = "notification-service"
    # False = don't start the Kafka consumer (the tests never connect to Kafka)
    kafka_consumer_enabled: bool = True
    # This service's OWN database. Same MongoDB server, but a database only this service uses.
    mongo_url: str = "mongodb://localhost:27017"
    mongo_db_name: str = "snacktrack_notifications"
    # The websites allowed to call this service from a browser (the React frontend)
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Observability: empty = switched off (the tests never send anything)
    otel_exporter_otlp_endpoint: str = ""       # Tempo, e.g. http://localhost:4318
    loki_url: str = ""                          # Loki, e.g. http://localhost:3100
    # extra="ignore": unknown lines in .env are skipped instead of stopping the program
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")


settings = Settings()
