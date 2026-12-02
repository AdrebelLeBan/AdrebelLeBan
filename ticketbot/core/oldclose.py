"""Early closing of the OLD-system tickets (Ticket Tool): `data/close_old_tickets.txt` = `malheur preview`, `malheur apply` or `malheur purge` (deletes the old tickets already closed).

preview : sends the owner (OWNER_IDS) a private message with the member message and the exact scope. NOTHING is changed.
apply   : (only after the owner confirmed) 1. every old ticket still open: its opener gets the private message, the
          channel gets a closing notice and moves to the admin-only archive; 2. the channels of the OLD-system archive
          categories (the ones that are not ours) are saved as an HTML transcript on the server, then deleted.
Only channels of the old system are ever touched: never a ticket of the new system, never our own archive categories,
never the log / transcript channels."""
from __future__ import annotations

import asyncio
import logging
import os
import shlex
from typing import TYPE_CHECKING

import discord
from discord import ui

from . import emojis
from .config import config
from .notices import (ARCHIVE_WORDS, DM_DELAY, EXCLUDED_WORDS, OLD72_DONE, SEND_DELAY, TOO_FAST, old_notified)
from .presets import _words, load_preset
from .transcript import build_transcript

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.oldclose")
DM_KIND = "old_closed_dm"          # subject = member id
CHAN_KIND = "old_closed_channel"   # subject = channel id
MAX_LISTED = 25


def old_archive_categories(guild: discord.Guild, settings: dict) -> list[discord.CategoryChannel]:
    """« Ticket Close »-like categories of the old system: ticket + closed/archive in the name, no log / transcript,
    and never one of OUR archive categories."""
    ours = {int(i) for i in settings.get("archive_category_ids", [])}
    out = []
    for cat in guild.categories:
        name = _words(cat.name)
        if "ticket" in name and any(w in name for w in ARCHIVE_WORDS) and not any(w in name for w in EXCLUDED_WORDS) \
                and cat.id not in ours:
            out.append(cat)
    return out


async def build_scope(bot: "TicketBot", guild: discord.Guild) -> dict:
    settings = await bot.db.get_settings(guild.id)
    protected = {settings.get("log_channel_id"), settings.get("transcript_channel_id")}
    protected |= {p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]}
    to_close, members = [], {}
    for ch, uid in await old_notified(bot, guild):
        if await bot.db.notice_sent(ch.id, CHAN_KIND) or await bot.db.notice_sent(ch.id, OLD72_DONE):
            continue
        if ch.id in protected:
            continue
        to_close.append((ch, uid))
        member = guild.get_member(uid)
        if member and not member.bot:
            members[member.id] = member
    closing_ids = {c.id for c, _ in to_close}
    to_delete = []
    for cat in old_archive_categories(guild, settings):
        for ch in cat.text_channels:
            if ch.id in protected or ch.id in closing_ids or await bot.db.get_ticket_by_channel(ch.id):
                continue
            to_delete.append(ch)
    return {"close": to_close, "members": members, "delete": to_delete,
            "categories": [c.name for c in old_archive_categories(guild, settings)]}


def _fill(text: str, member, panel_id) -> str:
    return text.replace("{user}", member.mention if member else "").replace("{panel}", f"<#{panel_id}>" if panel_id else "le salon des tickets")


def member_view(texts: dict, member, panel_id) -> ui.LayoutView:
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        emojis.text(_fill(texts["fr"], member, panel_id)), ui.Separator(spacing=discord.SeparatorSpacing.large),
        emojis.text(_fill(texts["en"], member, panel_id).replace("le salon des tickets", "the tickets channel")),
        accent_colour=0xF59E0B))


def scope_lines(scope: dict) -> list[str]:
    def names(chs):
        listed = [f"#{c.name}" for c in chs[:MAX_LISTED]]
        return listed + ([f"… et {len(chs) - MAX_LISTED} autres"] if len(chs) > MAX_LISTED else [])
    lines = [f"A. Anciens tickets encore ouverts à fermer : {len(scope['close'])} (membres à prévenir en MP : {len(scope['members'])})"]
    lines += [f"   • #{c.name}" for c, _ in scope["close"]]
    lines.append(f"B. Archives de l'ANCIEN système à SUPPRIMER définitivement : {len(scope['delete'])} "
                 f"(catégories : {', '.join(scope['categories']) or 'aucune'})")
    lines += [f"   • {n}" for n in names(scope["delete"])]
    return lines


async def run_preview(bot: "TicketBot", guild: discord.Guild, texts: dict) -> list[str]:
    scope = await build_scope(bot, guild)
    lines = scope_lines(scope)
    owner_id = next(iter(config.OWNER_IDS), None)
    if owner_id is None:
        return lines + ["Aucun OWNER_IDS configuré : impossible d'envoyer l'aperçu en message privé."]
    panel = next((p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]), None)
    owner = guild.get_member(owner_id) or await bot.fetch_user(owner_id)
    body = "\n".join(lines)[:3000]
    try:
        await owner.send(view=ui.LayoutView(timeout=None).add_item(ui.Container(
            ui.TextDisplay("### 🔎 Aperçu — fermeture anticipée des anciens tickets\n"
                           "**Rien n'a été fait.** Voici le message que recevront les membres (en dessous) et ce qui sera touché. "
                           "Confirme-moi dans la conversation avec Claude pour lancer."),
            ui.Separator(spacing=discord.SeparatorSpacing.large), ui.TextDisplay(f"```\n{body}\n```"),
            accent_colour=0x5865F2)))
        await owner.send(view=member_view(texts, owner, panel))
        lines.append("Aperçu envoyé en message privé au propriétaire. SIMULATION : rien n'a été modifié.")
    except discord.HTTPException as exc:
        lines.append(f"Aperçu impossible en MP ({exc.text or exc}). SIMULATION : rien n'a été modifié.")
    return lines


async def _save_transcript(channel: discord.TextChannel, directory: str) -> bool:
    ticket = {"number": 0, "created_at": int(channel.created_at.timestamp()), "owner_id": 0}
    html, count = await build_transcript(channel, ticket, "Ancien système", None)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{channel.id}-{''.join(c for c in channel.name if c.isalnum() or c in '-_')[:40]}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return count >= 0


async def run_apply(bot: "TicketBot", guild: discord.Guild, texts: dict) -> list[str]:
    scope = await build_scope(bot, guild)
    settings = await bot.db.get_settings(guild.id)
    panel = next((p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]), None)
    lines = scope_lines(scope)
    # ---- 1. private messages
    sent = closed_dm = failed = 0
    for member in scope["members"].values():
        if await bot.db.notice_sent(member.id, DM_KIND):
            continue
        try:
            await member.send(view=member_view(texts, member, panel))
            await bot.db.add_notice(member.id, DM_KIND, member.id)
            sent += 1
        except discord.Forbidden:
            closed_dm += 1
        except discord.HTTPException as exc:
            failed += 1
            if exc.code == TOO_FAST:
                lines.append("ARRÊT des MP : Discord limite l'ouverture de messages privés trop rapides (les autres étapes continuent).")
                break
        await asyncio.sleep(DM_DELAY)
    lines.append(f"MP : {sent} envoyé(s), {closed_dm} avec MP fermés, {failed} échec(s).")
    # ---- 2. close the old open tickets (admin-only archive, nothing deleted)
    archived = 0
    for ch, uid in scope["close"]:
        try:
            archive_ow = bot.tickets.archive_overwrites(guild, settings)
            category, new_ids = await bot.tickets._pick_category(guild, settings["archive_category_ids"], "📁 Archives tickets", archive_ow)
            if new_ids is not None:
                settings = {**settings, "archive_category_ids": new_ids}
                await bot.db.save_settings(guild.id, settings)
            await ch.send(view=ui.LayoutView(timeout=None).add_item(ui.Container(emojis.text(
                ":fev_shield: **Ticket fermé en avance / Ticket closed early** — reprise d'une gestion correcte du support. "
                "Ouvre un nouveau ticket si besoin. / Please open a new ticket if needed."), accent_colour=0xEF4444)),
                allowed_mentions=discord.AllowedMentions.none())
            await ch.edit(category=category, overwrites=archive_ow, reason="Fermeture anticipée (ancien système)")
            await bot.db.add_notice(ch.id, CHAN_KIND, uid)
            await bot.db.add_notice(ch.id, OLD72_DONE, uid)   # the 72 h job must not handle it again
            archived += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("Fermeture impossible pour %s : %s", ch.id, exc)
        await asyncio.sleep(SEND_DELAY)
    lines.append(f"Fermés et archivés : {archived} / {len(scope['close'])}")
    # ---- 3. delete the OLD-system archives (transcript saved first; never deleted if the transcript failed)
    directory = os.path.join(config.TRANSCRIPTS_DIR, "old-system")
    deleted = kept = 0
    for ch in scope["delete"]:
        try:
            await _save_transcript(ch, directory)
        except Exception as exc:  # noqa: BLE001
            kept += 1
            log.warning("Transcription impossible, salon %s conservé : %s", ch.id, exc)
            continue
        try:
            await ch.delete(reason="Nettoyage des archives de l'ancien système")
            deleted += 1
        except discord.HTTPException as exc:
            kept += 1
            log.warning("Suppression impossible pour %s : %s", ch.id, exc.text or exc)
        await asyncio.sleep(1.5)
    lines.append(f"Archives de l'ancien système : {deleted} supprimé(s), {kept} conservé(s). "
                 f"Transcriptions HTML sauvegardées dans {directory}")
    lines.append("TERMINÉ.")
    return lines


async def run_purge(bot: "TicketBot", guild: discord.Guild, texts: dict | None = None) -> list[str]:
    """Delete the OLD-system tickets this tool already closed (and the old-system archive categories' channels).
    Each channel is saved as an HTML transcript first and kept if that fails. Tickets of the new system are never touched."""
    settings = await bot.db.get_settings(guild.id)
    protected = {settings.get("log_channel_id"), settings.get("transcript_channel_id")}
    protected |= {p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]}
    targets: dict[int, discord.TextChannel] = {}
    for row in await bot.db.fetchall("SELECT channel_id FROM notices WHERE kind = ?", CHAN_KIND):
        ch = guild.get_channel(row["channel_id"])
        if isinstance(ch, discord.TextChannel):
            targets[ch.id] = ch
    for ch in (await build_scope(bot, guild))["delete"]:
        targets[ch.id] = ch
    safe = [c for c in targets.values() if c.id not in protected and not await bot.db.get_ticket_by_channel(c.id)]
    lines = [f"Anciens tickets à supprimer : {len(safe)}"] + [f"   • #{c.name}" for c in safe]
    directory = os.path.join(config.TRANSCRIPTS_DIR, "old-system")
    deleted = kept = 0
    for ch in safe:
        try:
            await _save_transcript(ch, directory)
        except Exception as exc:  # noqa: BLE001
            kept += 1
            log.warning("Transcription impossible, salon %s conservé : %s", ch.id, exc)
            continue
        try:
            await ch.delete(reason="Suppression des anciens tickets (ancien système)")
            deleted += 1
        except discord.HTTPException as exc:
            kept += 1
            log.warning("Suppression impossible pour %s : %s", ch.id, exc.text or exc)
        await asyncio.sleep(1.5)
    lines.append(f"SUPPRESSION TERMINÉE : {deleted} supprimé(s), {kept} conservé(s). Transcriptions HTML : {directory}")
    return lines


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "close_old_tickets.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        texts = ((load_preset(tokens[0] if tokens else "") or {}).get("notices") or {}).get("old_closed")
        if not texts or not {"fr", "en"} <= set(texts):
            raise ValueError("aucun texte `notices.old_closed` (fr + en) dans le préréglage")
        if len(bot.guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        mode = "purge" if "purge" in tokens[1:] else "apply" if "apply" in tokens[1:] else "preview"
        runner = {"purge": run_purge, "apply": run_apply, "preview": run_preview}[mode]
        log.info("[oldclose] démarrage (%s)", mode)
        for line in await runner(bot, bot.guilds[0], texts):
            log.info("[oldclose] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Fermeture anticipée impossible : %s", exc)
