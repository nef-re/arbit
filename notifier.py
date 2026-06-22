"""
Отправка алертов в Telegram с анти-спам фильтром (rate limiting по символу).
"""

from __future__ import annotations

import logging
import time
from typing import Dict

import aiohttp

import config

logger = logging.getLogger(__name__)

# Время последней отправки алерта по каждой торговой паре
_last_alert_time: Dict[str, float] = {}


def _can_send_alert(symbol: str) -> bool:
    """Проверяет, прошло ли достаточно времени с предыдущего алерта по этой паре."""
    now = time.monotonic()
    last = _last_alert_time.get(symbol, 0.0)
    return (now - last) >= config.ALERT_COOLDOWN_SEC


def _mark_alert_sent(symbol: str) -> None:
    _last_alert_time[symbol] = time.monotonic()


def _format_message(
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    buy_price: float,
    sell_price: float,
    spread_percent: float,
    work_volume: float,
) -> str:
    """Формирует читаемое сообщение для Telegram."""
    return (
        f"🚨 <b>Арбитраж {symbol}</b>\n\n"
        f"📈 Покупка: <b>{buy_exchange.upper()}</b> @ {buy_price:.6f}\n"
        f"📉 Продажа: <b>{sell_exchange.upper()}</b> @ {sell_price:.6f}\n"
        f"💰 Спред: <b>{spread_percent:.3f}%</b>\n"
        f"📊 Объём расчёта: {work_volume:.0f} USDT"
    )


async def send_arbitrage_alert(
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    buy_price: float,
    sell_price: float,
    spread_percent: float,
    work_volume: float,
) -> bool:
    """
    Отправляет алерт в Telegram, если не сработал rate limit.
    Возвращает True, если сообщение было отправлено.
    """
    if not config.BOT_TOKEN or not config.CHAT_ID:
        logger.warning("Telegram не настроен (BOT_TOKEN или CHAT_ID пусты), алерт пропущен")
        return False

    if not _can_send_alert(symbol):
        logger.debug("Rate limit для %s: алерт пропущен", symbol)
        return False

    text = _format_message(
        symbol, buy_exchange, sell_exchange,
        buy_price, sell_price, spread_percent, work_volume,
    )
    url = f"https://api.telegram.org/bot{config.BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status == 200:
                    _mark_alert_sent(symbol)
                    logger.info("Telegram-алерт отправлен: %s %.3f%%", symbol, spread_percent)
                    return True
                body = await resp.text()
                logger.error("Telegram API ошибка %s: %s", resp.status, body)
    except aiohttp.ClientError as exc:
        logger.error("Не удалось отправить Telegram-алерт: %s", exc)

    return False
