"""Создание или обновление базы данных SQLite."""
from pathlib import Path
import sqlite3

FOLDER = Path(__file__).resolve().parent
DB = FOLDER / 'autosalon.db'


def create_database():
    new_database = not DB.exists()
    try:
        with sqlite3.connect(DB) as connection:
            if new_database:
                connection.executescript(
                    (FOLDER / 'database.sql').read_text(encoding='utf-8')
                )
            # При обновлении добавляются только новые таблицы.
            connection.executescript(
                (FOLDER / 'auth_schema.sql').read_text(encoding='utf-8')
            )
    except Exception:
        if new_database:
            DB.unlink(missing_ok=True)
        raise
    print('База данных готова:', DB.name)


if __name__ == '__main__':
    create_database()
