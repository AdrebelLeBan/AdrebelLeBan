import json
import os
import logging
from typing import Dict, Optional

logger = logging.getLogger("akabot.i18n")

LOCALES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "locales")


class I18n:
    def __init__(self, default_locale: str = "fr"):
        self.default_locale = default_locale
        self._translations: Dict[str, Dict[str, str]] = {}
        self._guild_locales: Dict[int, str] = {}
        self._load_all()

    def _load_all(self):
        if not os.path.exists(LOCALES_DIR):
            os.makedirs(LOCALES_DIR, exist_ok=True)
        for filename in os.listdir(LOCALES_DIR):
            if filename.endswith(".json"):
                locale = filename[:-5]
                path = os.path.join(LOCALES_DIR, filename)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        self._translations[locale] = json.load(f)
                    logger.debug(f"Loaded locale: {locale}")
                except Exception as e:
                    logger.error(f"Failed to load locale {locale}: {e}")

    def set_guild_locale(self, guild_id: int, locale: str):
        self._guild_locales[guild_id] = locale

    def get(self, guild_id: Optional[int], key: str, **kwargs) -> str:
        locale = self._guild_locales.get(guild_id, self.default_locale) if guild_id else self.default_locale
        translation = self._translations.get(locale, {}).get(key)
        if not translation:
            translation = self._translations.get(self.default_locale, {}).get(key)
        if not translation:
            translation = self._translations.get("en", {}).get(key)
        if not translation:
            translation = key
        if kwargs:
            try:
                translation = translation.format(**kwargs)
            except (KeyError, ValueError):
                pass
        return translation

    def reload(self):
        self._translations.clear()
        self._load_all()
