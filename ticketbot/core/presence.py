"""Bot presence (the « Regarde les tickets 🎫 » line under the bot's name). Global to the bot, not per server."""
from __future__ import annotations

import discord

ACTIVITY_TYPES: dict[str, tuple[str, discord.ActivityType]] = {
    "watching": ("Regarde", discord.ActivityType.watching),
    "playing": ("Joue à", discord.ActivityType.playing),
    "listening": ("Écoute", discord.ActivityType.listening),
    "competing": ("Participe à", discord.ActivityType.competing),
}
STATUSES: dict[str, tuple[str, discord.Status]] = {
    "online": ("🟢 En ligne", discord.Status.online),
    "idle": ("🌙 Inactif", discord.Status.idle),
    "dnd": ("⛔ Ne pas déranger", discord.Status.dnd),
    "invisible": ("⚫ Invisible", discord.Status.invisible),
}
DEFAULT = {"status": "online", "type": "watching", "text": "les tickets 🎫"}
MAX_TEXT = 128  # Discord limit for an activity name


def sanitize(data: dict | None) -> dict:
    """Valid presence settings from untrusted / missing data (an empty text means « no activity »)."""
    data = data or {}
    text = data.get("text", DEFAULT["text"])
    return {
        "status": data.get("status") if data.get("status") in STATUSES else DEFAULT["status"],
        "type": data.get("type") if data.get("type") in ACTIVITY_TYPES else DEFAULT["type"],
        "text": (text if isinstance(text, str) else DEFAULT["text"]).strip()[:MAX_TEXT],
    }


def build(presence: dict) -> tuple[discord.Activity | None, discord.Status]:
    presence = sanitize(presence)
    activity = None
    if presence["text"]:
        activity = discord.Activity(type=ACTIVITY_TYPES[presence["type"]][1], name=presence["text"])
    return activity, STATUSES[presence["status"]][1]
