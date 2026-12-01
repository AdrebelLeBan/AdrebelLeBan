"""Custom emojis of the bot (Discord « application emojis », usable everywhere the bot writes, DMs included).

Source: the « fev_* » set published by FableEV on emoji.gg. `data/import_emojis.txt` (`dry` / `apply`) uploads the
missing ones to the bot; `load()` then reads them at startup. Any text shown by the bot (messages edited in the
dashboard included) can use them as `:fev_ticket:`: `render()` turns the shortcut into the real emoji."""
from __future__ import annotations

import asyncio
import logging
import os
import re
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
}

MARKUP: dict[str, str] = {}          # name -> "<:name:id>" for the emojis present on the bot
_TOKEN = re.compile(r":(fev_[a-z0-9_]{1,28}):")


def render(text: str) -> str:
    """`:fev_ticket:` -> the emoji; a shortcut the bot does not have (yet) is removed rather than shown raw."""
    if not text or ":fev_" not in text:
        return text
    return _TOKEN.sub(lambda m: MARKUP.get(m.group(1), ""), text)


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
