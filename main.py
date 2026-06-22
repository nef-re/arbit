"""
Точка входа: настройка логирования, инициализация БД, запуск арбитражного сканера.
"""

from __future__ import annotations

import asyncio
import logging
import sys

import config
import database
import scanner


def setup_logging() -> None:
    """Настраивает логгер: вывод в консоль и в файл scanner.log."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Консоль
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    # Файл
    file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Уменьшаем шум от ccxt
    logging.getLogger("ccxt").setLevel(logging.WARNING)


def _warn_if_aiodns_installed() -> None:
    """aiodns на Windows часто ломает DNS в aiohttp/ccxt при рабочем curl."""
    try:
        import aiodns  # noqa: F401
    except ImportError:
        return
    logging.getLogger(__name__).warning(
        "Установлен aiodns — на Windows это может вызывать DNS-ошибки в Python. "
        "Если подключение не работает, выполните: pip uninstall aiodns"
    )


async def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)
    _warn_if_aiodns_installed()

    logger.info("=== Арбитражный сканер Binance <-> Bybit ===")
    logger.info("Пары: %s", ", ".join(config.SYMBOLS))
    logger.info("MIN_SPREAD: %.2f%% | WORK_VOLUME: %.0f USDT", config.MIN_SPREAD, config.WORK_VOLUME_USDT)

    database.init_db()
    logger.info("База данных инициализирована: %s", config.DB_PATH)

    try:
        await scanner.run_scanner()
    except asyncio.CancelledError:
        logger.info("Сканер остановлен")
    except KeyboardInterrupt:
        logger.info("Получен сигнал остановки")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
