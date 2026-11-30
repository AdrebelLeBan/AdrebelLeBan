import os

from dotenv import load_dotenv

load_dotenv()


def _ids(value: str) -> set[int]:
    return {int(v) for v in value.replace(" ", "").split(",") if v.isdigit()}


class Config:
    TOKEN = os.getenv("DISCORD_TOKEN", "")
    CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
    CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
    REDIRECT_URI = os.getenv("OAUTH_REDIRECT_URI", "http://localhost:8080/callback")
    WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
    # On Pterodactyl / Calagopus / Pelican panels, the allocated port is given in SERVER_PORT
    WEB_PORT = int(os.getenv("WEB_PORT") or os.getenv("SERVER_PORT") or "8080")
    PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8080").rstrip("/")
    COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    DATABASE_PATH = os.getenv("DATABASE_PATH", "data/tickets.db")
    TRANSCRIPTS_DIR = os.getenv("TRANSCRIPTS_DIR", "data/transcripts")
    OWNER_IDS = _ids(os.getenv("OWNER_IDS", ""))
    DEV_GUILD_ID = int(os.getenv("DEV_GUILD_ID") or 0) or None
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    # Automatic translation engine: anthropic | deepl | libretranslate (empty = disabled)
    TRANSLATION_PROVIDER = os.getenv("TRANSLATION_PROVIDER", "").strip().lower()
    TRANSLATION_MODEL = os.getenv("TRANSLATION_MODEL", "claude-opus-5-5")
    DEEPL_API_KEY = os.getenv("DEEPL_API_KEY", "")
    LIBRETRANSLATE_URL = os.getenv("LIBRETRANSLATE_URL", "")
    LIBRETRANSLATE_API_KEY = os.getenv("LIBRETRANSLATE_API_KEY", "") or None

    @classmethod
    def validate(cls) -> None:
        missing = [k for k in ("TOKEN", "CLIENT_ID", "CLIENT_SECRET") if not getattr(cls, k)]
        if missing:
            raise SystemExit(f"Variables d'environnement manquantes : {', '.join(missing)}")


config = Config()
