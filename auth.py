"""Регистрация, проверка пароля и сессии. Без сторонних библиотек."""
import hashlib
import hmac
import secrets
import sqlite3
import time

SESSION_SECONDS = 7 * 24 * 60 * 60


def hash_password(password, salt):
    # Пароль не хранится открытым текстом. Соль уникальна для каждого пользователя.
    return hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), bytes.fromhex(salt), 600_000
    ).hex()


def register_user(db, username, password):
    if not 3 <= len(username) <= 30 or not all(
        c.isalnum() or c in '_-' for c in username
    ):
        return 'Логин: от 3 до 30 букв, цифр, дефисов или подчёркиваний.'
    if not 8 <= len(password) <= 128:
        return 'Пароль должен содержать от 8 до 128 символов.'
    salt = secrets.token_hex(16)
    try:
        db.execute(
            'INSERT INTO users (username, username_key, password_hash, salt) VALUES (?, ?, ?, ?)',
            (username, username.casefold(), hash_password(password, salt), salt)
        )
    except sqlite3.IntegrityError:
        return 'Этот логин уже занят.'
    return None


def authenticate(db, username, password):
    if not 8 <= len(password) <= 128:
        return None
    user = db.execute('SELECT * FROM users WHERE username_key = ?',
                      (username.casefold(),)).fetchone()
    salt = user['salt'] if user else '0' * 32
    candidate = hash_password(password, salt)
    expected = user['password_hash'] if user else '0' * 64
    return user if hmac.compare_digest(candidate, expected) else None


def token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def create_session(db, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
    db.execute('INSERT INTO sessions VALUES (?, ?, ?)',
               (token_hash(token), user_id, now + SESSION_SECONDS))
    return token


def get_user(db, token):
    if not token or len(token) > 100:
        return None
    return db.execute('''
        SELECT users.id, users.username, users.created_at
        FROM sessions JOIN users ON sessions.user_id = users.id
        WHERE sessions.token_hash = ? AND sessions.expires_at > ?
    ''', (token_hash(token), int(time.time()))).fetchone()


def end_session(db, token):
    if token:
        db.execute('DELETE FROM sessions WHERE token_hash = ?', (token_hash(token),))
