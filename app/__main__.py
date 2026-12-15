import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from telethon import TelegramClient

from app.business_callbacks import BusinessCallbackService
from app.config import settings
from app.db import init_db
from app.handlers import router


async def main():
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is required")
    if not settings.api_id or not settings.api_hash:
        raise RuntimeError(
            "API_ID and API_HASH are required for Telegram Business button callbacks"
        )

    await init_db()
    bot = Bot(
        settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    session_dir = Path(settings.database_path).parent
    session_dir.mkdir(parents=True, exist_ok=True)
    mtproto = TelegramClient(
        str(session_dir / "business_bot"),
        settings.api_id,
        settings.api_hash,
        receive_updates=True,
        catch_up=True,
    )
    await mtproto.start(bot_token=settings.bot_token)
    callback_service = BusinessCallbackService(mtproto, bot)
    await callback_service.start()

    try:
        await asyncio.gather(
            dp.start_polling(
                bot,
                allowed_updates=dp.resolve_used_update_types(),
            ),
            mtproto.run_until_disconnected(),
        )
    finally:
        await mtproto.disconnect()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
