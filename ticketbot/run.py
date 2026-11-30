import asyncio
import logging
import os
import sys

# Allow `python run.py` from anywhere
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())

from core.bot import TicketBot  # noqa: E402
from core.config import config  # noqa: E402

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


async def main():
    config.validate()
    bot = TicketBot()
    async with bot:
        await bot.start(config.TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
