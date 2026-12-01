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

from . import emojis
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
    view.add_item(emojis.text(user.mention))
    view.add_item(ui.Container(
        emojis.text(texts["fr"].replace("{panel}", panel_fr)),
        ui.Separator(spacing=discord.SeparatorSpacing.large),
        emojis.text(texts["en"].replace("{panel}", panel_en)),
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


# ====================================================================== private message to the members of a role

AUTO_KEY = "role_dm_auto"
DM_KIND = "bosseur_dm"
DM_DELAY = 3.0            # seconds between two private messages: opening many DMs quickly is limited by Discord
TOO_FAST = 40003          # Discord error « You are opening direct messages too fast »
CLOSED_DMS = 50007        # Discord error « Cannot send messages to this user »


@dataclass
class DmPlan:
    roles: list[str] = field(default_factory=list)
    type_name: str = ""
    targets: list[discord.Member] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def dm_view(texts: dict, member: discord.Member, panel_channel_id: Optional[int], type_name: str) -> ui.LayoutView:
    panel_fr = f"<#{panel_channel_id}>" if panel_channel_id else "le salon des tickets"
    panel_en = f"<#{panel_channel_id}>" if panel_channel_id else "the tickets channel"

    def fill(text: str, panel: str) -> str:
        return text.replace("{panel}", panel).replace("{type}", type_name).replace("{user}", member.mention)
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        emojis.text(fill(texts["fr"], panel_fr)), ui.Separator(spacing=discord.SeparatorSpacing.large),
        emojis.text(fill(texts["en"], panel_en)), accent_colour=0xF59E0B))


async def resolve_roles(bot: "TicketBot", guild: discord.Guild, type_name: str | None,
                        role_ref: str | None) -> tuple[list[discord.Role], str, list[str]]:
    """The role(s) to message: the ones that give access to a ticket type (type="Support Bosseur"), or one role by
    id / name (role=...)."""
    warnings: list[str] = []
    if role_ref:
        by_id = guild.get_role(int(role_ref)) if role_ref.isdigit() else None
        found = [by_id] if by_id else [r for r in guild.roles if r.name.casefold() == role_ref.casefold()]
        return [r for r in found if r], type_name or "", warnings
    wanted = (type_name or "").casefold()
    ttype = next((t for t in await bot.db.get_types(guild.id) if t["name"].casefold() == wanted), None)
    if ttype is None:
        return [], type_name or "", [f"type « {type_name} » introuvable"]
    roles = [r for r in (guild.get_role(int(i)) for i in ttype["required_role_ids"]) if r]
    if not roles:
        warnings.append(f"le type « {ttype['name']} » n'est réservé à aucun rôle : indique role=<nom ou ID>")
    if not any(ttype["id"] in p["type_ids"] for p in await bot.db.get_panels(guild.id)):
        warnings.append(f"⚠️ « {ttype['name']} » n'est dans AUCUN panel : les membres ne pourraient pas ouvrir ce ticket "
                        f"(dashboard › Panels › coche-le) — ne pas envoyer avant")
    return roles, ttype["name"], warnings


async def build_dm_plan(bot: "TicketBot", guild: discord.Guild, roles: list[discord.Role], user_id: int | None = None) -> DmPlan:
    plan = DmPlan(roles=[r.name for r in roles])
    seen: set[int] = set()
    for role in roles:
        for member in role.members:
            if member.id in seen:
                continue
            seen.add(member.id)
            if member.bot:
                plan.skip("bot")
            elif await bot.db.notice_sent(member.id, DM_KIND):   # the subject id of a private message is the member's
                plan.skip("déjà prévenu")
            elif user_id and member.id != user_id:
                continue
            else:
                plan.targets.append(member)
    return plan


async def run_dm(bot: "TicketBot", guild: discord.Guild, texts: dict, roles: list[discord.Role], type_name: str,
                 send: bool, limit: int | None = None, user_id: int | None = None,
                 warnings: list[str] | None = None) -> list[str]:
    plan = await build_dm_plan(bot, guild, roles, user_id)
    targets = plan.targets[:limit] if limit else plan.targets
    panel = next((p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]), None)
    lines = [f"Rôle(s) : {', '.join(plan.roles) or 'aucun'} — type « {type_name or '—'} »"]
    lines += list(warnings or [])
    lines.append(f"Membres à prévenir en message privé : {len(plan.targets)}" + (f" (limités à {len(targets)})" if limit else ""))
    for reason, count in sorted(plan.skipped.items(), key=lambda kv: -kv[1]):
        lines.append(f"  ignorés — {reason} : {count}")
    if not send:
        lines += [f"  → {m.display_name}" for m in targets[:12]] + ([f"  … et {len(targets) - 12} autres"] if len(targets) > 12 else [])
        lines.append("SIMULATION : aucun message n'a été envoyé.")
        return lines
    sent = closed = failed = 0
    for n, member in enumerate(targets, 1):
        try:
            await member.send(view=dm_view(texts, member, panel, type_name))
            await bot.db.add_notice(member.id, DM_KIND, member.id)
            sent += 1
        except discord.Forbidden:        # private messages closed (or the member blocked the bot)
            closed += 1
        except discord.HTTPException as exc:
            failed += 1
            if exc.code == TOO_FAST:
                lines.append("ARRÊT : Discord limite l'ouverture de messages privés trop rapides. "
                             "Les messages déjà envoyés sont mémorisés : relance plus tard, seuls les autres seront prévenus.")
                break
            log.warning("Message privé impossible pour %s : %s", member.id, exc.text or exc)
        if n % 10 == 0:
            log.info("[notice] progression : %d / %d (envoyés %d, MP fermés %d, échecs %d)", n, len(targets), sent, closed, failed)
        await asyncio.sleep(DM_DELAY)
    lines.append(f"ENVOI TERMINÉ : {sent} message(s) privé(s) envoyé(s), {closed} avec MP fermés, {failed} échec(s).")
    return lines


async def run_pending_dm(bot: "TicketBot") -> None:
    """`data/notify_role_dm.txt` : `malheur dry type="Support Bosseur"` / `send` / `limit=N` / `user=ID` / `role=<nom ou ID>`."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "notify_role_dm.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        preset = load_preset(tokens[0] if tokens else "")
        texts = ((preset or {}).get("notices") or {}).get(DM_KIND)
        if not texts or not {"fr", "en"} <= set(texts):
            raise ValueError(f"aucun texte `notices.{DM_KIND}` (fr + en) dans le préréglage")
        guilds = list(bot.guilds)
        if len(guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens[1:] if "=" in t}
        mode = "send" if "send" in tokens[1:] else "dry"
        roles, type_name, warnings = await resolve_roles(bot, guilds[0], opt.get("type"), opt.get("role"))
        if not roles:
            raise ValueError("aucun rôle trouvé" + (" : " + " ; ".join(warnings) if warnings else ""))
        if mode == "send" and any("AUCUN panel" in w for w in warnings):
            raise ValueError("envoi refusé : " + " ; ".join(warnings))
        limit = int(opt["limit"]) if opt.get("limit", "").isdigit() else None
        user_id = int(opt["user"]) if opt.get("user", "").isdigit() else None
        if mode == "send":   # "désormais" : memorise la consigne pour prévenir aussi les futurs membres du rôle
            await bot.db.set_bot_config(AUTO_KEY, {"type": opt.get("type", ""), "role": opt.get("role", ""), "texts": texts})
        log.info("[notice] messages privés — démarrage (%s)", mode)
        for line in await run_dm(bot, guilds[0], texts, roles, type_name, mode == "send", limit, user_id, warnings):
            log.info("[notice] %s", line)
    except Exception as exc:  # noqa: BLE001 - never block the bot start
        log.error("Messages privés impossibles : %s", exc)


async def on_role_gained(bot: "TicketBot", before: discord.Member, after: discord.Member) -> None:
    """A member just received a role: if it is the one of the configured private message, warn them (once)."""
    cfg = await bot.db.get_bot_config(AUTO_KEY)
    if not cfg or after.bot:
        return
    gained = {r.id for r in after.roles} - {r.id for r in before.roles}
    if not gained:
        return
    roles, type_name, warnings = await resolve_roles(bot, after.guild, cfg.get("type") or None, cfg.get("role") or None)
    if not any(r.id in gained for r in roles) or any("AUCUN panel" in w for w in warnings):
        return
    if await bot.db.notice_sent(after.id, DM_KIND):
        return
    panel = next((p["channel_id"] for p in await bot.db.get_panels(after.guild.id) if p["channel_id"]), None)
    try:
        await after.send(view=dm_view(cfg["texts"], after, panel, type_name))
        await bot.db.add_notice(after.id, DM_KIND, after.id)
        log.info("[notice] nouveau membre du rôle prévenu : %s", after.id)
    except discord.HTTPException as exc:   # closed private messages (Forbidden) or Discord limits
        log.warning("Message privé impossible pour %s : %s", after.id, exc.text or exc)


# ====================================================================== warning posted in every open ticket

OPEN_KIND = "auto_close"


async def run_open(bot: "TicketBot", guild: discord.Guild, texts: dict, send: bool, limit: int | None = None) -> list[str]:
    """Post the « closed after 72 h of inactivity » notice in each open ticket (once per ticket) and, when sending,
    enable the inactivity rule it announces (warning after 60 h, closing 12 h later)."""
    rows = [t for t in await bot.db.list_tickets(guild.id, "open", limit=1000)]
    targets, skipped = [], {}
    for t in rows:
        ch = guild.get_channel(t["channel_id"] or 0)
        if ch is None:
            skipped["salon introuvable"] = skipped.get("salon introuvable", 0) + 1
        elif await bot.db.notice_sent(ch.id, OPEN_KIND):
            skipped["déjà prévenu"] = skipped.get("déjà prévenu", 0) + 1
        else:
            targets.append(ch)
    targets = targets[:limit] if limit else targets
    lines = [f"Tickets ouverts : {len(rows)} — à prévenir : {len(targets)}"]
    lines += [f"  ignorés — {k} : {v}" for k, v in skipped.items()]
    if not send:
        lines += [f"  → #{c.name}" for c in targets[:12]] + ["SIMULATION : aucun message n'a été envoyé, aucun réglage modifié."]
        return lines
    settings = dict(await bot.db.get_settings(guild.id))
    settings.update(inactivity_hours=60, inactivity_grace_hours=12)
    await bot.db.save_settings(guild.id, settings)
    lines.append("Règle activée : avertissement après 60 h sans message, fermeture 12 h plus tard (72 h).")
    view_args = (emojis.text(texts["fr"]), ui.Separator(spacing=discord.SeparatorSpacing.large), emojis.text(texts["en"]))
    sent = failed = 0
    for ch in targets:
        try:
            await ch.send(view=ui.LayoutView(timeout=None).add_item(ui.Container(*view_args, accent_colour=0xF59E0B)))
            await bot.db.add_notice(ch.id, OPEN_KIND, 0)
            sent += 1
        except discord.HTTPException as exc:
            failed += 1
            log.warning("Notice impossible dans %s : %s", ch.id, exc.text or exc)
        await asyncio.sleep(SEND_DELAY)
    lines.append(f"ENVOI TERMINÉ : {sent} message(s) envoyé(s), {failed} échec(s).")
    return lines


async def run_pending_open(bot: "TicketBot") -> None:
    """`data/notify_open_tickets.txt` : `malheur dry` / `malheur send` (+ `limit=N`)."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "notify_open_tickets.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        texts = ((load_preset(tokens[0] if tokens else "") or {}).get("notices") or {}).get(OPEN_KIND)
        if not texts or not {"fr", "en"} <= set(texts):
            raise ValueError(f"aucun texte `notices.{OPEN_KIND}` (fr + en) dans le préréglage")
        if len(bot.guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens[1:] if "=" in t}
        limit = int(opt["limit"]) if opt.get("limit", "").isdigit() else None
        for line in await run_open(bot, bot.guilds[0], texts, "send" in tokens[1:], limit):
            log.info("[notice] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Avertissement des tickets ouverts impossible : %s", exc)


# ====================================================================== old tickets: 72 h notice, then closing

OLD72_KIND = "old_72h"           # the 72 h notice was posted in the channel (sent_at = start of the countdown)
OLD72_DONE = "old_72h_archived"  # the channel was closed and archived
OLD72_CONFIG = "old_72h_auto"    # bot_config: the countdown was started by an explicit « send » (enables the closing)
OLD72_SECONDS = 72 * 3600


async def old_notified(bot: "TicketBot", guild: discord.Guild) -> list[tuple[discord.TextChannel, int]]:
    """Old-system channels that already received the « new system » notice: (channel, opener id)."""
    rows = await bot.db.fetchall("SELECT channel_id, user_id FROM notices WHERE kind = ?", KIND)
    out = []
    for row in rows:
        ch = guild.get_channel(row["channel_id"])
        if isinstance(ch, discord.TextChannel) and await bot.db.get_ticket_by_channel(ch.id) is None:   # never our own tickets
            out.append((ch, row["user_id"]))
    return out


async def run_old72(bot: "TicketBot", guild: discord.Guild, texts: dict, send: bool, limit: int | None = None) -> list[str]:
    targets, skipped = [], {}
    for ch, uid in await old_notified(bot, guild):
        if await bot.db.notice_sent(ch.id, OLD72_KIND):
            skipped["déjà prévenu (72 h)"] = skipped.get("déjà prévenu (72 h)", 0) + 1
        elif not ch.permissions_for(guild.me).send_messages:
            skipped["le bot n'a pas accès au salon"] = skipped.get("le bot n'a pas accès au salon", 0) + 1
        else:
            targets.append((ch, uid))
    targets = targets[:limit] if limit else targets
    lines = [f"Anciens salons à prévenir (fermeture dans 72 h) : {len(targets)}"]
    lines += [f"  ignorés — {k} : {v}" for k, v in skipped.items()]
    if not send:
        lines += [f"  → #{c.name}" for c, _ in targets[:20]]
        lines.append("SIMULATION : aucun message envoyé, aucune fermeture programmée.")
        return lines
    panel = next((p["channel_id"] for p in await bot.db.get_panels(guild.id) if p["channel_id"]), None)
    deadline = int(__import__("time").time()) + OLD72_SECONDS
    when = f"<t:{deadline}:R>"
    sent = failed = 0
    for ch, uid in targets:
        member = guild.get_member(uid)
        fill = lambda text, p: (text.replace("{user}", member.mention if member else "").replace("{when}", when)
                                .replace("{panel}", p))
        try:
            await ch.send(view=ui.LayoutView(timeout=None).add_item(ui.Container(
                emojis.text(fill(texts["fr"], f"<#{panel}>" if panel else "le salon des tickets")),
                ui.Separator(spacing=discord.SeparatorSpacing.large),
                emojis.text(fill(texts["en"], f"<#{panel}>" if panel else "the tickets channel")),
                accent_colour=0xF59E0B)),
                allowed_mentions=discord.AllowedMentions(users=[member] if member else False))
            await bot.db.add_notice(ch.id, OLD72_KIND, uid)
            sent += 1
        except discord.HTTPException as exc:
            failed += 1
            log.warning("Avertissement 72 h impossible dans %s : %s", ch.id, exc.text or exc)
        await asyncio.sleep(SEND_DELAY)
    await bot.db.set_bot_config(OLD72_CONFIG, {"enabled": True})
    lines.append(f"ENVOI TERMINÉ : {sent} message(s) envoyé(s), {failed} échec(s). "
                 f"Fermeture et archivage des salons prévenus le {__import__('datetime').datetime.fromtimestamp(deadline):%d/%m %H:%M} (UTC).")
    return lines


async def archive_due(bot: "TicketBot") -> list[str]:
    """Close (= move to the admin-only archive, nothing is deleted) the old channels whose 72 h are over."""
    if not (await bot.db.get_bot_config(OLD72_CONFIG)).get("enabled") or len(bot.guilds) != 1:
        return []
    guild = bot.guilds[0]
    settings = await bot.db.get_settings(guild.id)
    cutoff = int(__import__("time").time()) - OLD72_SECONDS
    rows = await bot.db.fetchall("SELECT channel_id, user_id FROM notices WHERE kind = ? AND sent_at <= ?", OLD72_KIND, cutoff)
    out = []
    for row in rows:
        ch = guild.get_channel(row["channel_id"])
        if not isinstance(ch, discord.TextChannel) or await bot.db.notice_sent(ch.id, OLD72_DONE):
            continue
        if await bot.db.get_ticket_by_channel(ch.id) is not None:
            continue   # safety: a channel of the new system is never touched here
        try:
            archive_ow = bot.tickets.archive_overwrites(guild, settings)
            category, new_ids = await bot.tickets._pick_category(guild, settings["archive_category_ids"],
                                                                 "📁 Archives tickets", archive_ow)
            if new_ids is not None:
                settings = {**settings, "archive_category_ids": new_ids}
                await bot.db.save_settings(guild.id, settings)
            await ch.send(view=ui.LayoutView(timeout=None).add_item(ui.Container(emojis.text(
                "### :fev_shield: Ticket fermé / Ticket closed\nFermeture automatique (ancien système) — 72 h écoulées. "
                "Ouvre un nouveau ticket si besoin.\nAutomatic closing (old system) — 72 h elapsed. Open a new ticket if needed."),
                accent_colour=0xEF4444)), allowed_mentions=discord.AllowedMentions.none())
            await ch.edit(category=category, overwrites=archive_ow, reason="Fermeture automatique (ancien système, 72 h)")
            await bot.db.add_notice(ch.id, OLD72_DONE, row["user_id"])
            out.append(ch.name)
        except Exception as exc:  # noqa: BLE001 - one channel must never block the others
            log.warning("Archivage impossible pour %s : %s", ch.id, exc)
    return out


async def run_pending_old72(bot: "TicketBot") -> None:
    """`data/notify_old_72h.txt` : `malheur dry` / `malheur send` (+ `limit=N`)."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "notify_old_72h.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        texts = ((load_preset(tokens[0] if tokens else "") or {}).get("notices") or {}).get("old_72h")
        if not texts or not {"fr", "en"} <= set(texts):
            raise ValueError("aucun texte `notices.old_72h` (fr + en) dans le préréglage")
        if len(bot.guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens[1:] if "=" in t}
        limit = int(opt["limit"]) if opt.get("limit", "").isdigit() else None
        for line in await run_old72(bot, bot.guilds[0], texts, "send" in tokens[1:], limit):
            log.info("[notice] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Avertissement 72 h des anciens tickets impossible : %s", exc)
