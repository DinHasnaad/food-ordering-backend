# platform_settings_repository.py
# Reads the ONE row of the platform_settings table (service fee, surcharge).
# It has ONE row, so it doesn't follow the 5-method contract (no list, no delete).
# NEW (#48): update() saves the admin's changes.

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.platform_settings import PlatformSettings


class PlatformSettingsRepository:
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM platform_settings LIMIT 1
    def get(self) -> PlatformSettings:
        return self.db.scalars(select(PlatformSettings)).first()

    # NEW (#48): UPDATE platform_settings SET ... (the row was changed by the service)
    def update(self, settings: PlatformSettings) -> PlatformSettings:
        self.db.commit()
        self.db.refresh(settings)    # read it back, so the answer shows what was saved
        return settings
