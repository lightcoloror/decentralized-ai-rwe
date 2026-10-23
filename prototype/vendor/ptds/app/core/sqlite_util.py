"""SQLite helpers used by both sides (not part of the H1 contract; copy freely).

Rules enforced here:
- Every table is append-only: BEFORE UPDATE / BEFORE DELETE triggers abort.
- recursive_triggers is ON, otherwise INSERT OR REPLACE would delete rows without firing the
  delete trigger. This is a per-connection setting, so ALL access must go through connect():
  a test forbids sqlite3.connect anywhere else. The triggers guard against our own code, not
  against an arbitrary same-user SQL client (out of the threat model).
- A database is bound to exactly one DDL, checked against the ACTUAL schema objects in
  sqlite_master (tables, indexes, triggers), not only against a recorded digest. A schema
  change this week means a NEW instance, never a migration.
- Database files must resolve inside their instance directory: no symlink escapes, no hard links.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from h1_common import H1Error, sha256_hex


def append_only_ddl(tables) -> str:
    parts = []
    for table in tables:
        parts.append(
            f"CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;\n"
            f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;\n")
    return "".join(parts)


def assert_inside(root: Path, path: Path) -> None:
    """path must lie under root, no component below root may be a symlink, no hard-linked file.

    root itself may be a symlink (e.g. the instances folder on another volume).
    """
    root_abs, target = Path(os.path.abspath(root)), Path(os.path.abspath(path))
    if root_abs != target and root_abs not in target.parents:
        raise H1Error("PATH_OUTSIDE_INSTANCE", "path is not under the instance directory")
    probe = root_abs
    for part in target.relative_to(root_abs).parts:
        probe = probe / part
        if probe.is_symlink():
            raise H1Error("PATH_OUTSIDE_INSTANCE", "symlink in instance path")
    if target.is_file() and os.stat(target).st_nlink != 1:
        raise H1Error("PATH_OUTSIDE_INSTANCE", "hard-linked file")


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None)  # explicit transactions only
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE takes the write lock up front, so read-then-write logic is serialized."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _schema_objects(conn) -> set:
    return set(conn.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall())


def open_db(path: Path, schema_id: str, ddl: str, *, root: Path) -> sqlite3.Connection:
    """Opens (or creates) a database inside `root`, bound to (schema_id, ddl)."""
    assert_inside(root, path)
    ddl_sha = sha256_hex(ddl.encode("utf-8"))
    meta = ("CREATE TABLE schema_meta (schema_id TEXT NOT NULL, ddl_sha256 TEXT NOT NULL);\n"
            + append_only_ddl(["schema_meta"]))
    reference = sqlite3.connect(":memory:")
    reference.executescript(ddl + meta)
    expected = _schema_objects(reference)
    reference.close()
    conn = connect(path)
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'").fetchone():
            row = conn.execute("SELECT schema_id, ddl_sha256 FROM schema_meta").fetchone()
            if row != (schema_id, ddl_sha) or _schema_objects(conn) != expected:
                raise H1Error("DB_SCHEMA_MISMATCH", "create a new instance instead of migrating")
            return conn
        if conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
            raise H1Error("DB_NOT_EMPTY", "existing database without schema_meta")
        conn.executescript("BEGIN IMMEDIATE;\n" + ddl + meta
                           + f"INSERT INTO schema_meta VALUES ('{schema_id}', '{ddl_sha}');\nCOMMIT;\n")
        return conn
    except BaseException:
        conn.close()
        raise
