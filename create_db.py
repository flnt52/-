"""Создание базы данных SQLite из файла database.sql."""
from pathlib import Path
import sqlite3

FOLDER = Path(__file__).resolve().parent
DB = FOLDER / 'autosalon.db'


def create_database():
    # Существующую базу не перезаписываем, чтобы не потерять изменения.
    if DB.exists():
        print('База данных уже существует:', DB.name)
        return
    try:
        with sqlite3.connect(DB) as connection:
            connection.executescript((FOLDER / 'database.sql').read_text(encoding='utf-8'))
    except Exception:
        DB.unlink(missing_ok=True)
        raise
    print('Создана база данных:', DB.name)


if __name__ == '__main__':
    create_database()
