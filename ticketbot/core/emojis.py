"""Custom emojis of the bot (Discord « application emojis », usable everywhere the bot writes, DMs included).

Source: the « fev_* » set published by FableEV on emoji.gg. `data/import_emojis.txt` (`dry` / `apply`) uploads the
missing ones to the bot; `load()` then reads them at startup. Any text shown by the bot (messages edited in the
dashboard included) can use them as `:fev_ticket:`: `render()` turns the shortcut into the real emoji."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shlex
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord import ui

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.emojis")

CATALOG = {
    "fev_ban": "https://cdn3.emoji.gg/emojis/408542-fev-ban.png",
    "fev_bell": "https://cdn3.emoji.gg/emojis/163861-fev-bell.png",
    "fev_booster": "https://cdn3.emoji.gg/emojis/590906-fev-booster.png",
    "fev_bot": "https://cdn3.emoji.gg/emojis/107681-fev-bot.png",
    "fev_bug": "https://cdn3.emoji.gg/emojis/383181-fev-bug.png",
    "fev_calendar": "https://cdn3.emoji.gg/emojis/685301-fev-calendar.png",
    "fev_channel": "https://cdn3.emoji.gg/emojis/186235-fev-channel.png",
    "fev_check": "https://cdn3.emoji.gg/emojis/32480-fev-check.png",
    "fev_cross": "https://cdn3.emoji.gg/emojis/286871-fev-cross.png",
    "fev_crown": "https://cdn3.emoji.gg/emojis/754063-fev-crown.png",
    "fev_delete": "https://cdn3.emoji.gg/emojis/438002-fev-delete.png",
    "fev_download": "https://cdn3.emoji.gg/emojis/971145-fev-download.png",
    "fev_edit": "https://cdn3.emoji.gg/emojis/518758-fev-edit.png",
    "fev_help": "https://cdn3.emoji.gg/emojis/466396-fev-help.png",
    "fev_important": "https://cdn3.emoji.gg/emojis/438099-fev-important.png",
    "fev_link": "https://cdn3.emoji.gg/emojis/195464-fev-link.png",
    "fev_pinned": "https://cdn3.emoji.gg/emojis/138870-fev-pinned.png",
    "fev_refresh": "https://cdn3.emoji.gg/emojis/946323-fev-refresh.png",
    "fev_search": "https://cdn3.emoji.gg/emojis/156290-fev-search.png",
    "fev_shield": "https://cdn3.emoji.gg/emojis/383513-fev-shield.png",
    "fev_star": "https://cdn3.emoji.gg/emojis/840875-fev-star.png",
    "fev_ticket": "https://cdn3.emoji.gg/emojis/914269-fev-ticket.png",
    "fev_upload": "https://cdn3.emoji.gg/emojis/360191-fev-upload.png",
    "fev_user": "https://cdn3.emoji.gg/emojis/861883-fev-user.png",
    "robux": "https://cdn3.emoji.gg/emojis/275571-robux.png",   # Robux logo (word « robux » -> this emoji)
}

MARKUP: dict[str, str] = {}          # name -> "<:name:id>" for the emojis present on the bot
_TOKEN = re.compile(r":(fev_[a-z0-9_]{1,28}):")
_ROBUX = re.compile(r"(?<![\w<:])robux(?![\w:>])", re.IGNORECASE)

# Standard emojis the bot writes itself -> the matching custom one (used only once it is imported on the bot).
UNICODE_MAP = {
    "🎫": "fev_ticket", "✅": "fev_check", "❌": "fev_cross", "✖️": "fev_cross", "⛔": "fev_ban", "🚫": "fev_ban",
    "🔒": "fev_shield", "🔓": "fev_refresh", "⚠️": "fev_important", "📄": "fev_download", "📁": "fev_channel",
    "⏰": "fev_calendar", "🙋": "fev_user", "⭐": "fev_star", "🗑️": "fev_delete", "📨": "fev_bell", "🔄": "fev_refresh",
    "🌐": "fev_link", "⚙️": "fev_edit", "🏆": "fev_crown", "👑": "fev_crown", "🔔": "fev_bell", "❓": "fev_help",
    "📌": "fev_pinned", "🔍": "fev_search", "🐛": "fev_bug", "🛡️": "fev_shield", "📅": "fev_calendar",
}


def render(text: str) -> str:
    """`:fev_ticket:` -> the emoji (a shortcut the bot does not have is removed, never shown raw); the standard emojis
    of UNICODE_MAP are replaced by the custom ones when they are available."""
    if not text:
        return text
    if ":fev_" in text:   # shortcuts first: the markup produced afterwards must not be scanned again
        text = _TOKEN.sub(lambda m: MARKUP.get(m.group(1), ""), text)
    if MARKUP:
        if "robux" in MARKUP and "robux" in text.lower():
            text = _ROBUX.sub(MARKUP["robux"], text)
        for char, name in UNICODE_MAP.items():
            if char in text and name in MARKUP:
                text = text.replace(char, MARKUP[name])
    return text


def button_emoji(value):
    """Emoji of a button / menu option: `:fev_x:` or a standard emoji with a custom twin -> the custom emoji; otherwise
    unchanged (a shortcut that does not exist yet gives no emoji)."""
    if not value or not isinstance(value, str):
        return value or None
    token = _TOKEN.fullmatch(value.strip())
    name = token.group(1) if token else UNICODE_MAP.get(value.strip())
    if name and name in MARKUP:
        return discord.PartialEmoji.from_str(MARKUP[name])
    return None if token else value


def text(content: str, **kw) -> ui.TextDisplay:
    return ui.TextDisplay(render(content), **kw)


async def load(bot: "TicketBot") -> None:
    try:
        MARKUP.clear()
        MARKUP.update({e.name: str(e) for e in await bot.fetch_application_emojis()})
        log.info("Emojis personnalisés chargés : %d", len(MARKUP))
    except discord.HTTPException as exc:
        log.warning("Emojis personnalisés indisponibles : %s", exc)


async def run_import(bot: "TicketBot", apply: bool) -> list[str]:
    have = {e.name for e in await bot.fetch_application_emojis()}
    todo = {n: u for n, u in CATALOG.items() if n not in have}
    lines = [f"Emojis du catalogue : {len(CATALOG)} — déjà sur le bot : {len(CATALOG) - len(todo)} — à importer : {len(todo)}"]
    if not apply:
        return lines + [f"  → {n}" for n in todo] + ["SIMULATION : rien n'a été importé."]
    done = failed = 0
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as http:
        for name, url in todo.items():
            try:
                async with http.get(url) as resp:
                    resp.raise_for_status()
                    data = await resp.read()
                await bot.create_application_emoji(name=name, image=data)
                done += 1
            except (aiohttp.ClientError, discord.HTTPException, asyncio.TimeoutError) as exc:
                failed += 1
                lines.append(f"  échec {name} : {exc}")
            await asyncio.sleep(1.0)
    await load(bot)
    lines.append(f"IMPORT TERMINÉ : {done} importé(s), {failed} échec(s) — {len(MARKUP)} emoji(s) disponibles.")
    return lines


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "import_emojis.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            apply = "apply" in f.read().split()
        os.replace(path, path + ".done")
        for line in await run_import(bot, apply):
            log.info("[emojis] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Import des emojis impossible : %s", exc)


async def run_set_type_emojis(bot: "TicketBot") -> None:
    """`data/set_type_emojis.txt`: `"Support Bosseur=:fev_crown:" "Support=:fev_help:"` sets the emoji of those types."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "set_type_emojis.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            pairs = [t.split("=", 1) for t in shlex.split(f.read()) if "=" in t]
        os.replace(path, path + ".done")
        guild = bot.guilds[0]
        types = {t["name"].casefold(): t for t in await bot.db.get_types(guild.id)}
        for name, emoji in pairs:
            ttype = types.get(name.casefold())
            if not ttype:
                log.info("[emojis] type introuvable : %s", name)
            elif not _TOKEN.fullmatch(emoji) or emoji.strip(":") not in CATALOG:
                log.info("[emojis] emoji inconnu : %s", emoji)
            else:
                await bot.db.update_type(ttype["id"], emoji=emoji)
                log.info("[emojis] %s → %s", ttype["name"], emoji)
        await bot.tickets.refresh_panels(guild.id)
    except Exception as exc:  # noqa: BLE001
        log.error("Emojis des types impossibles : %s", exc)
