"""Small project-only transactional stores; observation data stays in PTDS."""
import sqlite3
from contextlib import contextmanager
from .isolation import safe_path
from .native import ROOT

@contextmanager
def database(path,ddl=None):
    path=safe_path(path,ROOT/".runtime");path.parent.mkdir(parents=True,exist_ok=True)
    connection=sqlite3.connect(path,timeout=10,isolation_level=None)
    connection.row_factory=sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        if ddl:connection.executescript(ddl)
        yield connection
    finally:connection.close()

@contextmanager
def transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    try:yield connection
    except BaseException:
        connection.rollback();raise
    else:connection.commit()
