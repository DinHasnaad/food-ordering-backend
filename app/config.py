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
    # NEW: order emails. On the laptop they go to Mailpit (a test inbox in Docker), so no real
    # email ever leaves the laptop: SMTP on localhost:1025, inbox page on http://localhost:8025.
    # For real emails later (Gmail, Amazon SES...), only .env changes, not the code:
    # SMTP_HOST, SMTP_PORT=587, SMTP_USE_TLS=true, SMTP_USERNAME, SMTP_PASSWORD.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_use_tls: bool = False          # Mailpit doesn't need TLS; real providers do
    smtp_username: str = ""             # empty = no login (Mailpit)
    smtp_password: str = ""
    email_from: str = "SnackTrack <orders@snacktrack.test>"
    # NEW (#13): Redis (docker compose: localhost:6379), where forgot-password codes are kept.
    # The "/0" at the end = database number 0 (Redis has 16 small numbered databases).
    redis_url: str = "redis://localhost:6379/0"
    # NEW (#44): the ONE admin account, made by a data migration (admins can never sign up).
    # The password lives only in .env; empty = the migration makes no admin.
    admin_email: str = "admin@snacktrack.co.uk"   # CHANGED: .test emails fail EmailStr
    admin_password: str = ""
    # NEW (#46): dish photos in a PRIVATE S3 bucket. Empty bucket name = photos turned off
    # (the tests, or a laptop without AWS): dishes then show the emoji placeholder.
    # aws_profile = the AWS CLI profile to use, e.g. "din" (log in first with
    # "aws sso login --profile din"). Empty = boto3 looks for keys the normal way.
    # No AWS keys are ever written here or in GitHub.
    aws_region: str = "eu-west-2"
    aws_profile: str = ""
    s3_photos_bucket: str = ""
    # NEW (RAG): the vector database for the assistant's knowledge (pgvector in Docker,
    # knowledge-db in docker-compose.yml). Port 5433, so it never clashes with the main
    # PostgreSQL on 5432. It holds no customer data, only chunks of the policy documents.
    knowledge_db_url: str = "postgresql+pg8000://postgres:snacktrack@localhost:5433/snacktrack_knowledge"
    # How many numbers each embedding has. MUST match the embedding model
    # (OpenAI text-embedding-3-small makes 1536 numbers per text).
    embedding_dimensions: int = 1536
    # NEW (RAG step R2): OpenAI, the AI provider for the assistant. The key comes from
    # platform.openai.com (paid separately from ChatGPT); only the backend knows it, never put
    # it on GitHub. Empty = the assistant is switched off (it answers 503) and the tests
    # still pass, because they use a fake model.
    openai_api_key: str = ""
    # The model that writes the answers: a small, cheap and fast one is enough, because it
    # only has to put the retrieved facts into words. Change it in .env, not in the code.
    openai_chat_model: str = "gpt-6-luna"
    # The model that turns text into embeddings (1536 numbers, see embedding_dimensions)
    openai_embedding_model: str = "text-embedding-3-small"
    # NEW (RAG step R5): LangSmith, which records every assistant question as a TRACE
    # (each model call and tool call, its input, output, time taken and tokens) so we can
    # see WHY the agent answered the way it did. Key from smith.langchain.com (free plan).
    # Off by default: tracing only starts when LANGSMITH_TRACING=true AND there is a key.
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "snacktrack-assistant"     # the project name shown in LangSmith
    # Empty = the default (US) LangSmith. An account made on eu.smith.langchain.com needs
    # LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com (else LangSmith answers 403)
    langsmith_endpoint: str = ""
    # NEW (#105 step 47): where to send TRACES (OpenTelemetry). Tempo in docker-compose listens
    # on http://localhost:4318. Empty = tracing off (the default, and what the tests use).
    otel_exporter_otlp_endpoint: str = ""
    # NEW (#105 step 48): where to send LOGS. Loki in docker-compose listens on
    # http://localhost:3100. Empty = logs only in the terminal (the default, used by tests).
    loki_url: str = ""
    # NEW (#128 live rider map): OpenRouteService key (free) for the shortest cycling route.
    # Empty = the map shows a straight line instead.
    ors_api_key: str = ""
    # NEW (#128): OS Maps API key for the map pictures (tiles). The same OS Data Hub key as
    # OS Places works, once OS Maps API is added to that project. Empty = no map tiles.
    os_maps_api_key: str = ""
    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()