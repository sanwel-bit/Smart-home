import sqlite3

DB_NAME = "smarthome.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT NOT NULL,
                temperature REAL NOT NULL,
                humidity REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                room TEXT NOT NULL,
                is_on INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                level TEXT DEFAULT 'info',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # НАСТРОЙКА:Стартовый список кнопок на экране
        # Формат: ("Название кнопки", "Помещение", 0 или 1 — выкл/вкл по умолчанию).
       
        count = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        if count == 0:
            conn.executemany(
                "INSERT INTO devices (name, room, is_on) VALUES (?, ?, ?)",
                [
                    ("Котёл отопления", "Котельная", 1),
                    ("Свет во дворе", "Улица", 0),
                    ("Тёплый пол", "Гараж", 0),
                    ("Ворота / Насос", "Участок", 0),
                ],
            )
