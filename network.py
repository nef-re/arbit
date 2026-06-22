"""
Обход DNS-проблем aiohttp + aiodns на Windows.
curl работает, а Python/ccxt — нет, если установлен aiodns.
"""

from __future__ import annotations

import aiohttp
from aiohttp.resolver import ThreadedResolver


def create_http_session() -> aiohttp.ClientSession:
    """Сессия aiohttp с системным DNS (ThreadedResolver), без aiodns."""
    connector = aiohttp.TCPConnector(
        resolver=ThreadedResolver(),
        limit=100,
        enable_cleanup_closed=True,
    )
    return aiohttp.ClientSession(connector=connector, trust_env=True)
