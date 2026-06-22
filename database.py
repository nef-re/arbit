"""
Асинхронная работа с SQLite для логирования арбитражных сигналов.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS arbitrage_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT    NOT NULL,
    symbol          TEXT    NOT NULL,
    buy_exchange    TEXT    NOT NULL,
    sell_exchange   TEXT    NOT NULL,
    buy_price       REAL    NOT NULL,
    sell_price      REAL    NOT NULL,
    spread_percent  REAL    NOT NULL,
    work_volume     REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_arbitrage_logs_symbol_ts
ON arbitrage_logs (symbol, timestamp DESC);

CREATE TABLE IF NOT EXISTS triangular_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp           TEXT    NOT NULL,
    path                TEXT    NOT NULL,
    start_volume        REAL    NOT NULL,
    final_volume        REAL    NOT NULL,
    net_profit_percent  REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_triangular_logs_path_ts
ON triangular_logs (path, timestamp DESC);
"""


def init_db(db_path: str | None = None) -> None:
    """
    Создаёт файл БД и таблицы arbitrage_logs / triangular_logs.
    Вызывается синхронно при старте приложения.
    """
    path = db_path or config.DB_PATH
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def _insert_log_sync(
    db_path: str,
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    buy_price: float,
    sell_price: float,
    spread_percent: float,
    work_volume: float,
) -> None:
    """Синхронная вставка межбиржевой записи."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO arbitrage_logs (
                timestamp, symbol, buy_exchange, sell_exchange,
                buy_price, sell_price, spread_percent, work_volume
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                symbol,
                buy_exchange,
                sell_exchange,
                buy_price,
                sell_price,
                spread_percent,
                work_volume,
            ),
        )
        conn.commit()


def _insert_triangle_log_sync(
    db_path: str,
    path: str,
    start_volume: float,
    final_volume: float,
    net_profit_percent: float,
) -> None:
    """Синхронная вставка треугольной записи (плоская структура для JSON-экспорта)."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO triangular_logs (
                timestamp, path, start_volume, final_volume, net_profit_percent
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                path,
                start_volume,
                final_volume,
                net_profit_percent,
            ),
        )
        conn.commit()


async def log_arbitrage(
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    buy_price: float,
    sell_price: float,
    spread_percent: float,
    work_volume: float,
    db_path: str | None = None,
) -> None:
    """Асинхронная запись межбиржевого сигнала в SQLite."""
    path = db_path or config.DB_PATH
    await asyncio.to_thread(
        _insert_log_sync,
        path,
        symbol,
        buy_exchange,
        sell_exchange,
        buy_price,
        sell_price,
        spread_percent,
        work_volume,
    )


async def log_triangle_opportunity(
    path: str,
    start_volume: float,
    final_volume: float,
    net_profit_percent: float,
    db_path: str | None = None,
) -> None:
    """Асинхронная запись треугольной возможности в SQLite."""
    path_db = db_path or config.DB_PATH
    await asyncio.to_thread(
        _insert_triangle_log_sync,
        path_db,
        path,
        start_volume,
        final_volume,
        net_profit_percent,
    )
