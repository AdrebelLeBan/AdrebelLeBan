from __future__ import annotations

import re
import time
import unicodedata
from typing import Optional

import discord

_DURATION_RE = re.compile(r"(\d+)\s*(mo|s|m|h|j|d|w|sem|y|a)", re.I)
_UNITS = {
    "s": 1, "m": 60, "h": 3600, "j": 86400, "d": 86400, "w": 604800, "sem": 604800,
    "mo": 2592000, "y": 31536000, "a": 31536000,
}
PERMANENT_WORDS = {"perm", "permanent", "def", "definitif", "définitif", "inf", "0", "never", "jamais"}


def parse_duration(text: str | None) -> Optional[int]:
    """'1h30m', '7j', '2w', '1mo' -> seconds. None means permanent. Raises ValueError if invalid."""
    if text is None or text.strip().lower() in PERMANENT_WORDS or not text.strip():
        return None
    cleaned = text.strip().lower().replace(" ", "")
    matches = _DURATION_RE.findall(cleaned)
    if not matches or "".join(f"{n}{u}" for n, u in matches) != cleaned:
        raise ValueError("Durée invalide. Exemples : 30m, 12h, 7j, 2w, 1mo, perm")
    seconds = sum(int(n) * _UNITS[u.lower()] for n, u in matches)
    if seconds <= 0:
        raise ValueError("La durée doit être positive.")
    return seconds


def human_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    parts = []
    for name, size in (("j", 86400), ("h", 3600), ("min", 60)):
        value, seconds = divmod(seconds, size)
        if value:
            parts.append(f"{value}{name}")
    return " ".join(parts[:2]) or f"{seconds}s"


def ts(unix: int | None, style: str = "f") -> str:
    """Discord dynamic timestamp."""
    return f"<t:{int(unix)}:{style}>" if unix else "—"


def expires_text(expires_at: int | None, permanent: str = "Définitive") -> str:
    """`permanent` = the word for « no end date », in the language of whoever reads it."""
    return permanent if expires_at is None else f"{ts(expires_at, 'F')} ({ts(expires_at, 'R')})"


def parse_color(value: str | None, fallback: int = 0x5865F2) -> int:
    if not value:
        return fallback
    try:
        return int(str(value).lstrip("#"), 16)
    except ValueError:
        return fallback


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def fmt(template: str, **values) -> str:
    """str.format that leaves unknown placeholders untouched."""
    return template.format_map(_SafeDict({k: ("" if v is None else v) for k, v in values.items()}))


# Emoji kept in channel names: flags (regional indicators), pictographs, dingbats, joiner and variation selector
_EMOJI = "\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u200d\ufe0f"
_SLUG_UNICODE = re.compile(rf"[^a-z0-9\-_àâäéèêëïîôöùûüç・{_EMOJI}]+")   # ・ (U+30FB) : séparateur accepté par Discord
_SLUG_ASCII = re.compile(r"[^a-z0-9\-_]+")


def slugify(text: str, limit: int = 90, ascii_only: bool = False) -> str:
    """Discord channel name: lower case, hyphens, accents and emoji (flags…) kept unless `ascii_only`."""
    text = text.lower()
    if ascii_only:
        text = text.replace("・", "-")
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = (_SLUG_ASCII if ascii_only else _SLUG_UNICODE).sub("-", text)
    text = re.sub(r"-*・-*", "・", text)                # « a-・-b » -> « a・b »
    name = re.sub(r"[-・]*・[-・]*", "・", re.sub(r"-{2,}", "-", text)).strip("-・")[:limit]
    while len(name.encode("utf-16-le")) // 2 > 100:   # Discord counts UTF-16 units (a flag is 4)
        name = name[:-1]
    return name.strip("-・") or "ticket"


def unix() -> int:
    return int(time.time())


# ---------- permissions ----------

def is_admin(member: discord.Member, settings: dict, owner_ids: set[int] = frozenset()) -> bool:
    if member.id in owner_ids or member.guild_permissions.administrator or member.id == member.guild.owner_id:
        return True
    admin_roles = {int(r) for r in settings.get("admin_role_ids", [])}
    return any(r.id in admin_roles for r in member.roles)


def is_staff(member: discord.Member, settings: dict, ticket_type: dict | None = None,
             owner_ids: set[int] = frozenset()) -> bool:
    if is_admin(member, settings, owner_ids):
        return True
    roles = {int(r) for r in settings.get("staff_role_ids", [])}
    if ticket_type:
        roles |= {int(r) for r in ticket_type.get("staff_role_ids", [])}
    return any(r.id in roles for r in member.roles)


def is_any_staff(member: discord.Member, settings: dict, types: list[dict],
                 owner_ids: set[int] = frozenset()) -> bool:
    """Staff of at least one ticket type (used by global commands such as /blacklist)."""
    if is_staff(member, settings, None, owner_ids):
        return True
    return any(is_staff(member, settings, t, owner_ids) for t in types)
