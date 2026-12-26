from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

DATABASE_URL = URL.create(
    "postgresql+pg8000",
    username=settings.db_user,
    password=settings.db_password,
    host=settings.db_host,
    port=settings.db_port,
    database=settings.db_name,
)

# CHANGED (#122): pool_pre_ping=True. SQLAlchemy keeps a POOL of open connections and reuses
# them. If PostgreSQL restarts, those old connections are dead. With pre-ping, each connection
# is checked (a tiny "SELECT 1") before it is handed out, and a dead one is replaced by a fresh
# one, so the app reconnects by itself when PostgreSQL is back, with no API restart.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()