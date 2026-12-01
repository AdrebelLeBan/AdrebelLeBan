"""Read-only summary of the ticket configuration, written to the console.

Drop `data/diagnose.txt` (any content) next to the database: at the next start the bot logs the summary and
renames the file to `.done`. Only configuration is described (types, panels, roles and categories by name):
no ticket content, no member data.
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.diag")


def _names(guild: discord.Guild, ids: list, kind: str) -> str:
    getter = guild.get_role if kind == "role" else guild.get_channel
    out = []
    for i in ids or []:
        obj = getter(int(i))
        out.append(obj.name if obj else f"#{i} (introuvable)")
    return ", ".join(out) or "—"


def _short(text: str | None, size: int = 90) -> str:
    text = (text or "").replace("\n", " ⏎ ")
    return (text[:size] + "…") if len(text) > size else (text or "—")


async def describe(bot: "TicketBot", guild: discord.Guild) -> list[str]:
    db = bot.db
    settings = await db.get_settings(guild.id)
    lines = [f"Serveur : {guild.name} — langues {', '.join(settings['languages'])} (défaut {settings['default_language']})"]
    lines.append(f"Nom des salons (global) : {settings['channel_name_template']} · fermés : {settings['closed_name_template']}")
    for t in await db.get_types(guild.id):
        flags = [] if t["enabled"] else ["DÉSACTIVÉ"]
        lines.append(f"Type #{t['id']} « {t['name']} » {t.get('emoji') or '(sans emoji)'} {' '.join(flags)}".rstrip())
        lines.append(f"    description : {_short(t.get('description'))}")
        lines.append(f"    accueil     : {_short(t.get('welcome_message'))}")
        lines.append(f"    couleur {t.get('color') or '—'} · bouton {t.get('button_style')} · position {t.get('position')}"
                     f" · salon : {t.get('channel_name_template') or '(global)'}")
        lines.append(f"    catégories Discord : {_names(guild, t['discord_category_ids'], 'channel')}")
        lines.append(f"    rôles staff : {_names(guild, t['staff_role_ids'], 'role')} · mentionnés : "
                     f"{_names(guild, t['ping_role_ids'], 'role')} · RÉSERVÉ AUX RÔLES : "
                     f"{_names(guild, t['required_role_ids'], 'role')}")
        questions = t.get("questions") or []
        lines.append(f"    formulaire : {len(questions)} question(s)" + "".join(
            f"\n        {n + 1}. {q.get('label')} [{q.get('style', 'short')}"
            f"{', ' + str(len(q.get('options') or [])) + ' choix' if q.get('style') == 'select' else ''}"
            f"{'' if q.get('required', True) else ', facultative'}]" for n, q in enumerate(questions)))
        tr = t.get("translations") or {}
        lines.append("    traductions : " + (", ".join(f"{code.upper()} (nom: {_short(v.get('name'), 30)}, "
                                                         f"accueil: {'oui' if v.get('welcome_message') else 'non'}, "
                                                         f"questions: {len(v.get('questions') or [])})"
                                                         for code, v in tr.items()) or "aucune"))
    tags = await db.get_tags(guild.id)
    lines.append(f"Tags : {len(tags)}")
    lines += [f"    /{t['name']} : {_short(t['content'], 150)}" for t in tags]
    for p in await db.get_panels(guild.id):
        lines.append(f"Panel #{p['id']} « {p['title']} » — types {p['type_ids']} — "
                     f"{'publié' if p['message_id'] else 'non publié'} dans {_names(guild, [p['channel_id']] if p['channel_id'] else [], 'channel')}")
    return lines


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "diagnose.txt")
    if not os.path.exists(path):
        return
    try:
        guilds = list(bot.guilds)
        if len(guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        for line in await describe(bot, guilds[0]):
            log.info("[diag] %s", line)
        os.replace(path, path + ".done")
    except Exception as exc:  # noqa: BLE001 - never block the bot start
        log.error("Diagnostic impossible : %s", exc)
        try:
            os.replace(path, path + ".failed")
        except OSError:
            pass
