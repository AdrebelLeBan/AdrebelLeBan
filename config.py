import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    TOKEN: str = os.getenv("TOKEN", "")
    PREFIX: str = os.getenv("PREFIX", "!")
    DATABASE_URL: str = os.getenv("DATABASE_URL", "data/akabot.db")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    DEFAULT_LOCALE: str = os.getenv("DEFAULT_LOCALE", "fr")

    @classmethod
    def validate(cls) -> None:
        if not cls.TOKEN:
            raise ValueError("TOKEN environment variable is required")


config = Config()
