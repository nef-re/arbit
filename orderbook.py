"""
Расчёт VWAP по глубине стакана (общие функции для обоих сканеров).
"""

from __future__ import annotations

from typing import List, Optional, Tuple


def calc_avg_buy_from_asks(
    asks: List[List[float]],
    volume_quote: float,
) -> Optional[Tuple[float, float]]:
    """
    Покупка базы за volume_quote единиц котируемой валюты (проход по asks).
    Возвращает (средняя_цена, получено_базы) или None.
    """
    remaining_quote = volume_quote
    total_base = 0.0
    total_cost = 0.0

    for price, amount in asks:
        level_quote = price * amount
        if level_quote >= remaining_quote:
            base_bought = remaining_quote / price
            total_base += base_bought
            total_cost += remaining_quote
            remaining_quote = 0.0
            break

        total_base += amount
        total_cost += level_quote
        remaining_quote -= level_quote

    if remaining_quote > 0 or total_base <= 0:
        return None

    return total_cost / total_base, total_base


def calc_avg_sell_to_bids(
    bids: List[List[float]],
    base_amount: float,
) -> Optional[float]:
    """
    Продажа base_amount базы по bids.
    Возвращает среднюю цену или None.
    """
    remaining_base = base_amount
    total_quote = 0.0

    for price, amount in bids:
        if amount >= remaining_base:
            total_quote += remaining_base * price
            remaining_base = 0.0
            break

        total_quote += amount * price
        remaining_base -= amount

    if remaining_base > 0 or base_amount <= 0:
        return None

    return total_quote / base_amount


def calc_quote_from_sell(
    bids: List[List[float]],
    base_amount: float,
) -> Optional[float]:
    """Продажа базы — возвращает итоговый объём котируемой валюты."""
    avg = calc_avg_sell_to_bids(bids, base_amount)
    if avg is None:
        return None
    return avg * base_amount
