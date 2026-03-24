import asyncio
import logging
import os
from pathlib import Path

from aiogram import Bot, Dispatcher
from dotenv import load_dotenv

try:
    from bot.database.db import init_db
    from bot.handlers.admin import router as admin_router
    from bot.handlers.user import router as user_router
except ModuleNotFoundError:
    # Fallback for direct run from inside bot/ directory: python3 main.py
    from database.db import init_db
    from handlers.admin import router as admin_router
    from handlers.user import router as user_router


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


async def main() -> None:
    env_path = Path(__file__).resolve().with_name(".env")
    load_dotenv(env_path)

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN .env faylda topilmadi")

    await init_db()

    bot = Bot(token=token)
    dp = Dispatcher()
    dp.include_router(admin_router)
    dp.include_router(user_router)

    logging.info("Bot ishga tushdi")
    await dp.start_polling(bot)


if __name__ == "__main__":
    setup_logging()
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Bot to'xtatildi")
