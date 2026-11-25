"""Простой локальный сайт автосалона. Только стандартная библиотека Python."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from string import Template
from html import escape
from contextlib import closing
import sqlite3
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
    def send_page(self, title, content, status=200):
        html = render('layout.html', title=safe(title), content=content)
        self.respond(html.encode('utf-8'), 'text/html; charset=utf-8', status)

    def respond(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location='/'):
        self.send_response(303)
        self.send_header('Location', location)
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
            rows += f'''<tr><td>{car_id}</td><td>{safe(car['brand'])}</td>
                <td>{safe(car['model'])}</td><td>{car['year']}</td>
                <td>{safe(car['color'])}</td><td>{price}</td>
                <td><a href="/edit?id={car_id}">Изменить</a>
                <form class="inline" method="post" action="/delete?id={car_id}"
                onsubmit="return confirm('Удалить автомобиль?');">
                <button type="submit">Удалить</button></form></td></tr>'''
        if not rows:
            rows = '<tr><td colspan="7">Автомобили не найдены.</td></tr>'
        self.send_page('Каталог', render('catalog.html', count=len(cars), query=safe(query), rows=rows))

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
        content = render('car_form.html', heading=heading, action=action, options=options,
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
        self.send_page('Марки', render('brands.html', rows=rows,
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
        url = urlparse(self.path)
        data = parse_qs(url.query)
        car_id = first(data, 'id')
        if url.path == '/':
            self.catalog(first(data, 'q'))
        elif url.path == '/add':
            self.car_form()
        elif url.path == '/edit' and car_id.isascii() and car_id.isdecimal() and len(car_id) <= 18:
            self.car_form(int(car_id))
        elif url.path == '/brands':
            self.brands()
        elif url.path == '/style.css':
            self.respond((FOLDER / 'static' / 'style.css').read_bytes(), 'text/css; charset=utf-8')
        else:
            self.not_found()

    def do_POST(self):
        url = urlparse(self.path)
        car_id = first(parse_qs(url.query), 'id')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 <= length <= 20000:
                raise ValueError
            data = parse_qs(self.rfile.read(length).decode('utf-8'), keep_blank_values=True)
        except (ValueError, UnicodeError):
            return self.send_page('Ошибка', '<p>Некорректные данные формы.</p>', 400)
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
    address = ('127.0.0.1', 8000)
    with HTTPServer(address, Site) as server:
        print('Сайт запущен: http://localhost:8000')
        print('Для остановки нажмите Ctrl+C.')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('\nСайт остановлен.')
