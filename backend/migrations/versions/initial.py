from alembic import op
from pathlib import Path

revision = "001"
down_revision = None


def upgrade():
    for stmt in (
        Path(__file__).with_suffix(".sql").read_text(encoding="utf8").split(";")
    ):
        if stmt.strip():
            op.execute(stmt)
