"""Ámbito global y altas institucionales sin transformar registros anteriores."""
from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""
    CREATE TABLE global_account(
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      singleton boolean NOT NULL UNIQUE DEFAULT true CHECK(singleton),
      email text NOT NULL UNIQUE, password_hash text NOT NULL,
      version bigint NOT NULL DEFAULT 0,
      recovery_hash text, recovery_until timestamptz);
    CREATE TABLE institution_profile(
      org uuid PRIMARY KEY REFERENCES institution,
      kind text NOT NULL CHECK(kind IN ('test','production')),
      logo text, minimum numeric(10,2) NOT NULL, maximum numeric(10,2) NOT NULL,
      basic numeric(10,2) NOT NULL, high numeric(10,2) NOT NULL, superior numeric(10,2) NOT NULL,
      shift text NOT NULL DEFAULT 'Mañana',
      CHECK(minimum<basic AND basic<high AND high<superior AND superior<=maximum));
    CREATE TABLE account_access(
      id uuid PRIMARY KEY REFERENCES account,
      given_names text, surnames text, version bigint NOT NULL DEFAULT 0,
      temporary_until timestamptz);
    CREATE TABLE global_event(
      id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(),
      actor uuid NOT NULL REFERENCES global_account, action text NOT NULL,
      org uuid REFERENCES institution, target uuid, operation uuid UNIQUE,
      FOREIGN KEY(org,target) REFERENCES account(org,id));
    CREATE TABLE login_attempt(
      id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT clock_timestamp(),
      identity_key text NOT NULL, origin text NOT NULL,
      success boolean NOT NULL, blocked_until timestamptz);
    CREATE INDEX login_identity ON login_attempt(identity_key,id DESC);
    CREATE INDEX login_origin ON login_attempt(origin,at);
    """)


def downgrade():
    # Una reversión con cuentas activadas perdería sus controles de acceso.
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM global_account) OR EXISTS(SELECT FROM institution_profile)
         OR EXISTS(SELECT FROM account_access) OR EXISTS(SELECT FROM login_attempt) THEN
        RAISE EXCEPTION 'Hay datos de acceso. Recupere el respaldo en un destino independiente.';
      END IF;
    END $$;
    DROP TABLE login_attempt, global_event, account_access, institution_profile, global_account;
    """)
