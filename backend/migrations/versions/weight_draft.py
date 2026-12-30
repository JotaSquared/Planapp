"""Revisión provisional separada de las ponderaciones oficiales."""
from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("ALTER TABLE book ADD COLUMN weight_draft jsonb")
