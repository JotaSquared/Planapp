"""Oferta académica y vigencia por periodo sin cambiar registros anteriores."""
from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
    ALTER TABLE assignment ALTER COLUMN teacher DROP NOT NULL;
    CREATE TABLE grade_level(
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org uuid NOT NULL, yr uuid NOT NULL,
      name text NOT NULL, normalized text NOT NULL,
      FOREIGN KEY(org,yr) REFERENCES school_year(org,id),
      UNIQUE(org,yr,id), UNIQUE(yr,normalized));
    CREATE TABLE room_info(
      room uuid PRIMARY KEY, org uuid NOT NULL, yr uuid NOT NULL, grade uuid NOT NULL,
      capacity int CHECK(capacity>0), opened timestamptz, linked timestamptz NOT NULL DEFAULT clock_timestamp(),
      FOREIGN KEY(yr,room) REFERENCES classroom(yr,id),
      FOREIGN KEY(org,yr,grade) REFERENCES grade_level(org,yr,id));
    CREATE INDEX room_grade ON room_info(grade);
    CREATE TABLE grade_subject(
      org uuid NOT NULL, yr uuid NOT NULL, grade uuid NOT NULL, subject uuid NOT NULL,
      PRIMARY KEY(grade,subject),
      FOREIGN KEY(org,yr,grade) REFERENCES grade_level(org,yr,id),
      FOREIGN KEY(org,subject) REFERENCES subject(org,id));
    CREATE TABLE subject_info(
      org uuid NOT NULL, subject uuid PRIMARY KEY, abbreviation text NOT NULL,
      description text NOT NULL, active boolean NOT NULL DEFAULT true,
      FOREIGN KEY(org,subject) REFERENCES subject(org,id),
      UNIQUE(org,abbreviation), CHECK(abbreviation ~ '^[A-Z0-9]{2,10}$'));
    CREATE TABLE identification(
      org uuid NOT NULL, person uuid UNIQUE NOT NULL, kind text NOT NULL, document text NOT NULL,
      student uuid, teacher uuid, PRIMARY KEY(org,document),
      CHECK(num_nonnulls(student,teacher)=1 AND person=coalesce(student,teacher)),
      FOREIGN KEY(org,student) REFERENCES student(org,id),
      FOREIGN KEY(org,teacher) REFERENCES account(org,id));
    CREATE TABLE enrollment_start(
      enrollment uuid PRIMARY KEY REFERENCES enrollment, since timestamptz NOT NULL DEFAULT now());
    CREATE TABLE course_start(
      assignment uuid PRIMARY KEY REFERENCES assignment, since timestamptz NOT NULL DEFAULT now());
    CREATE TABLE teaching_history(
      id bigserial PRIMARY KEY, org uuid NOT NULL, yr uuid NOT NULL, room uuid NOT NULL,
      assignment uuid NOT NULL, actor uuid NOT NULL, previous uuid, successor uuid,
      at timestamptz NOT NULL DEFAULT clock_timestamp(), reason text NOT NULL,
      FOREIGN KEY(yr,room,assignment) REFERENCES assignment(yr,room,id),
      FOREIGN KEY(org,yr) REFERENCES school_year(org,id),
      FOREIGN KEY(org,previous) REFERENCES account(org,id),
      FOREIGN KEY(org,successor) REFERENCES account(org,id),
      FOREIGN KEY(org,actor) REFERENCES account(org,id));
    CREATE INDEX history_course ON teaching_history(assignment,at);
    CREATE VIEW period_courses AS
      SELECT a.id,a.org,a.yr,a.room,a.subject,p.id period,
        CASE WHEN h.id IS NULL THEN a.teacher ELSE h.previous END teacher
      FROM assignment a JOIN period p ON p.yr=a.yr
      LEFT JOIN course_start s ON s.assignment=a.id
      LEFT JOIN LATERAL (SELECT id,previous FROM teaching_history
          WHERE assignment=a.id AND at>=p.cutoff ORDER BY at,id LIMIT 1) h ON true
      WHERE s.since IS NULL OR s.since<p.cutoff;
    CREATE VIEW period_roster AS
      SELECT e.*,p.id period FROM enrollment e JOIN period p ON p.yr=e.yr
      LEFT JOIN enrollment_start s ON s.enrollment=e.id
      WHERE s.since IS NULL OR s.since<p.cutoff;
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM grade_level) OR EXISTS(SELECT FROM subject_info)
         OR EXISTS(SELECT FROM identification) OR EXISTS(SELECT FROM teaching_history)
         OR EXISTS(SELECT FROM enrollment_start) OR EXISTS(SELECT FROM course_start)
         OR EXISTS(SELECT FROM assignment WHERE teacher IS NULL) THEN
        RAISE EXCEPTION 'Datos de 4B presentes. Recupere en una base paralela.';
      END IF;
    END $$;
    DROP VIEW period_courses, period_roster;
    DROP TABLE teaching_history,course_start,enrollment_start,identification,
        grade_subject,room_info,subject_info,grade_level;
    ALTER TABLE assignment ALTER COLUMN teacher SET NOT NULL;
    """)
