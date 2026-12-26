# platform_settings.py (model)
# The platform_settings table (#41, #48): ONE row with SnackTrack's own charges.
# Checkout reads the fees from here instead of having them hard-coded,
# CHANGED (#48): the admin changes them on the admin page (PUT /api/admin/settings).

from sqlalchemy import Boolean, Column, Integer, Numeric, String

from app.database import Base


class PlatformSettings(Base):
    __tablename__ = "platform_settings"

    id = Column(Integer, primary_key=True)
    service_fee_percent = Column(Numeric(4, 2), nullable=False)     # e.g. 5.00 = 5% of the items
    surcharge_on = Column(Boolean, nullable=False)                   # True = add the surcharge
    surcharge_amount = Column(Numeric(6, 2), nullable=False)        # e.g. 0.50
    surcharge_label = Column(String(50), nullable=False)            # e.g. "Rain surcharge"
    # NEW (#48): ONE delivery fee for every restaurant, set by the admin (like the big apps:
    # the platform sets it, not the restaurant). server_default fills the existing row with 1.49.
    delivery_fee = Column(Numeric(6, 2), nullable=False, server_default="1.49")
    # Demo speed (#54): 1 = real time. 10 = the clock runs 10 times faster,
    # so a 25-minute delivery plays out in 2.5 minutes during a demo.
    demo_speed = Column(Integer, nullable=False, server_default="1")
