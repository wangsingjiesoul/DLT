import json
import uuid
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from tests.postgres_fixture import PostgresTestCase, ROOT


class ExamMigrationTests(PostgresTestCase):
    def test_repeat_import_and_atomic_rejection(self):
        base = ROOT / "deploy/sql"
        seed = (base / "021_seed_fluxexam_henan.sql").read_text("utf-8")
        doc = json.loads(seed.split("$paper$")[1])
        migration = (base / "020_fluxexam_tables.sql").read_text("utf-8")
        with psycopg.connect(self.url, autocommit=True) as db:
            db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self.schema)))
            for script in (migration, seed, migration, seed):
                db.execute(script.replace("public.", self.schema+"."), prepare=False)
            self.assertEqual(db.execute("SELECT count(*) FROM fluxexam_papers").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT count(*) FROM fluxexam_materials").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT count(*),count(DISTINCT category) FROM fluxexam_questions")
                             .fetchone(), (12, 6))
            user, = db.execute("INSERT INTO fluxword_users(username,password) VALUES ('test','hash') RETURNING id").fetchone()
            private, = db.execute("SELECT fluxexam_import(%s,%s)", (Jsonb(doc), user)).fetchone()
            self.assertEqual(db.execute("SELECT owner_id FROM fluxexam_papers JOIN fluxexam_sources s "
                                        "ON s.id=source_id WHERE fluxexam_papers.id=%s", (private,)).fetchone(), (user,))
            self.assertEqual(db.execute("SELECT count(*) FROM fluxexam_questions").fetchone(), (12,))
            for bad in [dict(doc, title="改名"), dict(doc, key="bad", questions=[
                    doc["questions"][0], dict(doc["questions"][1], options=["A"]*4)]),
                    dict(doc, key="missing", questions=[dict(doc["questions"][0], answer="")])]:
                with self.assertRaises(psycopg.Error):
                    db.execute("SELECT fluxexam_import(%s,NULL,'test')", (Jsonb(bad),))
            with self.assertRaises(psycopg.Error):
                db.execute("SELECT fluxexam_import(%s,NULL)", (Jsonb(doc),))
            self.assertEqual(db.execute("SELECT count(*) FROM fluxexam_sources").fetchone(), (2,))
            for choice in ("A","B"):
                db.execute("""INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms)
                              SELECT %s,%s,paper_id,question_id,%s,%s,50 FROM fluxexam_paper_questions
                              WHERE paper_id=%s AND position=1""", (user,uuid.uuid4(),choice,choice=="B",private))
            self.assertEqual(db.execute("SELECT correct FROM fluxexam_progress").fetchall(), [(True,)])
            illustrated = (base / "022_fluxexam_national.sql").read_text("utf-8").replace("public.", self.schema+".")
            for _ in range(2):
                db.execute(illustrated,prepare=False)
            self.assertEqual(db.execute("SELECT correct FROM fluxexam_progress").fetchall(), [(True,)])
            with self.assertRaises(psycopg.errors.CheckViolation):
                db.execute("INSERT INTO fluxexam_assets VALUES (%s,%s)", ("0"*64,b"not-an-image"))
