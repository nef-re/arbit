"""Проверка подключения к биржам через ccxt.pro. Запуск: python test_connectivity.py"""

import asyncio
import importlib.util

import ccxt.pro as ccxtpro

import config
import scanner


def _check_aiodns() -> None:
    if importlib.util.find_spec("aiodns") is not None:
        print("WARN: aiodns installed - if DNS errors: pip uninstall aiodns")


async def test_exchange(exchange_id: str) -> bool:
    print(f"\n--- {exchange_id} ---")
    exchange = scanner.create_exchange(exchange_id)
    try:
        await exchange.load_markets()
        print(f"load_markets OK ({len(exchange.markets)} рынков)")

        symbol = config.SYMBOLS[0]
        orderbook = await asyncio.wait_for(
            exchange.watch_order_book(symbol, limit=config.ORDER_BOOK_LIMIT),
            timeout=30,
        )
        print(f"WebSocket OK {symbol}: bid={orderbook['bids'][0]} ask={orderbook['asks'][0]}")
        return True
    except Exception as exc:
        print(f"ОШИБКА {type(exc).__name__}: {exc}")
        return False
    finally:
        await exchange.close()


async def main() -> None:
    _check_aiodns()
    print(f"timeout={config.REQUEST_TIMEOUT_MS} ms")

    results = []
    for name in scanner.EXCHANGES:
        results.append(await test_exchange(name))

    print("\n--- итог ---")
    if all(results):
        print("OK: All exchanges reachable. Run: python main.py")
    else:
        print("FAIL: See errors above.")


if __name__ == "__main__":
    asyncio.run(main())
