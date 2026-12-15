# platform_settings_repository.py
# Reads the ONE row of the platform_settings table (service fee, surcharge).
# It only needs to READ for now, so it doesn't follow the 5-method contract;
# the admin story (#48) will add an update method.

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.platform_settings import PlatformSettings


class PlatformSettingsRepository:
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM platform_settings LIMIT 1
    def get(self) -> PlatformSettings:
        return self.db.scalars(select(PlatformSettings)).first()
