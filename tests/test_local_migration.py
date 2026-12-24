import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, inspect

from migrations import local
from services.api.db import questions


class StartupMigration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = create_engine("sqlite:///" + str(self.root / "eduai.db"))
        self.addCleanup(self.engine.dispose)

    def legacy(self):
        columns = [c.name for c in questions.c if not c.name.startswith("difficulty_")]
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA journal_mode=WAL")
            conn.exec_driver_sql(
                "CREATE TABLE questions (" + ",".join(columns) +
                ", UNIQUE(org,id), PRIMARY KEY(id))"
            )

    def test_backup_and_retry(self):
        self.legacy()
        with patch.object(local, "backup", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                local.prepare_database(self.engine)
        self.assertNotIn("difficulty_name", self.columns())

        def interrupt(conn):
            local.v002.apply(conn)
            raise RuntimeError("interrupted")

        with patch.dict(local.MIGRATIONS, {2: interrupt}):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                local.prepare_database(self.engine)
        self.assertNotIn("difficulty_name", self.columns())
        local.prepare_database(self.engine)
        local.prepare_database(self.engine)
        self.assertIn("difficulty_name", self.columns())
        backups = list((self.root / "backups").glob("*.db"))
        self.assertEqual(len(backups), 2)
        for path in backups:
            with closing(sqlite3.connect(path)) as backup:
                self.assertNotIn("difficulty_name", [
                    row[1] for row in backup.execute("pragma table_info(questions)")
                ])

    def columns(self):
        return {c["name"] for c in inspect(self.engine).get_columns("questions")}

    def test_new_current_and_newer(self):
        local.prepare_database(self.engine)
        with self.engine.begin() as conn:
            self.assertEqual(conn.exec_driver_sql("PRAGMA user_version").scalar(), 2)
            conn.exec_driver_sql("PRAGMA user_version=0")
        local.prepare_database(self.engine)
        self.assertFalse((self.root / "backups").exists())
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA user_version=999")
        with self.assertRaises(RuntimeError):
            local.prepare_database(self.engine)
