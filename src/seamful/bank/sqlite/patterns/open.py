# How the owning part opens the database. Nothing else in the app imports sqlite3.
import sqlite3
from importlib import resources
from pathlib import Path


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(resources.files(__package__).joinpath("MODULE.sql").read_text())
    return connection


# In MODULE.sql, write every statement so it can run again on an existing database:
#   CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY, at TEXT NOT NULL, text TEXT NOT NULL);
