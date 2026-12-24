"""SQLite startup migrations. Restore a backup with the matching app while stopped."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect

from migrations import v002
from services.api.db import meta


MIGRATIONS = {2: v002.apply}
LATEST = max(MIGRATIONS)


def backup(path, version):
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = folder / f"eduai-v{version:03d}-{stamp}.db"
    partial = target.with_suffix(".partial")
    partial.touch(exist_ok=False)
    try:
        # The migration connection holds the write lock. Read committed WAL pages
        # through a separate connection so backup never waits on its own writer.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(partial)) as dest:
                source.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
                if dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise RuntimeError("数据库备份完整性检查失败")
        partial.rename(target)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    print(f"升级前备份已验证：{target}")


def prepare_database(engine):
    if engine.dialect.name != "sqlite":
        raise RuntimeError("本地自动迁移仅支持 SQLite")
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        recorded = conn.exec_driver_sql("PRAGMA user_version").scalar_one()
        version = recorded
        if version > LATEST:
            raise RuntimeError(f"数据库版本 v{version} 高于当前程序，请先更新代码")
        tables = set(inspect(conn).get_table_names())
        if not tables:
            version = LATEST
        elif not version:
            # Legacy launchers created tables without setting user_version.
            columns = {c["name"] for c in inspect(conn).get_columns("questions")}
            version = 2 if {"difficulty_name", "difficulty_value"} <= columns else 1

        if version < LATEST:
            backup(Path(engine.url.database).resolve(), version)
            for step in range(version + 1, LATEST + 1):
                print(f"正在升级数据库至 v{step:03d}")
                MIGRATIONS[step](conn)
            if conn.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise RuntimeError("数据库外键检查失败，已取消升级")

        meta.create_all(conn)
        if recorded != LATEST:
            conn.exec_driver_sql(f"PRAGMA user_version={LATEST}")
    print(f"本地数据库版本 v{LATEST:03d}")
