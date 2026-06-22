"""Отправка тестового сообщения в Telegram. Запуск: python test_telegram.py"""

import asyncio

import aiohttp

import config


async def main() -> None:
    if not config.BOT_TOKEN or not config.CHAT_ID:
        print("Заполните BOT_TOKEN и CHAT_ID в .env")
        return

    url = f"https://api.telegram.org/bot{config.BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.CHAT_ID,
        "text": (
            "✅ Тест: арбитражный сканер подключён к Telegram.\n"
            "Сканирование Binance ↔ Bybit готово к запуску."
        ),
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            body = await resp.text()
            print(f"HTTP {resp.status}")
            print(body)
            if resp.status == 200:
                print("Сообщение отправлено — проверьте Telegram.")
            else:
                print("Ошибка. Убедитесь, что вы написали боту /start.")


if __name__ == "__main__":
    asyncio.run(main())
