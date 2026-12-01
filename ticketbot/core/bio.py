"""Fix the bot's bio (« À propos de moi »): Discord does not render user mentions there (`<@id>` stays raw text), only
channel mentions work. `data/fix_bio.txt` (`dry` or `apply`) replaces each user mention with the user's name."""
from __future__ import annotations

import logging
import os
import re
import shlex
from typing import TYPE_CHECKING

import discord
from discord.http import Route

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.bio")
USER_MENTION = re.compile(r"<@!?(\d+)>")


async def fix_text(bot: "TicketBot", text: str) -> str:
    names: dict[str, str] = {}
    for uid in set(USER_MENTION.findall(text)):
        try:
            user = await bot.fetch_user(int(uid))
            names[uid] = f"@{user.global_name or user.name}"
        except discord.HTTPException:
            names[uid] = f"@{uid}"
    return USER_MENTION.sub(lambda m: names[m.group(1)], text)


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "fix_bio.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        apply = "apply" in tokens
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens if "=" in t}   # from="@appliques" to="Adrebel"
        os.replace(path, path + ".done")
        info = await bot.http.request(Route("GET", "/applications/@me"))
        old = info.get("description") or ""
        new = await fix_text(bot, old)
        if opt.get("from"):
            new = new.replace(opt["from"], opt.get("to", ""))
        if new == old:
            log.info("[bio] rien à corriger (aucune mention d'utilisateur dans la bio)")
            return
        log.info("[bio] avant : %r", old)
        log.info("[bio] après : %r", new)
        if apply:
            await bot.http.request(Route("PATCH", "/applications/@me"), json={"description": new})
            log.info("[bio] bio mise à jour")
        else:
            log.info("[bio] SIMULATION : rien n'a été modifié")
    except Exception as exc:  # noqa: BLE001 - never block the bot start
        log.error("Correction de la bio impossible : %s", exc)
