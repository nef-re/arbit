"""
Внутрибиржевой (треугольный) арбитраж на споте Binance.
Маршруты: QUOTE1 -> ALTCOIN -> QUOTE2 -> QUOTE1
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable, Dict, List, Optional, Set

import ccxt.pro as ccxtpro

import config
import database
import orderbook
import terminal_output
from network import create_http_session
from scanner import EXCHANGE_BINANCE, _close_exchange, _log_exchange_error, create_exchange

logger = logging.getLogger(__name__)

STABLE_QUOTES = frozenset({"USDT", "FDUSD", "USDC", "BUSD"})


@dataclass(frozen=True)
class TriangleLeg:
    """Один шаг конвертации в треугольнике."""

    symbol: str
    side: str  # 'buy' | 'sell'
    spend_coin: str
    receive_coin: str


@dataclass
class TriangleRoute:
    """Кольцевой маршрут QUOTE1 -> ALT -> QUOTE2 -> QUOTE1."""

    path: str
    quote_start: str
    legs: List[TriangleLeg]
    symbols: Set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if not self.symbols:
            object.__setattr__(self, "symbols", {leg.symbol for leg in self.legs})


@dataclass
class TriangleResult:
    path: str
    start_volume: float
    final_volume: float
    net_profit_percent: float


class TriangleOrderBookStore:
    """Хранилище стаканов для треугольного сканера (отдельно от межбиржевого)."""

    def __init__(self) -> None:
        self._books: Dict[str, Any] = {}
        self._lock = asyncio.Lock()

    async def update(self, symbol: str, orderbook: dict) -> None:
        async with self._lock:
            self._books[symbol] = orderbook

    async def get(self, symbol: str) -> Optional[dict]:
        async with self._lock:
            return self._books.get(symbol)

    async def snapshot(self) -> Dict[str, Any]:
        async with self._lock:
            return dict(self._books)


def _is_active_spot_market(market: dict) -> bool:
    return bool(market.get("active", True) and market.get("spot", True))


def resolve_leg(
    spend_coin: str,
    receive_coin: str,
    markets: Dict[str, dict],
) -> Optional[TriangleLeg]:
    """
    Находит торговую пару и сторону стакана для конвертации spend -> receive.
    buy: тратим quote, получаем base (пара BASE/QUOTE).
    sell: тратим base, получаем quote (пара BASE/QUOTE).
    """
    direct = f"{receive_coin}/{spend_coin}"
    if direct in markets and _is_active_spot_market(markets[direct]):
        return TriangleLeg(direct, "buy", spend_coin, receive_coin)

    reverse = f"{spend_coin}/{receive_coin}"
    if reverse in markets and _is_active_spot_market(markets[reverse]):
        return TriangleLeg(reverse, "sell", spend_coin, receive_coin)

    return None


def build_triangle_routes(markets: Dict[str, dict]) -> List[TriangleRoute]:
    """
    Генерирует все валидные кольца QUOTE1 -> ALTCOIN -> QUOTE2 -> QUOTE1.
    Отбрасывает маршруты, где любая из трёх пар отсутствует на Binance.
    """
    routes: List[TriangleRoute] = []
    seen_paths: Set[str] = set()

    for quote1 in config.QUOTE_COINS:
        for alt in config.ALTCOINS:
            if alt in (quote1,):
                continue
            for quote2 in config.QUOTE_COINS:
                if quote2 == quote1 or alt == quote2:
                    continue

                leg1 = resolve_leg(quote1, alt, markets)
                leg2 = resolve_leg(alt, quote2, markets)
                leg3 = resolve_leg(quote2, quote1, markets)
                if not leg1 or not leg2 or not leg3:
                    continue

                path = f"{quote1}->{alt}->{quote2}->{quote1}"
                if path in seen_paths:
                    continue
                seen_paths.add(path)

                routes.append(
                    TriangleRoute(
                        path=path,
                        quote_start=quote1,
                        legs=[leg1, leg2, leg3],
                    )
                )

    return routes


def _apply_fee(amount: float, fee: float) -> float:
    return amount * (1.0 - fee)


def _get_usdt_reference_price(
    coin: str,
    books: Dict[str, Any],
    markets: Dict[str, dict],
) -> Optional[float]:
    """Цена coin в USDT для пересчёта стартового объёма."""
    if coin in STABLE_QUOTES:
        return 1.0

    pair = f"{coin}/USDT"
    if pair in markets:
        book = books.get(pair)
        if book and book.get("bids"):
            return book["bids"][0][0]

    pair_rev = f"USDT/{coin}"
    if pair_rev in markets:
        book = books.get(pair_rev)
        if book and book.get("asks"):
            return 1.0 / book["asks"][0][0]

    pair_fd = f"{coin}/FDUSD"
    if pair_fd in markets:
        book = books.get(pair_fd)
        if book and book.get("bids"):
            return book["bids"][0][0]

    return None


def get_start_amount(
    quote_coin: str,
    books: Dict[str, Any],
    markets: Dict[str, dict],
) -> Optional[float]:
    """
    Стартовый объём в единицах quote_coin, эквивалентный TRIANGLE_VOLUME_USDT.
    Для стейблов — напрямую TRIANGLE_VOLUME_USDT.
    """
    if quote_coin in STABLE_QUOTES:
        return config.TRIANGLE_VOLUME_USDT

    price_usdt = _get_usdt_reference_price(quote_coin, books, markets)
    if price_usdt is None or price_usdt <= 0:
        return None

    return config.TRIANGLE_VOLUME_USDT / price_usdt


def simulate_triangle_route(
    route: TriangleRoute,
    books: Dict[str, Any],
    markets: Dict[str, dict],
    fee: float,
) -> Optional[TriangleResult]:
    """
    Симулирует 3 шага конвертации по глубине стакана с комиссией на каждом шаге.
    """
    start_amount = get_start_amount(route.quote_start, books, markets)
    if start_amount is None or start_amount <= 0:
        return None

    amount = start_amount

    for leg in route.legs:
        book = books.get(leg.symbol)
        if not book:
            return None

        if leg.side == "buy":
            result = orderbook.calc_avg_buy_from_asks(book["asks"], amount)
            if result is None:
                return None
            _, base_received = result
            amount = _apply_fee(base_received, fee)
        else:
            quote_received = orderbook.calc_quote_from_sell(book["bids"], amount)
            if quote_received is None:
                return None
            amount = _apply_fee(quote_received, fee)

    if amount <= 0:
        return None

    net_profit_percent = (amount - start_amount) / start_amount * 100.0

    return TriangleResult(
        path=route.path,
        start_volume=start_amount,
        final_volume=amount,
        net_profit_percent=net_profit_percent,
    )


def build_symbol_route_index(routes: List[TriangleRoute]) -> Dict[str, List[TriangleRoute]]:
    """Индекс: символ -> маршруты, где он участвует."""
    index: Dict[str, List[TriangleRoute]] = {}
    for route in routes:
        for symbol in route.symbols:
            index.setdefault(symbol, []).append(route)
    return index


async def _watch_symbol_loop(
    exchange: ccxtpro.Exchange,
    symbol: str,
    store: TriangleOrderBookStore,
    on_update: Callable[[str], Awaitable[None]],
) -> None:
    while True:
        orderbook_data = await exchange.watch_order_book(symbol, limit=config.ORDER_BOOK_LIMIT)
        await store.update(symbol, orderbook_data)
        await on_update(symbol)


async def _handle_routes_for_symbol(
    symbol: str,
    routes_by_symbol: Dict[str, List[TriangleRoute]],
    all_routes: List[TriangleRoute],
    store: TriangleOrderBookStore,
    markets: Dict[str, dict],
) -> None:
    books = await store.snapshot()
    routes = routes_by_symbol.get(symbol, all_routes)

    for route in routes:
        result = simulate_triangle_route(
            route, books, markets, config.BINANCE_TAKER_FEE,
        )
        if result is None:
            continue
        if result.net_profit_percent < config.MIN_TRIANGLE_PROFIT:
            continue

        printed = terminal_output.print_triangle_opportunity(
            path=result.path,
            start_volume=result.start_volume,
            final_volume=result.final_volume,
            net_profit_percent=result.net_profit_percent,
        )
        if not printed:
            continue

        await database.log_triangle_opportunity(
            path=result.path,
            start_volume=result.start_volume,
            final_volume=result.final_volume,
            net_profit_percent=result.net_profit_percent,
        )


async def run_triangle_scanner() -> int:
    """
    Запускает треугольный сканер Binance.
    Возвращает количество валидных маршрутов (для сводки при старте).
    """
    route_count = 0

    while True:
        exchange: Optional[ccxtpro.Exchange] = None
        try:
            exchange = create_exchange(EXCHANGE_BINANCE)
            await exchange.load_markets()
            markets = exchange.markets
            routes = build_triangle_routes(markets)
            route_count = len(routes)
            symbols = sorted({s for r in routes for s in r.symbols})

            logger.info(
                "[triangle] Binance: %d валидных маршрутов, %d уникальных пар",
                route_count,
                len(symbols),
            )

            if not routes:
                logger.warning("[triangle] Нет валидных маршрутов — проверьте QUOTE_COINS / ALTCOINS")
                await asyncio.sleep(config.RECONNECT_DELAY_SEC)
                continue

            store = TriangleOrderBookStore()
            routes_by_symbol = build_symbol_route_index(routes)

            last_check: Dict[str, float] = {}
            check_lock = asyncio.Lock()

            async def on_orderbook_update(symbol: str) -> None:
                loop = asyncio.get_running_loop()
                now = loop.time()
                async with check_lock:
                    if now - last_check.get(symbol, 0) < 0.05:
                        return
                    last_check[symbol] = now
                await _handle_routes_for_symbol(
                    symbol, routes_by_symbol, routes, store, markets,
                )

            await asyncio.gather(
                *[
                    _watch_symbol_loop(exchange, symbol, store, on_orderbook_update)
                    for symbol in symbols
                ]
            )

        except asyncio.CancelledError:
            await _close_exchange(exchange)
            logger.info("[triangle] Остановка")
            raise

        except Exception as exc:
            _log_exchange_error("triangle/binance", exc)
            await _close_exchange(exchange)
            await asyncio.sleep(config.RECONNECT_DELAY_SEC)

    return route_count


def count_routes_from_markets(markets: Dict[str, dict]) -> int:
    """Подсчёт маршрутов без подключения (для тестов)."""
    return len(build_triangle_routes(markets))
