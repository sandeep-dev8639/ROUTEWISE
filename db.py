"""SQLite connection setup, schema creation, and sample route seeding."""

import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).with_name("routewise.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS routes (
    route_id TEXT PRIMARY KEY,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    name TEXT NOT NULL,
    mode TEXT NOT NULL,
    duration_min INTEGER NOT NULL CHECK (duration_min > 0),
    distance_km REAL NOT NULL CHECK (distance_km >= 0),
    cost REAL NOT NULL CHECK (cost >= 0),
    transfers INTEGER NOT NULL CHECK (transfers >= 0),
    source_label TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_routes_journey
    ON routes(origin, destination);

CREATE TABLE IF NOT EXISTS chats (
    chat_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (chat_id) REFERENCES chats(chat_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_chat_created
    ON messages(chat_id, created_at, message_id);
"""

SAMPLE_ROUTE_ROWS = (
    (
        "campus_shuttle",
        "Demo Campus",
        "Central Station",
        "Campus Shuttle Express",
        "Shuttle",
        22,
        7.5,
        20,
        0,
        "Illustrative sample data",
    ),
    (
        "bus_metro",
        "Demo Campus",
        "Central Station",
        "City Bus + Metro",
        "Bus + Metro",
        30,
        8.2,
        15,
        1,
        "Illustrative sample data",
    ),
    (
        "metro_link",
        "Demo Campus",
        "Central Station",
        "Metro Link",
        "Metro",
        26,
        7.8,
        35,
        1,
        "Illustrative sample data",
    ),
)

SEED_ROUTES = """
INSERT OR IGNORE INTO routes (
    route_id,
    origin,
    destination,
    name,
    mode,
    duration_min,
    distance_km,
    cost,
    transfers,
    source_label
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def get_connection(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    """Open a row-aware SQLite connection with foreign keys enabled."""
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(db_path: str | Path = DB_PATH) -> None:
    """Create the ROUTEWISE schema and seed the sample routes once."""
    connection = get_connection(db_path)
    try:
        connection.executescript(SCHEMA)
        connection.executemany(SEED_ROUTES, SAMPLE_ROUTE_ROWS)
        connection.commit()
    finally:
        connection.close()


def insert_chat(
    chat_id: str,
    created_at: str,
    db_path: str | Path = DB_PATH,
) -> None:
    """Insert a new anonymous chat record."""
    connection = get_connection(db_path)
    try:
        with connection:
            connection.execute(
                "INSERT INTO chats (chat_id, created_at) VALUES (?, ?)",
                (chat_id, created_at),
            )
    finally:
        connection.close()


def insert_message(
    chat_id: str,
    role: str,
    content: str,
    created_at: str,
    db_path: str | Path = DB_PATH,
) -> int:
    """Insert a message for an existing chat and return its database ID."""
    if role not in {"user", "assistant"}:
        raise ValueError("role must be 'user' or 'assistant'.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("content must be a non-empty string.")

    connection = get_connection(db_path)
    try:
        with connection:
            chat = connection.execute(
                "SELECT 1 FROM chats WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
            if chat is None:
                raise ValueError("Unknown chat ID.")

            cursor = connection.execute(
                """
                INSERT INTO messages (chat_id, role, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (chat_id, role, content, created_at),
            )
            message_id = cursor.lastrowid
        return message_id
    finally:
        connection.close()


def fetch_messages(
    chat_id: str,
    db_path: str | Path = DB_PATH,
) -> list[dict[str, str | int]]:
    """Load a chat's messages in timestamp and insertion order."""
    connection = get_connection(db_path)
    try:
        chat = connection.execute(
            "SELECT 1 FROM chats WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()
        if chat is None:
            raise ValueError("Unknown chat ID.")

        rows = connection.execute(
            """
            SELECT message_id, chat_id, role, content, created_at
            FROM messages
            WHERE chat_id = ?
            ORDER BY created_at, message_id
            """,
            (chat_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def fetch_routes(
    origin: str,
    destination: str,
    db_path: str | Path = DB_PATH,
) -> list[dict[str, str | int | float]]:
    """Fetch sample routes for one journey using bound SQL values."""
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            """
            SELECT route_id, name, mode, duration_min, distance_km, cost, transfers
            FROM routes
            WHERE origin = ? AND destination = ?
            ORDER BY route_id
            """,
            (origin, destination),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()
