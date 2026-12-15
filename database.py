import sqlite3
from pathlib import Path

DB_PATH = Path("map_data.db")


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS nodes (
                id TEXT PRIMARY KEY,
                x REAL NOT NULL,
                y REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS edges (
                from_node TEXT NOT NULL,
                to_node TEXT NOT NULL,
                distance_m REAL NOT NULL CHECK (distance_m > 0),
                base_time_sec REAL NOT NULL CHECK (base_time_sec > 0),
                traffic_factor REAL NOT NULL CHECK (traffic_factor >= 1),
                PRIMARY KEY (from_node, to_node),
                FOREIGN KEY (from_node) REFERENCES nodes(id) ON DELETE CASCADE,
                FOREIGN KEY (to_node) REFERENCES nodes(id) ON DELETE CASCADE
            );
            """
        )