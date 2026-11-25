-- Создание таблиц и добавление начальных данных.
PRAGMA foreign_keys = ON;

CREATE TABLE brands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE cars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand_id INTEGER NOT NULL,
    model TEXT NOT NULL,
    year INTEGER NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    price INTEGER NOT NULL CHECK (price > 0),
    color TEXT NOT NULL,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

INSERT INTO brands (id, name) VALUES
    (1, 'Toyota'), (2, 'BMW'), (3, 'Hyundai'),
    (4, 'Lada'), (5, 'Kia'), (6, 'Volkswagen');

INSERT INTO cars (brand_id, model, year, price, color) VALUES
    (1, 'Camry', 2020, 2450000, 'Белый'),
    (2, '320i', 2019, 2850000, 'Чёрный'),
    (3, 'Solaris', 2021, 1450000, 'Серый'),
    (4, 'Vesta', 2023, 1390000, 'Синий'),
    (5, 'Rio', 2020, 1550000, 'Красный'),
    (6, 'Polo', 2022, 1780000, 'Серебристый');
