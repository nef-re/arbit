"""
Конфигурация арбитражного сканера.
Все параметры загружаются из .env через python-dotenv.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Загружаем переменные из .env в корне проекта
load_dotenv(Path(__file__).resolve().parent / ".env")

# --- API-ключи бирж (для публичных стаканов не обязательны) ---
BINANCE_API_KEY: str = os.getenv("BINANCE_API_KEY", "")
BINANCE_API_SECRET: str = os.getenv("BINANCE_API_SECRET", "")
BYBIT_API_KEY: str = os.getenv("BYBIT_API_KEY", "")
BYBIT_API_SECRET: str = os.getenv("BYBIT_API_SECRET", "")

# --- Telegram ---
BOT_TOKEN: str = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID: str = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", "")

# --- Параметры сканера ---
SYMBOLS: list[str] = ["BTC/USDT", "ETH/USDT"]
MIN_SPREAD: float = float(os.getenv("MIN_SPREAD", "0.5"))  # минимальный спред для алерта, %
WORK_VOLUME_USDT: float = float(os.getenv("WORK_VOLUME_USDT", "500"))  # объём для расчёта VWAP

# Анти-спам: минимальный интервал между алертами по одной паре (секунды)
ALERT_COOLDOWN_SEC: int = int(os.getenv("ALERT_COOLDOWN_SEC", "60"))

# --- Пути ---
DB_PATH: str = os.getenv("DB_PATH", "arbitrage.db")
LOG_FILE: str = os.getenv("LOG_FILE", "scanner.log")

# Глубина стакана для WebSocket-подписки (уровней с каждой стороны)
ORDER_BOOK_LIMIT: int = int(os.getenv("ORDER_BOOK_LIMIT", "50"))

# Задержка перед переподключением при обрыве WebSocket (секунды)
RECONNECT_DELAY_SEC: float = float(os.getenv("RECONNECT_DELAY_SEC", "5"))

# Таймаут HTTP-запросов ccxt (load_markets и REST), мс
REQUEST_TIMEOUT_MS: int = int(os.getenv("REQUEST_TIMEOUT_MS", "60000"))

# --- Треугольный арбитраж (Binance spot) ---
QUOTE_COINS: list[str] = ["USDT", "FDUSD", "BTC", "BNB"]

ALTCOINS: list[str] = [
    # Мемкоины (высокая волатильность, тонкие стаканы → крупный спред)
    "PEPE", "WIF", "DOGE", "BONK", "SHIB", "FLOKI", "BOME", "PNUT", "NEIRO", "MEME",
    # Фундаментальные / L1-L2 (рассинхрон USDT ↔ BTC ↔ BNB)
    "SOL", "TON", "LINK", "XRP", "AVAX", "ETH", "SUI", "APT", "SEI", "INJ",
    "NEAR", "ARB", "OP", "ADA", "DOT", "ATOM", "TIA", "LTC", "BCH",
    # DeFi / AI (средняя ликвидность, частые краткие неэффективности)
    "UNI", "AAVE", "CRV", "PENDLE", "FET", "RENDER", "ENA",
    # Новые листинги (обновлять вручную раз в месяц)
    "NOT", "DOGS", "TRUMP", "LISTA", "IO", "ZK",
]
MIN_TRIANGLE_PROFIT: float = float(os.getenv("MIN_TRIANGLE_PROFIT", "0.1"))
TRIANGLE_VOLUME_USDT: float = float(os.getenv("TRIANGLE_VOLUME_USDT", "100"))
BINANCE_TAKER_FEE: float = float(os.getenv("BINANCE_TAKER_FEE", "0.001"))

# Rate limit вывода треугольников в терминал (секунды)
TRIANGLE_PRINT_COOLDOWN_SEC: int = int(os.getenv("TRIANGLE_PRINT_COOLDOWN_SEC", "10"))
