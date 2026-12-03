"""Простой локальный сайт автосалона. Только стандартная библиотека Python."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from string import Template
from html import escape
from contextlib import closing
import sqlite3
import hmac
import secrets
import os
from http.cookies import SimpleCookie, CookieError
import auth
from create_db import DB, create_database

FOLDER = Path(__file__).resolve().parent


def connect():
    """Открываем соединение с SQLite."""
    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def render(filename, **values):
    """Подставляем данные в HTML-шаблон."""
    template = (FOLDER / 'templates' / filename).read_text(encoding='utf-8')
    return Template(template).substitute(values)


def safe(value):
    return escape(str(value), quote=True)


def first(data, key):
    return data.get(key, [''])[0].strip()


class Site(BaseHTTPRequestHandler):
    def begin_request(self):
        # Cookie содержит случайный ключ сессии, а не пароль или логин.
        self.cookies = SimpleCookie()
        try:
            self.cookies.load(self.headers.get('Cookie', ''))
        except CookieError:
            self.cookies = SimpleCookie()
        self.pending_cookies = []
        self.session = self.cookie('auto_session')
        self.csrf = self.cookie('auto_csrf')
        self.valid_csrf_cookie = len(self.csrf) == 43 and all(
            c.isascii() and (c.isalnum() or c in '-_') for c in self.csrf
        )
        if not self.valid_csrf_cookie:
            self.csrf = secrets.token_urlsafe(32)
            self.set_cookie('auto_csrf', self.csrf, auth.SESSION_SECONDS)
        with closing(connect()) as db:
            self.user = auth.get_user(db, self.session)

    def cookie(self, name):
        return self.cookies[name].value if name in self.cookies else ''

    def set_cookie(self, name, value, max_age):
        cookie = SimpleCookie()
        cookie[name] = value
        cookie[name]['path'] = '/'
        cookie[name]['httponly'] = True
        cookie[name]['samesite'] = 'Lax'
        cookie[name]['max-age'] = max_age
        # В Codespaces браузер работает через HTTPS-прокси.
        if self.headers.get('X-Forwarded-Proto', '').lower() == 'https' or os.environ.get('CODESPACES') == 'true':
            cookie[name]['secure'] = True
        self.pending_cookies.append(cookie[name].OutputString())

    def send_cookies(self):
        for cookie in self.pending_cookies:
            self.send_header('Set-Cookie', cookie)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')

    def csrf_field(self):
        return f'<input type="hidden" name="csrf" value="{safe(self.csrf)}">'

    def require_login(self):
        if self.user:
            return True
        self.redirect('/login')
        return False

    def auth_form(self, mode, error='', username='', status=200, notice=''):
        if self.user:
            return self.redirect('/')
        register = mode == 'register'
        title = 'Регистрация' if register else 'Вход в аккаунт'
        confirm = (
            '<label for="confirm">Повтори пароль</label>'
            '<input id="confirm" type="password" name="confirm" autocomplete="new-password" '
            'minlength="8" maxlength="128" required>'
        ) if register else ''
        footer = ('Уже есть аккаунт? <a href="/login">Войти</a>' if register else
                  'Нет аккаунта? <a href="/register">Зарегистрироваться</a>')
        content = render('auth.html', heading=title, action='/' + mode,
                         csrf=self.csrf_field(), username=safe(username), confirm=confirm,
                         autocomplete='new-password' if register else 'current-password',
                         button='Создать аккаунт' if register else 'Войти',
                         description='Заполни форму, чтобы создать аккаунт.' if register else
                                     'Войди, чтобы управлять каталогом автомобилей.',
                         error=f'<p class="error">{safe(error)}</p>' if error else '', footer=footer,
                         notice=f'<p class="success">{safe(notice)}</p>' if notice else '')
        self.send_page(title, content, status)

    def register(self, data):
        if self.user:
            return self.redirect('/')
        username = first(data, 'username')
        password = data.get('password', [''])[0]
        confirm = data.get('confirm', [''])[0]
        if password != confirm:
            return self.auth_form('register', 'Пароли не совпадают.', username, 400)
        with closing(connect()) as db, db:
            error = auth.register_user(db, username, password)
        if error:
            return self.auth_form('register', error, username, 400)
        self.redirect('/login?registered=1')

    def login(self, data):
        if self.user:
            return self.redirect('/')
        username = first(data, 'username')
        password = data.get('password', [''])[0]
        with closing(connect()) as db, db:
            user = auth.authenticate(db, username, password)
            if user:
                auth.end_session(db, self.session)
                token = auth.create_session(db, user['id'])
        if not user:
            return self.auth_form('login', 'Неверный логин или пароль.', username, 401)
        self.set_cookie('auto_session', token, auth.SESSION_SECONDS)
        self.redirect('/')

    def logout(self):
        with closing(connect()) as db, db:
            auth.end_session(db, self.session)
        self.set_cookie('auto_session', '', 0)
        self.redirect('/')

    def profile(self):
        if not self.require_login():
            return
        self.send_page('Личный кабинет', render('profile.html',
                       username=safe(self.user['username']), user_id=self.user['id'],
                       created=safe(self.user['created_at']), csrf=self.csrf_field()))

    def send_page(self, title, content, status=200):
        if self.user:
            account = (f'<a class="account" href="/profile">{safe(self.user["username"])}</a>'
                       f'<form class="inline" method="post" action="/logout">{self.csrf_field()}'
                       '<button class="nav-button" type="submit">Выйти</button></form>')
            add_link = '<a href="/add">Добавить авто</a>'
        else:
            account = '<a href="/login">Войти</a><a class="button small" href="/register">Регистрация</a>'
            add_link = ''
        html = render('layout.html', title=safe(title), content=content,
                      account=account, add_link=add_link)
        self.respond(html.encode('utf-8'), 'text/html; charset=utf-8', status)

    def respond(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_cookies()
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location='/'):
        self.send_response(303)
        self.send_header('Location', location)
        self.send_cookies()
        self.end_headers()

    def not_found(self):
        self.send_page('Не найдено', '<h2>Запись или страница не найдена</h2><a href="/">В каталог</a>', 404)

    def get_car(self, car_id):
        with closing(connect()) as db:
            return db.execute('SELECT * FROM cars WHERE id = ?', (car_id,)).fetchone()

    def catalog(self, query):
        # JOIN соединяет автомобили с таблицей марок.
        with closing(connect()) as db:
            cars = db.execute('''
                SELECT cars.id, brands.name AS brand, cars.model, cars.year,
                       cars.color, cars.price
                FROM cars JOIN brands ON cars.brand_id = brands.id
                ORDER BY cars.id
            ''').fetchall()
        # casefold позволяет искать без учёта регистра, в том числе по-русски.
        cars = [car for car in cars if query.casefold() in
                (car['brand'] + ' ' + car['model']).casefold()]
        rows = ''
        for car in cars:
            car_id = car['id']
            price = f"{car['price']:,}".replace(',', ' ')
            actions = (
                f'<td><div class="actions"><a class="edit" href="/edit?id={car_id}">Изменить</a>'
                f'<form class="inline" method="post" action="/delete?id={car_id}" '
                f"""onsubmit="return confirm('Удалить автомобиль?');">"""
                f'{self.csrf_field()}<button class="danger" type="submit">Удалить</button></form></div></td>'
            ) if self.user else ''
            rows += f'''<tr><td class="muted">{car_id}</td>
                <td><strong>{safe(car['brand'])}</strong></td><td>{safe(car['model'])}</td>
                <td><span class="year">{car['year']}</span></td>
                <td>{safe(car['color'])}</td><td class="price">{price} ₽</td>{actions}</tr>'''
        if not rows:
            rows = f'<tr><td colspan="{7 if self.user else 6}" class="empty">Автомобили не найдены.</td></tr>'
        cta = ('<a class="button" href="/add">+ Добавить автомобиль</a>' if self.user else
               '<a class="button" href="/login">Войти в аккаунт</a>')
        hint = '' if self.user else '<p class="hint">Для добавления и изменения автомобилей войди в аккаунт.</p>'
        self.send_page('Каталог', render('catalog.html', count=len(cars), query=safe(query), rows=rows,
                       action_header='<th>Действия</th>' if self.user else '', cta=cta, hint=hint))

    def car_form(self, car_id=None, values=None, error=''):
        if values is None:
            values = self.get_car(car_id) if car_id is not None else {}
            if values is None:
                return self.not_found()
            values = dict(values)
        with closing(connect()) as db:
            brands = db.execute('SELECT * FROM brands ORDER BY name').fetchall()
        options = '<option value="">Выберите марку</option>'
        for brand in brands:
            selected = ' selected' if str(brand['id']) == str(values.get('brand_id', '')) else ''
            options += f'<option value="{brand["id"]}"{selected}>{safe(brand["name"])}</option>'
        heading = 'Редактирование автомобиля' if car_id is not None else 'Добавление автомобиля'
        action = f'/edit?id={car_id}' if car_id is not None else '/add'
        content = render('car_form.html', heading=heading, action=action, options=options, csrf=self.csrf_field(),
                         error=f'<p class="error">{safe(error)}</p>' if error else '',
                         **{key: safe(values.get(key, '')) for key in ('model', 'year', 'color', 'price')})
        self.send_page(heading, content, 400 if error else 200)

    def save_car(self, data, car_id=None):
        # INSERT добавляет запись, UPDATE изменяет существующую.
        values = {key: first(data, key) for key in ('brand_id', 'model', 'year', 'color', 'price')}
        if car_id is not None and self.get_car(car_id) is None:
            return self.not_found()
        try:
            brand_id, year, price = (int(values[key]) for key in ('brand_id', 'year', 'price'))
            model, color = values['model'], values['color']
            if not (model and color and len(model) <= 100 and len(color) <= 100
                    and 1900 <= year <= 2100 and 0 < price <= 1000000000000):
                raise ValueError
            with closing(connect()) as db, db:
                if car_id is None:
                    db.execute('INSERT INTO cars (brand_id, model, year, price, color) VALUES (?, ?, ?, ?, ?)',
                               (brand_id, model, year, price, color))
                else:
                    db.execute('UPDATE cars SET brand_id=?, model=?, year=?, price=?, color=? WHERE id=?',
                               (brand_id, model, year, price, color, car_id))
        except (ValueError, OverflowError, sqlite3.IntegrityError):
            return self.car_form(car_id, values, 'Проверьте марку, модель, год, цвет и цену.')
        self.redirect()

    def brands(self, error=''):
        with closing(connect()) as db:
            brands = db.execute('SELECT * FROM brands ORDER BY id').fetchall()
        rows = ''.join(f'<tr><td>{brand["id"]}</td><td>{safe(brand["name"])}</td></tr>' for brand in brands)
        form = render('brand_form.html', csrf=self.csrf_field()) if self.user else ''
        self.send_page('Марки', render('brands.html', rows=rows, form=form,
                       error=f'<p class="error">{safe(error)}</p>' if error else ''), 400 if error else 200)

    def add_brand(self, data):
        name = first(data, 'name')
        if not name or len(name) > 100:
            return self.brands('Введите название марки.')
        try:
            with closing(connect()) as db, db:
                existing = db.execute('SELECT name FROM brands').fetchall()
                if any(row['name'].casefold() == name.casefold() for row in existing):
                    return self.brands('Такая марка уже существует.')
                db.execute('INSERT INTO brands (name) VALUES (?)', (name,))
        except sqlite3.IntegrityError:
            return self.brands('Такая марка уже существует.')
        self.redirect('/brands')

    def do_GET(self):
        self.begin_request()
        url = urlparse(self.path)
        data = parse_qs(url.query)
        car_id = first(data, 'id')
        if url.path == '/':
            self.catalog(first(data, 'q'))
        elif url.path == '/register':
            self.auth_form('register')
        elif url.path == '/login':
            if first(data, 'registered') == '1':
                self.auth_form('login', notice='Аккаунт создан. Теперь войди с логином и паролем.')
            else:
                self.auth_form('login')
        elif url.path == '/profile':
            self.profile()
        elif url.path == '/add':
            if self.require_login():
                self.car_form()
        elif url.path == '/edit' and car_id.isascii() and car_id.isdecimal() and len(car_id) <= 18:
            if self.require_login():
                self.car_form(int(car_id))
        elif url.path == '/brands':
            self.brands()
        elif url.path == '/style.css':
            self.respond((FOLDER / 'static' / 'style.css').read_bytes(), 'text/css; charset=utf-8')
        else:
            self.not_found()

    def do_POST(self):
        self.begin_request()
        url = urlparse(self.path)
        car_id = first(parse_qs(url.query), 'id')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 <= length <= 20000:
                raise ValueError
            data = parse_qs(self.rfile.read(length).decode('utf-8'), keep_blank_values=True)
        except (ValueError, UnicodeError):
            return self.send_page('Ошибка', '<p>Некорректные данные формы.</p>', 400)
        csrf = first(data, 'csrf')
        if not self.valid_csrf_cookie or not csrf.isascii() or not hmac.compare_digest(csrf, self.csrf):
            return self.send_page('Ошибка', '<p class="error">Форма устарела. Обнови страницу и попробуй снова.</p><a href="/">В каталог</a>', 403)
        if url.path == '/register':
            return self.register(data)
        if url.path == '/login':
            return self.login(data)
        if not self.require_login():
            return
        if url.path == '/logout':
            return self.logout()
        if url.path == '/add':
            self.save_car(data)
        elif url.path == '/brands':
            self.add_brand(data)
        elif url.path in ('/edit', '/delete') and car_id.isascii() and car_id.isdecimal() and len(car_id) <= 18:
            car_id = int(car_id)
            if url.path == '/edit':
                self.save_car(data, car_id)
            else:
                # DELETE удаляет запись из таблицы cars.
                with closing(connect()) as db, db:
                    db.execute('DELETE FROM cars WHERE id = ?', (car_id,))
                self.redirect()
        else:
            self.not_found()


if __name__ == '__main__':
    create_database()
    address = ('127.0.0.1', int(os.environ.get('PORT', '8000')))
    with HTTPServer(address, Site) as server:
        print(f'Сайт запущен: http://localhost:{address[1]}')
        print('Для остановки нажмите Ctrl+C.')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('\nСайт остановлен.')
