"""Run python -m migrations.v002 with writers stopped, after backing up the database.

Recovery: restore the pre-upgrade backup with its matching application version.
"""
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from services.api.db import engine, questions, knowledge_points, question_points
from services.api.question_filters import replace_points, snapshot_fields


def upgrade(target=engine):
    with target.begin() as conn:
        if target.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        columns = {c["name"] for c in inspect(conn).get_columns("questions")}
        if "difficulty_value" in columns:
            return
        conn.execute(text("ALTER TABLE questions ADD COLUMN difficulty_name VARCHAR"))
        conn.execute(text(
            "ALTER TABLE questions ADD COLUMN difficulty_value NUMERIC(6,5) "
            "CHECK (difficulty_value BETWEEN 0 AND 1)"
        ))
        knowledge_points.create(conn, checkfirst=True)
        question_points.create(conn, checkfirst=True)
        for index in questions.indexes:
            if index.name == "ix_question_difficulty":
                index.create(conn, checkfirst=True)
        with Session(bind=conn) as db:
            last = 0
            while True:
                batch = db.execute(
                    select(questions).where(questions.c.id > last)
                    .order_by(questions.c.id).limit(100)
                ).mappings().all()
                if not batch:
                    break
                for row in batch:
                    last = row["id"]
                    fields = snapshot_fields({"data": row["data"]})
                    names = fields.pop("knowledgePoints")
                    db.execute(questions.update().where(questions.c.id == last).values(**fields))
                    replace_points(db, row["org"], last, row, names)
            db.commit()


if __name__ == "__main__":
    upgrade()

