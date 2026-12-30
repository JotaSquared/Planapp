"""Identidad institucional por tipo y número sin modificar registros."""
from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
    LOCK TABLE identification IN ACCESS EXCLUSIVE MODE;
    DO $$ BEGIN
      IF EXISTS (SELECT FROM identification GROUP BY org,kind,upper(trim(document))
                 HAVING count(*)>1) THEN
        RAISE EXCEPTION 'Documentos equivalentes duplicados. Revise por institución, tipo y número antes de migrar.';
      END IF;
    END $$;
    ALTER TABLE identification DROP CONSTRAINT identification_pkey,
        DROP CONSTRAINT identification_person_key, ADD PRIMARY KEY(person);
    CREATE UNIQUE INDEX identification_document ON identification(org,kind,upper(trim(document)));
    """)


def downgrade():
    op.execute("""
    ALTER TABLE identification DROP CONSTRAINT identification_pkey,
        ADD UNIQUE(person), ADD PRIMARY KEY(org,document);
    DROP INDEX identification_document;
    """)
