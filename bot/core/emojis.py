"""Emojis personnalisés du pack https://emoji.gg/user/488465748474331148

Les PNG sont versionnés dans ``assets/emojis``. Au démarrage, ils sont
téléversés comme *emojis d'application* (utilisables sur tous les serveurs,
sans slot serveur ni permission). Si l'upload échoue, un emoji unicode de
secours est utilisé : les logs fonctionnent toujours.
"""
import logging
from pathlib import Path
from typing import Dict

import discord

logger = logging.getLogger("akabot.emojis")

ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets" / "emojis"

# clé interne -> (nom du fichier sans .png, emoji unicode de secours)
EMOJI_SPECS: Dict[str, tuple] = {
    "ban": ("fev_ban", "🔨"),
    "bell": ("fev_bell", "🔔"),
    "booster": ("fev_booster", "💎"),
    "bot": ("fev_bot", "🤖"),
    "bug": ("fev_bug", "🐛"),
    "calendar": ("fev_calendar", "📅"),
    "channel": ("fev_channel", "#️⃣"),
    "check": ("fev_check", "✅"),
    "cross": ("fev_cross", "❌"),
    "crown": ("fev_crown", "👑"),
    "delete": ("fev_delete", "🗑️"),
    "download": ("fev_download", "📥"),
    "edit": ("fev_edit", "✏️"),
    "help": ("fev_help", "❓"),
    "important": ("fev_important", "❗"),
    "link": ("fev_link", "🔗"),
    "pinned": ("fev_pinned", "📌"),
    "refresh": ("fev_refresh", "🔄"),
    "search": ("fev_search", "🔍"),
    "shield": ("fev_shield", "🛡️"),
    "star": ("fev_star", "⭐"),
    "ticket": ("fev_ticket", "🎫"),
    "upload": ("fev_upload", "📤"),
    "user": ("fev_user", "👤"),
}


class EmojiManager:
    def __init__(self) -> None:
        self._custom: Dict[str, str] = {}

    def __call__(self, key: str) -> str:
        if key in self._custom:
            return self._custom[key]
        spec = EMOJI_SPECS.get(key)
        return spec[1] if spec else "▫️"

    async def sync(self, bot: discord.Client) -> None:
        """Téléverse les emojis manquants et mémorise leur forme ``<:nom:id>``."""
        try:
            existing = {e.name: e for e in await bot.fetch_application_emojis()}
        except Exception as exc:  # ancienne lib, token sans accès, réseau...
            logger.warning("Emojis d'application indisponibles, fallback unicode : %s", exc)
            return

        for key, (name, _fallback) in EMOJI_SPECS.items():
            emoji = existing.get(name)
            if emoji is None:
                path = ASSETS_DIR / f"{name}.png"
                if not path.exists():
                    logger.warning("Fichier d'emoji manquant : %s", path)
                    continue
                try:
                    emoji = await bot.create_application_emoji(name=name, image=path.read_bytes())
                    logger.info("Emoji téléversé : %s", name)
                except Exception as exc:
                    logger.warning("Upload de l'emoji %s impossible : %s", name, exc)
                    continue
            self._custom[key] = str(emoji)
        logger.info("%d/%d emojis personnalisés prêts", len(self._custom), len(EMOJI_SPECS))
