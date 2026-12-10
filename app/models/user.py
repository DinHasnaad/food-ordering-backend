from sqlalchemy import Column, DateTime, Integer, String, func

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=True)
    full_name = Column(String(100), nullable=False)
    phone = Column(String(11), nullable=True)
    google_id = Column(String(255), unique=True, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    # Who this person is: "customer", "restaurant_owner" or "admin".
    # server_default means PostgreSQL fills in "customer" if nothing is given,
    # so every sign up (and every existing user) becomes a customer.
    role = Column(String(20), nullable=False, server_default="customer")

# The only roles allowed in this app (used later to lock endpoints to a role)
ALLOWED_ROLES = ("customer", "restaurant_owner", "admin")