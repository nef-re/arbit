"""
Ядро арбитражного сканера: WebSocket-стаканы через ccxt.pro и расчёт VWAP-спреда.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable, Awaitable, Dict, List, Optional, Tuple

import ccxt.pro as ccxtpro

import config
import database
import notifier
from network import create_http_session

logger = logging.getLogger(__name__)

# Имена бирж в конфигурации
EXCHANGE_BINANCE = "binance"
EXCHANGE_BYBIT = "bybit"

EXCHANGES = (EXCHANGE_BINANCE, EXCHANGE_BYBIT)


@dataclass
class SpreadOpportunity:
    """Найденная арбитражная возможность."""

    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float
    sell_price: float
    spread_percent: float
    base_amount: float


def calc_avg_buy_from_asks(
    asks: List[List[float]],
    volume_usdt: float,
) -> Optional[Tuple[float, float]]:
    """
    Рассчитывает среднюю цену покупки (VWAP) по стороне asks для заданного объёма в USDT.

    Проходит ордер за ордером вглубь стакана, пока не наберёт volume_usdt.
    Возвращает (средняя_цена, количество_базы) или None, если ликвидности недостаточно.
    """
    remaining_usdt = volume_usdt
    total_base = 0.0
    total_cost = 0.0

    for price, amount in asks:
        level_usdt = price * amount
        if level_usdt >= remaining_usdt:
            base_bought = remaining_usdt / price
            total_base += base_bought
            total_cost += remaining_usdt
            remaining_usdt = 0.0
            break

        total_base += amount
        total_cost += level_usdt
        remaining_usdt -= level_usdt

    if remaining_usdt > 0 or total_base <= 0:
        return None

    return total_cost / total_base, total_base


def calc_avg_sell_to_bids(
    bids: List[List[float]],
    base_amount: float,
) -> Optional[float]:
    """
    Рассчитывает среднюю цену продажи (VWAP) по стороне bids для заданного объёма базы.

    Проходит ордер за ордером вглубь стакана, пока не продаст base_amount монет.
    Возвращает среднюю цену или None, если ликвидности недостаточно.
    """
    remaining_base = base_amount
    total_usdt = 0.0

    for price, amount in bids:
        if amount >= remaining_base:
            total_usdt += remaining_base * price
            remaining_base = 0.0
            break

        total_usdt += amount * price
        remaining_base -= amount

    if remaining_base > 0 or base_amount <= 0:
        return None

    return total_usdt / base_amount


def calc_spread_direction(
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    buy_asks: List[List[float]],
    sell_bids: List[List[float]],
    volume_usdt: float,
) -> Optional[SpreadOpportunity]:
    """
    Рассчитывает спред в одном направлении:
    покупка на buy_exchange (asks) -> продажа на sell_exchange (bids).
    """
    buy_result = calc_avg_buy_from_asks(buy_asks, volume_usdt)
    if buy_result is None:
        return None

    avg_buy_price, base_amount = buy_result
    avg_sell_price = calc_avg_sell_to_bids(sell_bids, base_amount)
    if avg_sell_price is None:
        return None

    spread_percent = (avg_sell_price - avg_buy_price) / avg_buy_price * 100.0

    return SpreadOpportunity(
        symbol=symbol,
        buy_exchange=buy_exchange,
        sell_exchange=sell_exchange,
        buy_price=avg_buy_price,
        sell_price=avg_sell_price,
        spread_percent=spread_percent,
        base_amount=base_amount,
    )


class OrderBookStore:
    """Потокобезопасное хранилище последних стаканов по бирже и символу."""

    def __init__(self) -> None:
        self._books: Dict[str, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def update(self, exchange_id: str, symbol: str, orderbook: dict) -> None:
        async with self._lock:
            self._books.setdefault(exchange_id, {})[symbol] = orderbook

    async def get_pair(
        self,
        symbol: str,
        exchange_a: str,
        exchange_b: str,
    ) -> Tuple[Optional[dict], Optional[dict]]:
        async with self._lock:
            book_a = self._books.get(exchange_a, {}).get(symbol)
            book_b = self._books.get(exchange_b, {}).get(symbol)
            return book_a, book_b


def _build_exchange_config(exchange_id: str) -> dict:
    """Формирует конфиг ccxt.pro для биржи с опциональными API-ключами."""
    base = {
        "enableRateLimit": True,
        "timeout": config.REQUEST_TIMEOUT_MS,
    }

    if exchange_id == EXCHANGE_BINANCE:
        return {
            **base,
            "apiKey": config.BINANCE_API_KEY,
            "secret": config.BINANCE_API_SECRET,
            "options": {"defaultType": "spot"},
        }

    if exchange_id == EXCHANGE_BYBIT:
        return {
            **base,
            "apiKey": config.BYBIT_API_KEY,
            "secret": config.BYBIT_API_SECRET,
            "options": {
                "defaultType": "spot",
                "fetchMarkets": ["spot"],
            },
        }

    raise ValueError(f"Неизвестная биржа: {exchange_id}")


def create_exchange(exchange_id: str) -> ccxtpro.Exchange:
    """Создаёт экземпляр ccxt.pro для указанной биржи."""
    cfg = _build_exchange_config(exchange_id)
    cfg["session"] = create_http_session()
    exchange_class = getattr(ccxtpro, exchange_id)
    return exchange_class(cfg)


async def _close_exchange(exchange: Optional[ccxtpro.Exchange]) -> None:
    if exchange is None:
        return
    try:
        await exchange.close()
    except Exception as exc:
        logger.debug("Ошибка при закрытии соединения: %s", exc)


def _log_exchange_error(exchange_id: str, exc: Exception) -> None:
    """Подробный лог ошибки подключения / REST / WebSocket."""
    logger.warning(
        "[%s] %s: %s. Переподключение через %.0f с...",
        exchange_id,
        type(exc).__name__,
        exc,
        config.RECONNECT_DELAY_SEC,
    )


async def _watch_symbol_loop(
    exchange_id: str,
    exchange: ccxtpro.Exchange,
    symbol: str,
    store: OrderBookStore,
    on_update: Callable[[str], Awaitable[None]],
) -> None:
    """Подписка на один символ через общий экземпляр биржи."""
    while True:
        orderbook = await exchange.watch_order_book(symbol, limit=config.ORDER_BOOK_LIMIT)
        await store.update(exchange_id, symbol, orderbook)
        await on_update(symbol)


async def run_exchange(
    exchange_id: str,
    symbols: List[str],
    store: OrderBookStore,
    on_update: Callable[[str], Awaitable[None]],
) -> None:
    """
    Один экземпляр биржи на все символы: load_markets() вызывается один раз,
    затем параллельные watch_order_book для каждой пары.
    """
    while True:
        exchange: Optional[ccxtpro.Exchange] = None
        try:
            exchange = create_exchange(exchange_id)
            await exchange.load_markets()
            logger.info(
                "[%s] Подключено: %d рынков, WebSocket для %s",
                exchange_id,
                len(exchange.markets),
                ", ".join(symbols),
            )

            await asyncio.gather(
                *[
                    _watch_symbol_loop(exchange_id, exchange, symbol, store, on_update)
                    for symbol in symbols
                ]
            )

        except asyncio.CancelledError:
            await _close_exchange(exchange)
            logger.info("[%s] Остановка", exchange_id)
            raise

        except Exception as exc:
            _log_exchange_error(exchange_id, exc)
            await _close_exchange(exchange)
            await asyncio.sleep(config.RECONNECT_DELAY_SEC)


async def handle_spread_check(
    symbol: str,
    store: OrderBookStore,
) -> None:
    """
    Проверяет спред в обе стороны (Binance->Bybit и Bybit->Binance)
    и при превышении порога логирует + отправляет алерт.
    """
    book_binance, book_bybit = await store.get_pair(
        symbol, EXCHANGE_BINANCE, EXCHANGE_BYBIT,
    )
    if book_binance is None or book_bybit is None:
        return

    opportunities: List[SpreadOpportunity] = []

    opp1 = calc_spread_direction(
        symbol,
        EXCHANGE_BINANCE,
        EXCHANGE_BYBIT,
        book_binance["asks"],
        book_bybit["bids"],
        config.WORK_VOLUME_USDT,
    )
    if opp1 is not None:
        opportunities.append(opp1)

    opp2 = calc_spread_direction(
        symbol,
        EXCHANGE_BYBIT,
        EXCHANGE_BINANCE,
        book_bybit["asks"],
        book_binance["bids"],
        config.WORK_VOLUME_USDT,
    )
    if opp2 is not None:
        opportunities.append(opp2)

    for opp in opportunities:
        if opp.spread_percent < config.MIN_SPREAD:
            continue

        logger.info(
            "СПРЕД %s: %s -> %s | buy=%.6f sell=%.6f spread=%.3f%%",
            opp.symbol,
            opp.buy_exchange,
            opp.sell_exchange,
            opp.buy_price,
            opp.sell_price,
            opp.spread_percent,
        )

        await database.log_arbitrage(
            symbol=opp.symbol,
            buy_exchange=opp.buy_exchange,
            sell_exchange=opp.sell_exchange,
            buy_price=opp.buy_price,
            sell_price=opp.sell_price,
            spread_percent=opp.spread_percent,
            work_volume=config.WORK_VOLUME_USDT,
        )

        await notifier.send_arbitrage_alert(
            symbol=opp.symbol,
            buy_exchange=opp.buy_exchange,
            sell_exchange=opp.sell_exchange,
            buy_price=opp.buy_price,
            sell_price=opp.sell_price,
            spread_percent=opp.spread_percent,
            work_volume=config.WORK_VOLUME_USDT,
        )


async def run_scanner() -> None:
    """Запускает по одному подключению на биржу (Binance и Bybit)."""
    store = OrderBookStore()

    last_check: Dict[str, float] = {}
    check_lock = asyncio.Lock()

    async def on_orderbook_update(symbol: str) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        async with check_lock:
            if now - last_check.get(symbol, 0) < 0.1:
                return
            last_check[symbol] = now
        await handle_spread_check(symbol, store)

    tasks = [
        asyncio.create_task(
            run_exchange(exchange_id, config.SYMBOLS, store, on_orderbook_update),
            name=f"exchange_{exchange_id}",
        )
        for exchange_id in EXCHANGES
    ]

    logger.info(
        "Сканер запущен: пары=%s, MIN_SPREAD=%.2f%%, объём=%.0f USDT, timeout=%d ms",
        config.SYMBOLS,
        config.MIN_SPREAD,
        config.WORK_VOLUME_USDT,
        config.REQUEST_TIMEOUT_MS,
    )

    await asyncio.gather(*tasks)
