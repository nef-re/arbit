"""
Точка входа: межбиржевой и треугольный сканеры работают параллельно.
"""

from __future__ import annotations

import asyncio
import logging
import sys

import ccxt.pro as ccxtpro

import config
import database
import scanner
import triangle_scanner
from network import create_http_session


def setup_logging() -> None:
    """Настраивает логгер: вывод в консоль и в файл scanner.log."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    logging.getLogger("ccxt").setLevel(logging.WARNING)


def _warn_if_aiodns_installed() -> None:
    try:
        import aiodns  # noqa: F401
    except ImportError:
        return
    logging.getLogger(__name__).warning(
        "Установлен aiodns — на Windows это может вызывать DNS-ошибки в Python. "
        "Если подключение не работает, выполните: pip uninstall aiodns"
    )


async def _count_triangle_routes() -> int:
    """Быстрый подсчёт валидных треугольных маршрутов до запуска WebSocket."""
    exchange = ccxtpro.binance({
        "enableRateLimit": True,
        "timeout": config.REQUEST_TIMEOUT_MS,
        "options": {"defaultType": "spot"},
        "session": create_http_session(),
    })
    try:
        await exchange.load_markets()
        return triangle_scanner.count_routes_from_markets(exchange.markets)
    finally:
        await exchange.close()


async def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)
    _warn_if_aiodns_installed()

    database.init_db()

    inter_pairs = len(config.SYMBOLS)
    triangle_routes = await _count_triangle_routes()

    logger.info("=== Арбитражный сканер ===")
    logger.info("Межбиржевых пар (Binance <-> Bybit): %d — %s", inter_pairs, ", ".join(config.SYMBOLS))
    logger.info("Валидных треугольных маршрутов (Binance spot): %d", triangle_routes)
    logger.info(
        "Пороги: MIN_SPREAD=%.2f%% | MIN_TRIANGLE_PROFIT=%.2f%% | "
        "объёмы: %.0f / %.0f USDT",
        config.MIN_SPREAD,
        config.MIN_TRIANGLE_PROFIT,
        config.WORK_VOLUME_USDT,
        config.TRIANGLE_VOLUME_USDT,
    )
    logger.info("База данных: %s", config.DB_PATH)

    try:
        await asyncio.gather(
            scanner.run_inter_exchange_scanner(),
            triangle_scanner.run_triangle_scanner(),
        )
    except asyncio.CancelledError:
        logger.info("Сканеры остановлены")
    except KeyboardInterrupt:
        logger.info("Получен сигнал остановки")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
