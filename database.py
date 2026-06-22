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
"""


def init_db(db_path: str | None = None) -> None:
    """
    Создаёт файл БД и таблицу arbitrage_logs, если они ещё не существуют.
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
    """Синхронная вставка записи (вызывается из потока через asyncio.to_thread)."""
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
    """
    Асинхронная запись арбитражного сигнала в SQLite.
    Блокирующий I/O выполняется в отдельном потоке, не блокируя event loop.
    """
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
