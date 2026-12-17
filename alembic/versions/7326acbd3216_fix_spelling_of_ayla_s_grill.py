"""fix spelling of Ayla's Grill

Revision ID: 7326acbd3216
Revises: bbe1ee980fab
Create Date: 2026-12-16 17:06:15.994134

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7326acbd3216'
down_revision: Union[str, Sequence[str], None] = 'bbe1ee980fab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Data fix: the restaurant is named after Ayla (it was typed as "Alya")."""
    op.execute("UPDATE restaurants SET name = 'Ayla''s Grill' WHERE name = 'Alya''s Grill'")


def downgrade() -> None:
    """Put the old spelling back (only so the migration can be undone)."""
    op.execute("UPDATE restaurants SET name = 'Alya''s Grill' WHERE name = 'Ayla''s Grill'")
