# emails.py
# The THIRD consumer group: sends the customer an email for two events:
#   order_paid      -> "Order confirmed"
#   order_delivered -> "Delivered"
# It is a separate group, so it gets its own copy of every event: if it is stopped,
# orders still move and the bell still works, and it catches up when started again.
# On the laptop the emails go to Mailpit: read them at http://localhost:8025
# Run it in its own terminal (with the venv active):  python -m consumers.emails

from app.config import settings
from app.database import SessionLocal
from app.email_sender import SmtpEmailSender
from app.mongo import get_mongo_database
from app.repositories.order_repository import OrderRepository
from app.repositories.sent_email_repository import SentEmailRepository
from app.repositories.user_repository import UserRepository
from app.services.email_service import EmailService
from consumers.runner import run

# Models used by the order relationships must be imported so SQLAlchemy knows them
import app.models  # noqa: F401

sender = SmtpEmailSender(settings.smtp_host, settings.smtp_port, settings.email_from,
                         use_tls=settings.smtp_use_tls, username=settings.smtp_username,
                         password=settings.smtp_password)
sent_repo = SentEmailRepository(get_mongo_database())
# The links in the emails go to the first frontend address in .env (FRONTEND_ORIGINS)
site_url = settings.frontend_origins.split(",")[0]


# One event: a fresh database session each time, closed afterwards (the "with" block)
def handle(event: dict):
    with SessionLocal() as db:
        EmailService(OrderRepository(db), UserRepository(db), sent_repo, sender,
                     site_url).handle_event(event)


if __name__ == "__main__":
    run("emails", handle)
