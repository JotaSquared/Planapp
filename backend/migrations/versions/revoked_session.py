"""Revocación individual compartida entre instancias, sin almacenar JWT."""
from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""
        CREATE TABLE revoked_session (
            fingerprint text PRIMARY KEY,
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX revoked_session_expiry ON revoked_session(expires_at);
    """)
