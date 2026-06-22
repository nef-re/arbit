"""
Цветной вывод в терминал: межбиржевой (CYAN) и треугольный (BRIGHT_GREEN) арбитраж.
В файл scanner.log пишется plain-text без ANSI-кодов.
"""

from __future__ import annotations

import logging
import sys
import time
from datetime import datetime
from typing import Dict

from colorama import Fore, Style, init

import config

init(autoreset=True)

logger = logging.getLogger(__name__)

_triangle_last_print: Dict[str, float] = {}


def _print_colored(message: str, color: str) -> None:
    """Печать в stdout с цветом (только терминал)."""
    print(color + message + Style.RESET_ALL, file=sys.stdout, flush=True)


def print_inter_exchange(message: str) -> None:
    """Межбиржевой арбитраж — голубой (CYAN)."""
    border = "=" * 40
    block = f"\n{border}\n{message}\n{border}"
    _print_colored(block, Fore.CYAN)
    logger.info("[INTER] %s", message.replace("\n", " | "))


def print_inter_exchange_line(message: str) -> None:
    """Однострочный межбиржевой лог."""
    _print_colored(message, Fore.CYAN)
    logger.info("[INTER] %s", message)


def print_triangle_opportunity(
    path: str,
    start_volume: float,
    final_volume: float,
    net_profit_percent: float,
) -> bool:
    """
    Треугольный арбитраж — ярко-зелёный.
    Rate limit: одна связка не чаще 1 раза в 10 секунд.
    Возвращает True, если сообщение выведено.
    """
    now = time.monotonic()
    last = _triangle_last_print.get(path, 0.0)
    if (now - last) < config.TRIANGLE_PRINT_COOLDOWN_SEC:
        return False

    _triangle_last_print[path] = now
    ts = datetime.now().strftime("%H:%M:%S")
    line = (
        f"[{ts}] ТРЕУГОЛЬНИК | Binance | Путь: {path} | "
        f"Старт: {start_volume:.2f} | Итог: {final_volume:.2f} | "
        f"Профит: {net_profit_percent:.2f}%"
    )
    _print_colored(line, Fore.LIGHTGREEN_EX)
    logger.info("[TRIANGLE] %s", line)
    return True
