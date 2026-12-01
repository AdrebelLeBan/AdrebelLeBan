"""One-off notice sent in the channels of the OLD ticket system (e.g. « we moved to a new support system »).

Start it by dropping `data/notify_old_tickets.txt` next to the database; the bot reads it once at the next start:

    malheur dry                  # simulation (default): counts and lists, sends NOTHING
    malheur send                 # sends for real
    malheur send limit=1         # ... only the first channel (a first real test)
    malheur send user=1234       # ... only the channel opened by that member

The preset (`notices.old_tickets`) holds the text in French and English. For every channel in a ticket category the
bot finds the member who opened it (the first mention in the first bot message, as the old bot writes
« Bonjour @member »), pings them in that channel, and remembers it: a channel is never notified twice.
Channels of the new system (rows of the tickets table), closed/archive categories and members who left are skipped.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shlex
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import discord
from discord import ui

from .presets import _words, load_preset

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.notice")
KIND = "old_tickets"
SEND_DELAY = 1.2          # seconds between two messages: well under Discord's rate limits
ARCHIVE_WORDS = ("clos", "archiv", "ferme")
EXCLUDED_WORDS = ("log", "transcript")


@dataclass
class Plan:
    targets: list[tuple[discord.TextChannel, discord.Member]] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    categories: list[str] = field(default_factory=list)
    skipped_categories: list[str] = field(default_factory=list)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def ticket_categories(guild: discord.Guild) -> tuple[list[discord.CategoryChannel], list[str]]:
    """Categories of tickets (name contains « ticket »), without closed/archive and log ones."""
    kept, left_out = [], []
    for category in guild.categories:
        name = _words(category.name)
        if "ticket" not in name:
            continue
        if any(w in name for w in ARCHIVE_WORDS + EXCLUDED_WORDS):
            left_out.append(category.name)
        else:
            kept.append(category)
    return kept, left_out


async def find_opener(channel: discord.TextChannel) -> Optional[discord.abc.User]:
    """The member who opened an old ticket: first human mentioned by a bot in the first messages, else the only
    member (not a bot) with a permission overwrite on the channel."""
    try:
        async for message in channel.history(limit=10, oldest_first=True):
            if message.author.bot:
                human = next((u for u in message.mentions if not u.bot), None)
                if human:
                    return human
    except discord.Forbidden:
        raise
    members = [t for t in channel.overwrites if isinstance(t, discord.Member) and not t.bot]
    return members[0] if len(members) == 1 else None


def notice_view(texts: dict, user: discord.abc.User, panel_channel_id: Optional[int]) -> ui.LayoutView:
    panel_fr = f"<#{panel_channel_id}>" if panel_channel_id else "le salon des tickets"
    panel_en = f"<#{panel_channel_id}>" if panel_channel_id else "the tickets channel"
    view = ui.LayoutView(timeout=None)
    view.add_item(ui.TextDisplay(user.mention))
    view.add_item(ui.Container(
        ui.TextDisplay(texts["fr"].replace("{panel}", panel_fr)),
        ui.Separator(spacing=discord.SeparatorSpacing.large),
        ui.TextDisplay(texts["en"].replace("{panel}", panel_en)),
        accent_colour=0x5865F2))
    return view


async def build_plan(bot: "TicketBot", guild: discord.Guild, user_id: int | None = None) -> Plan:
    plan = Plan()
    categories, plan.skipped_categories = ticket_categories(guild)
    plan.categories = [c.name for c in categories]
    panel_channels = {p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]}
    me = guild.me
    for category in categories:
        for channel in category.text_channels:
            if channel.id in panel_channels:
                continue
            if await bot.db.get_ticket_by_channel(channel.id):
                plan.skip("ticket du nouveau système")
                continue
            if await bot.db.notice_sent(channel.id, KIND):
                plan.skip("déjà prévenu")
                continue
            perms = channel.permissions_for(me)
            if not (perms.view_channel and perms.send_messages and perms.read_message_history):
                plan.skip("le bot n'a pas accès au salon")
                continue
            try:
                opener = await find_opener(channel)
            except discord.HTTPException:
                plan.skip("historique illisible")
                continue
            if opener is None:
                plan.skip("membre introuvable (aucune mention)")
                continue
            member = guild.get_member(opener.id)
            if member is None:
                plan.skip("le membre a quitté le serveur")
                continue
            if not channel.permissions_for(member).view_channel:   # a closed ticket: no access, no notification
                plan.skip("le membre ne voit plus le salon (ticket fermé)")
                continue
            if user_id and member.id != user_id:
                continue
            plan.targets.append((channel, member))
    return plan


async def run(bot: "TicketBot", guild: discord.Guild, texts: dict, send: bool, limit: int | None = None,
              user_id: int | None = None) -> list[str]:
    plan = await build_plan(bot, guild, user_id)
    targets = plan.targets[:limit] if limit else plan.targets
    panel = next((p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]), None)
    lines = [f"Catégories prises en compte : {', '.join(plan.categories) or 'aucune'}"]
    if plan.skipped_categories:
        lines.append(f"Catégories ignorées (fermés / archives / logs) : {', '.join(plan.skipped_categories)}")
    lines.append(f"Salons à prévenir : {len(plan.targets)}" + (f" (limités à {len(targets)})" if limit else ""))
    for reason, count in sorted(plan.skipped.items(), key=lambda kv: -kv[1]):
        lines.append(f"  ignorés — {reason} : {count}")
    if not send:
        for channel, member in targets[:12]:
            lines.append(f"  → #{channel.name} ({channel.category.name if channel.category else '?'}) : {member.display_name}")
        if len(targets) > 12:
            lines.append(f"  … et {len(targets) - 12} autres")
        lines.append("SIMULATION : aucun message n'a été envoyé.")
        return lines
    sent = failed = 0
    for n, (channel, member) in enumerate(targets, 1):
        try:
            await channel.send(view=notice_view(texts, member, panel),
                               allowed_mentions=discord.AllowedMentions(users=[member], roles=False, everyone=False))
            await bot.db.add_notice(channel.id, KIND, member.id)
            sent += 1
        except discord.HTTPException as exc:
            failed += 1
            log.warning("Envoi impossible dans #%s : %s", channel.name, exc.text or exc)
        if n % 10 == 0:
            log.info("[notice] progression : %d / %d (envoyés %d, échecs %d)", n, len(targets), sent, failed)
        await asyncio.sleep(SEND_DELAY)
    lines.append(f"ENVOI TERMINÉ : {sent} message(s) envoyé(s), {failed} échec(s).")
    return lines


async def run_pending(bot: "TicketBot") -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "notify_old_tickets.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")   # consumed right away: a restart never replays it
        preset = load_preset(tokens[0] if tokens else "")
        texts = ((preset or {}).get("notices") or {}).get(KIND)
        if not texts or not {"fr", "en"} <= set(texts):
            raise ValueError("aucun texte `notices.old_tickets` (fr + en) dans le préréglage")
        guilds = list(bot.guilds)
        if len(guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        mode = "send" if "send" in tokens[1:] else "dry"
        limit = next((int(t.split("=", 1)[1]) for t in tokens[1:] if t.startswith("limit=") and t[6:].isdigit()), None)
        user_id = next((int(t.split("=", 1)[1]) for t in tokens[1:] if t.startswith("user=") and t[5:].isdigit()), None)
        log.info("[notice] démarrage (%s%s%s)", mode, f", limit={limit}" if limit else "", f", user={user_id}" if user_id else "")
        for line in await run(bot, guilds[0], texts, mode == "send", limit, user_id):
            log.info("[notice] %s", line)
    except Exception as exc:  # noqa: BLE001 - never block the bot start
        log.error("Notice impossible : %s", exc)
