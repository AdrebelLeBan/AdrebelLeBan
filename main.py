import asyncio
import logging
import sys
from config import config
from bot.core.bot import AkaBot

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("data/akabot.log", encoding="utf-8"),
    ],
)

logger = logging.getLogger("akabot")


async def main():
    config.validate()
    bot = AkaBot()
    async with bot:
        await bot.start(config.TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
