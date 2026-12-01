"""Rename the existing channels of our tickets from the name templates (`data/rename_tickets.txt`).
`dry` lists old → new, `apply` renames. Optional `template="{lang}・{priority}・{type}・{user}・{number}"` first sets the
global channel name template. Old-system channels (no database record) are never touched."""
from __future__ import annotations

import asyncio
import logging
import os
import shlex
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.rename")
DELAY = 2.0


async def plan(bot: "TicketBot", guild: discord.Guild, settings: dict) -> list[tuple[discord.TextChannel, str, dict]]:
    out = []
    for status in ("open", "closed"):
        for ticket in await bot.db.list_tickets(guild.id, status, limit=1000):
            channel = guild.get_channel(ticket["channel_id"] or 0)
            if not isinstance(channel, discord.TextChannel):
                continue
            ttype = await bot.db.get_type(ticket["type_id"]) if ticket.get("type_id") else None
            if status == "open":
                template = (ttype or {}).get("channel_name_template") or settings["channel_name_template"]
            else:
                template = settings["closed_name_template"]
            name = bot.tickets._channel_name(template, ticket, ttype, guild.get_member(ticket["owner_id"]))
            if name != channel.name:
                out.append((channel, name, ticket))
    return out


async def run(bot: "TicketBot", guild: discord.Guild, apply: bool, template: str | None = None) -> list[str]:
    settings = await bot.db.get_settings(guild.id)
    lines = []
    if template and template != settings["channel_name_template"]:
        settings = {**settings, "channel_name_template": template}
        lines.append(f"Modèle global {'enregistré' if apply else 'à enregistrer'} : {template}")
        if apply:
            await bot.db.save_settings(guild.id, settings)
    todo = await plan(bot, guild, settings)
    lines.append(f"Salons à renommer : {len(todo)}")
    done = failed = 0
    for channel, name, _ in todo:
        lines.append(f"  #{channel.name}  →  #{name}")
        if apply:
            try:
                await bot.tickets._with_safe_name(channel.edit, name, reason="Renommage des tickets")
                done += 1
            except discord.HTTPException as exc:
                failed += 1
                lines.append(f"    échec : {exc.text or exc}")
            await asyncio.sleep(DELAY)
    lines.append(f"RENOMMAGE TERMINÉ : {done} renommé(s), {failed} échec(s)." if apply else "SIMULATION : aucun salon renommé.")
    return lines


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "rename_tickets.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        if len(bot.guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens if "=" in t}
        for line in await run(bot, bot.guilds[0], "apply" in tokens, opt.get("template")):
            log.info("[rename] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Renommage impossible : %s", exc)
