"""Ticket business logic, shared by slash commands, buttons and the web dashboard."""
from __future__ import annotations

import asyncio
import logging
import os
from typing import TYPE_CHECKING, Optional

import discord

from . import i18n, layouts
from .config import config
from .database import now
from .interactions import QuestionsModal, ReasonModal
from .roblox import clean_username
from .transcript import as_file, build_transcript, save_transcript
from .utils import (expires_text, fmt, is_admin, is_any_staff, is_staff, parse_duration, slugify, ts)

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets")
PO = discord.PermissionOverwrite
CATEGORY_LIMIT = 50

MEMBER_PERMS = dict(view_channel=True, send_messages=True, read_message_history=True, attach_files=True,
                    embed_links=True, add_reactions=True, use_application_commands=True)
STAFF_PERMS = {**MEMBER_PERMS, "manage_messages": True}
BOT_PERMS = {**STAFF_PERMS, "manage_channels": True, "manage_permissions": True}


class TicketError(Exception):
    """Expected, user-facing error."""


class TicketService:
    def __init__(self, bot: "TicketBot"):
        self.bot = bot
        self.db = bot.db
        self.open_channels: dict[int, int] = {}            # channel_id -> ticket_id
        self.close_requests: dict[int, tuple[int, Optional[str]]] = {}
        self._locks: dict[tuple[int, int], asyncio.Lock] = {}
        self._busy: set[int] = set()

    async def load(self) -> None:
        rows = await self.db.fetchall("SELECT id, channel_id FROM tickets WHERE status = 'open'")
        self.open_channels = {r["channel_id"]: r["id"] for r in rows if r["channel_id"]}

    # ================================================================ helpers

    @staticmethod
    async def reply(interaction: discord.Interaction, view: discord.ui.LayoutView, ephemeral: bool = True) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(view=view, ephemeral=ephemeral)
        else:
            await interaction.response.send_message(view=view, ephemeral=ephemeral)

    def owners(self) -> set[int]:
        return config.OWNER_IDS

    async def log_event(self, guild: discord.Guild, title: str, lines: list[str], color: int,
                        html: str | None = None, file_name: str | None = None, channel_key: str = "log_channel_id"):
        settings = await self.db.get_settings(guild.id)
        channel = guild.get_channel(int(settings.get(channel_key) or 0))
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            kwargs = {}
            if html and file_name:
                kwargs["file"] = as_file(html, file_name)
            await channel.send(view=layouts.card(title, lines, color, footer=f"{guild.name}",
                                                 file_name=file_name if html else None),
                               allowed_mentions=discord.AllowedMentions.none(), **kwargs)
        except discord.HTTPException as exc:
            log.warning("Log channel error on %s: %s", guild.id, exc)

    async def _context(self, ticket: dict) -> tuple[dict, Optional[dict]]:
        settings = await self.db.get_settings(ticket["guild_id"])
        ttype = await self.db.get_type(ticket["type_id"]) if ticket.get("type_id") else None
        return settings, ttype

    async def _load(self, interaction: discord.Interaction, ticket: Optional[dict], need: str | None,
                    status: str | None = "open") -> Optional[tuple[dict, dict, Optional[dict]]]:
        """Validate a ticket + caller permissions. Replies with an error and returns None on failure."""
        if not ticket or ticket["guild_id"] != interaction.guild_id:
            await self.reply(interaction, layouts.error("Ce salon n'est pas un ticket."))
            return None
        if status and ticket["status"] != status:
            text = {"open": "Ce ticket est déjà fermé.", "closed": "Ce ticket est toujours ouvert."}.get(status, "")
            await self.reply(interaction, layouts.error(text or "Action impossible dans cet état."))
            return None
        settings, ttype = await self._context(ticket)
        member = interaction.user
        if need == "staff" and not is_staff(member, settings, ttype, self.owners()):
            await self.reply(interaction, layouts.error("Cette action est réservée au staff."))
            return None
        if need == "admin" and not is_admin(member, settings, self.owners()):
            await self.reply(interaction, layouts.error("Cette action est réservée aux administrateurs."))
            return None
        if need == "participant":
            allowed = (member.id == ticket["owner_id"] or member.id in ticket["participants"]
                       or is_staff(member, settings, ttype, self.owners()))
            if not allowed:
                await self.reply(interaction, layouts.error(i18n.t(settings, ticket.get("language"),
                                                                   "err_not_participant")))
                return None
        return ticket, settings, ttype

    async def load_by_id(self, interaction, ticket_id: int, need: str | None, status: str | None = "open"):
        return await self._load(interaction, await self.db.get_ticket(ticket_id), need, status)

    async def load_by_channel(self, interaction, need: str | None, status: str | None = "open"):
        return await self._load(interaction, await self.db.get_ticket_by_channel(interaction.channel_id), need, status)

    def build_overwrites(self, guild: discord.Guild, ticket: dict, ttype: Optional[dict], settings: dict) -> dict:
        ow: dict = {guild.default_role: PO(view_channel=False), guild.me: PO(**BOT_PERMS)}
        lock = bool(settings.get("claim_lock") and ticket.get("claimed_by"))
        staff_roles = set(map(int, settings["staff_role_ids"])) | set(map(int, (ttype or {}).get("staff_role_ids", [])))
        staff_roles |= set(self._language_roles(ticket, settings))
        for rid in staff_roles:
            role = guild.get_role(rid)
            if role:
                ow[role] = PO(**{**STAFF_PERMS, "send_messages": not lock})
        for rid in map(int, settings["admin_role_ids"]):
            role = guild.get_role(rid)
            if role:
                ow[role] = PO(**STAFF_PERMS)
        for uid in [ticket["owner_id"], *ticket.get("participants", [])]:
            target = guild.get_member(uid) or discord.Object(uid, type=discord.Member)
            ow[target] = PO(**MEMBER_PERMS)
        if lock:
            claimer = guild.get_member(ticket["claimed_by"])
            if claimer:
                ow[claimer] = PO(**STAFF_PERMS)
        return ow

    def archive_overwrites(self, guild: discord.Guild, settings: dict) -> dict:
        ow: dict = {guild.default_role: PO(view_channel=False), guild.me: PO(**BOT_PERMS)}
        for rid in map(int, settings["admin_role_ids"]):
            role = guild.get_role(rid)
            if role:
                ow[role] = PO(view_channel=True, read_message_history=True, send_messages=True)
        return ow

    async def _pick_category(self, guild: discord.Guild, ids: list, base_name: str,
                             overwrites: dict) -> tuple[discord.CategoryChannel, Optional[list[int]]]:
        """First configured category with room (<50 channels); creates an overflow one if needed."""
        valid: list[int] = []
        for cid in ids:
            category = guild.get_channel(int(cid))
            if isinstance(category, discord.CategoryChannel):
                valid.append(category.id)
                if len(category.channels) < CATEGORY_LIMIT:
                    return category, (valid if len(valid) != len(ids) else None)
        name = base_name if not valid else f"{base_name} {len(valid) + 1}"
        category = await guild.create_category(name, overwrites=overwrites, reason="Catégorie de tickets (débordement)")
        return category, [*valid, category.id]

    @staticmethod
    def _language_roles(ticket: dict, settings: dict) -> list[int]:
        """Roles of the staff speaking the ticket's language (Paramètres > Langues)."""
        lang = ticket.get("language") or settings["default_language"]
        return [int(r) for r in settings.get("language_role_ids", {}).get(lang, [])]

    def _channel_name(self, template: str, ticket: dict, ttype: Optional[dict], owner) -> str:
        return slugify(fmt(template, number=f"{ticket['number']:04d}", type=(ttype or {}).get("name", "ticket"),
                           user=getattr(owner, "name", str(ticket["owner_id"])),
                           priority=layouts.PRIORITIES.get(ticket.get("priority") or "normal", layouts.PRIORITIES["normal"])[0],
                           priority_name=ticket.get("priority", "normal"),
                           lang=i18n.LANGUAGES.get(ticket.get("language") or "", ("",))[0],   # the flag: 🇫🇷
                           lang_code=ticket.get("language") or ""))                            # the code: fr

    async def rename_for_ticket(self, channel, guild: discord.Guild, ticket: dict, settings: dict) -> None:
        """Rename the channel from the name template (priority emoji, type, language…). Discord allows only 2 renames per
        10 minutes per channel: the rename runs in the background so a command never waits on that limit."""
        ttype = await self.db.get_type(ticket["type_id"]) if ticket.get("type_id") else None
        template = (ttype or {}).get("channel_name_template") or settings["channel_name_template"]
        name = self._channel_name(template, ticket, ttype, guild.get_member(ticket["owner_id"]))
        if name == channel.name:
            return

        async def job():
            try:
                await self._with_safe_name(channel.edit, name, reason="Mise à jour du nom du ticket")
            except discord.HTTPException as exc:
                log.warning("Renommage du salon %s impossible : %s", channel.id, exc.text or exc)
        task = asyncio.create_task(job())
        self.bot._background.add(task)
        task.add_done_callback(self.bot._background.discard)

    @staticmethod
    async def _with_safe_name(call, name: str, **kwargs):
        """`await call(name=name, **kwargs)`; if Discord refuses a name with emoji, retry with an ASCII-only name
        (a ticket must never fail to open because of a flag in its channel name)."""
        try:
            return await call(name=name, **kwargs)
        except discord.HTTPException as exc:
            if exc.status != 400 or name.isascii():
                raise
            fallback = slugify(name, ascii_only=True)
            log.warning("Nom de salon %r refusé par Discord, nouvel essai avec %r", name, fallback)
            return await call(name=fallback, **kwargs)

    def _mentions(self, ticket: dict, ttype: Optional[dict], settings: dict) -> str:
        parts = [f"<@{ticket['owner_id']}>"]
        if settings.get("ping_staff_on_open"):
            roles = list((ttype or {}).get("ping_role_ids", []))
            roles += [r for r in self._language_roles(ticket, settings) if r not in roles]
            parts += [f"<@&{rid}>" for rid in roles]
        return " ".join(parts)

    def _welcome(self, ticket: dict, ttype: Optional[dict], settings: dict, guild: discord.Guild) -> str:
        lang = ticket.get("language")
        ltype = i18n.localize_type(ttype, lang) or {}
        template = ltype.get("welcome_message") or i18n.t(settings, lang, "welcome")
        return fmt(template, user=f"<@{ticket['owner_id']}>", type=ltype.get("name", "Ticket"),
                   number=f"{ticket['number']:04d}", guild=guild.name)

    def tr(self, settings: dict, ticket: Optional[dict], key: str, **values) -> str:
        return i18n.t(settings, (ticket or {}).get("language"), key, **values)

    async def refresh_control(self, guild: discord.Guild, ticket: dict) -> None:
        channel = guild.get_channel(ticket["channel_id"] or 0)
        if not channel or not ticket.get("control_message_id"):
            return
        settings, ttype = await self._context(ticket)
        view = layouts.ticket_view(ticket, ttype, guild.get_member(ticket["owner_id"]), settings,
                                   self._welcome(ticket, ttype, settings, guild),
                                   self._mentions(ticket, ttype, settings))
        try:
            await channel.get_partial_message(ticket["control_message_id"]).edit(view=view)
        except discord.HTTPException:
            pass

    # ================================================================ opening

    async def check_can_open(self, member: discord.Member, ttype: dict, settings: dict,
                             lang: Optional[str] = None) -> Optional[str]:
        entry = await self.db.get_active_blacklist(member.guild.id, member.id)
        if entry:
            return i18n.t(settings, lang, "blacklisted", reason=entry["reason"],
                          expires=expires_text(entry["expires_at"], i18n.t(settings, lang, "permanent")))
        required = set(map(int, ttype.get("required_role_ids", [])))
        if required and not any(r.id in required for r in member.roles):
            return i18n.t(settings, lang, "missing_role")
        limit = int(settings.get("max_open_tickets") or 0)
        if limit > 0:
            mine = await self.db.get_open_tickets_of(member.guild.id, member.id)
            if len(mine) >= limit:
                return i18n.t(settings, lang, "limit_reached", max=limit, count=len(mine),
                              channels=", ".join(f"<#{t['channel_id']}>" for t in mine))
        return None

    async def handle_open_request(self, interaction: discord.Interaction, type_id: int,
                                  lang: Optional[str] = None) -> None:
        """lang = language picked on a translated panel; otherwise detected from the member's Discord client."""
        if not interaction.guild:
            return
        settings = await self.db.get_settings(interaction.guild_id)
        lang = i18n.resolve(settings, lang, interaction.locale)
        ttype = await self.db.get_type(type_id)
        if not ttype or ttype["guild_id"] != interaction.guild_id or not ttype["enabled"]:
            return await self.reply(interaction, layouts.error(i18n.t(settings, lang, "err_type_gone")))
        problem = await self.check_can_open(interaction.user, ttype, settings, lang)
        if problem:
            return await self.reply(interaction, layouts.error(problem))
        if ttype["questions"]:
            await interaction.response.send_modal(QuestionsModal(ttype, settings, lang))
        else:
            await self.create_ticket(interaction, ttype, [], lang)

    async def create_ticket(self, interaction: discord.Interaction, ttype: dict, answers: list[dict],
                            lang: Optional[str] = None) -> None:
        guild, member = interaction.guild, interaction.user
        await interaction.response.defer(ephemeral=True, thinking=True)
        lock = self._locks.setdefault((guild.id, member.id), asyncio.Lock())
        async with lock:
            settings = await self.db.get_settings(guild.id)
            lang = i18n.resolve(settings, lang, interaction.locale)
            problem = await self.check_can_open(member, ttype, settings, lang)  # re-check (modal may have taken time)
            if problem:
                return await self.reply(interaction, layouts.error(problem))
            try:
                ticket = await self._create_channel(guild, member, ttype, settings, answers, lang)
            except discord.Forbidden:
                return await self.reply(interaction, layouts.error(
                    "Je n'ai pas les permissions nécessaires (Gérer les salons / Gérer les rôles)."))
            except discord.HTTPException as exc:
                log.exception("Ticket creation failed")
                return await self.reply(interaction, layouts.error(f"Création impossible : {exc.text}"))
        await self.reply(interaction, layouts.ok(i18n.t(settings, lang, "opened_ephemeral",
                                                        channel=f"<#{ticket['channel_id']}>")))

    async def _create_channel(self, guild: discord.Guild, member: discord.Member, ttype: dict,
                              settings: dict, answers: list[dict], lang: Optional[str] = None) -> dict:
        number = await self.db.next_ticket_number(guild.id)
        lang = lang or settings["default_language"]
        draft = {"number": number, "owner_id": member.id, "participants": [], "priority": "normal",
                 "claimed_by": None, "language": lang}
        base_ow = {guild.default_role: PO(view_channel=False), guild.me: PO(**BOT_PERMS)}
        category, new_ids = await self._pick_category(guild, ttype["discord_category_ids"],
                                                      f"🎫 {ttype['name']}", base_ow)
        if new_ids is not None:
            await self.db.update_type(ttype["id"], discord_category_ids=new_ids)
        template = ttype.get("channel_name_template") or settings["channel_name_template"]
        channel = await self._with_safe_name(
            guild.create_text_channel, self._channel_name(template, draft, ttype, member), category=category,
            overwrites=self.build_overwrites(guild, draft, ttype, settings),
            topic=f"Ticket #{number:04d} • {member} ({member.id}) • {ttype['name']} • {i18n.label(lang)}",
            reason=f"Ticket ouvert par {member}",
        )
        roblox: dict = {}
        group_id = settings.get("roblox_group_id")
        pseudo = self.roblox_name_from_answers(answers) if group_id else ""
        if pseudo:   # never blocks the ticket: a failed check is shown as such, with a « recheck » button
            roblox = await self.bot.roblox.check(pseudo, int(group_id))
        tid = await self.db.create_ticket(guild_id=guild.id, number=number, channel_id=channel.id,
                                          owner_id=member.id, type_id=ttype["id"], answers=answers, language=lang,
                                          roblox=roblox)
        ticket = await self.db.get_ticket(tid)
        self.open_channels[channel.id] = tid
        msg = await channel.send(
            view=layouts.ticket_view(ticket, ttype, member, settings, self._welcome(ticket, ttype, settings, guild),
                                     self._mentions(ticket, ttype, settings)),
            allowed_mentions=discord.AllowedMentions(users=True, roles=True, everyone=False),
        )
        try:
            await msg.pin()
        except discord.HTTPException:
            pass
        await self.db.update_ticket(tid, control_message_id=msg.id)
        await self.db.log(guild.id, "open", member.id, tid, ttype["name"])
        await self.log_event(guild, "🎫 Ticket ouvert", [
            f"**Ticket** #{number:04d} — {ttype['name']} ({channel.mention})",
            f"**Membre** {member.mention} (`{member.id}`)",
            f"**Langue** {i18n.label(lang)}",
        ], layouts.COLOR_OK)
        return {**ticket, "control_message_id": msg.id}

    # ================================================================ roblox group check

    @staticmethod
    def roblox_name_from_answers(answers: list[dict]) -> str:
        """The username typed in the form question whose label mentions « Roblox » (e.g. « Pseudo Roblox »)."""
        for qa in answers or []:
            if "roblox" in (qa.get("question") or "").casefold():
                return clean_username(qa.get("answer"))
        return ""

    async def recheck_roblox(self, guild: discord.Guild, ticket: dict, actor_id: int | None = None) -> dict:
        settings = await self.db.get_settings(guild.id)
        previous = ticket.get("roblox") or {}
        group_id = settings.get("roblox_group_id")
        if not group_id or not previous.get("name"):
            raise TicketError("Aucun contrôle Roblox pour ce ticket.")
        if now() - int(previous.get("checked_at") or 0) < 10:
            raise TicketError(self.tr(settings, ticket, "roblox_wait"))
        result = await self.bot.roblox.check(previous["name"], int(group_id), force=True,
                                             user_id=previous.get("user_id"))
        await self.db.update_ticket(ticket["id"], roblox=result)
        await self.refresh_control(guild, {**ticket, "roblox": result})
        await self.db.log(guild.id, "roblox_recheck", actor_id, ticket["id"], result["status"])
        return result

    async def button_roblox(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "participant")
        if not loaded:
            return
        await interaction.response.defer(ephemeral=True)
        try:
            await self.recheck_roblox(interaction.guild, loaded[0], interaction.user.id)
            await self.reply(interaction, layouts.ok(self.tr(loaded[1], loaded[0], "roblox_rechecked")))
        except TicketError as exc:
            await self.reply(interaction, layouts.error(str(exc)))

    # ================================================================ claim

    async def claim(self, guild: discord.Guild, ticket: dict, staff: discord.Member) -> None:
        settings, ttype = await self._context(ticket)
        if ticket["claimed_by"] and ticket["claimed_by"] != staff.id:
            raise TicketError(f"Ce ticket est déjà pris en charge par <@{ticket['claimed_by']}>.")
        ticket = {**ticket, "claimed_by": staff.id}
        await self.db.update_ticket(ticket["id"], claimed_by=staff.id)
        channel = guild.get_channel(ticket["channel_id"])
        if settings.get("claim_lock") and channel:
            await channel.edit(overwrites=self.build_overwrites(guild, ticket, ttype, settings))
        await self.refresh_control(guild, ticket)
        if channel:
            await channel.send(view=layouts.ok(self.tr(settings, ticket, "claimed", staff=staff.mention,
                                                   user=f"<@{ticket['owner_id']}>", number=ticket["number"])),
                               allowed_mentions=discord.AllowedMentions.none())
        await self.db.log(guild.id, "claim", staff.id, ticket["id"])
        await self.log_event(guild, "🙋 Ticket claim", [
            f"**Ticket** #{ticket['number']:04d} (<#{ticket['channel_id']}>)", f"**Staff** {staff.mention}"],
            layouts.COLOR_INFO)

    async def unclaim(self, guild: discord.Guild, ticket: dict, staff: discord.Member) -> None:
        settings, ttype = await self._context(ticket)
        if not ticket["claimed_by"]:
            raise TicketError("Ce ticket n'est pris en charge par personne.")
        if ticket["claimed_by"] != staff.id and not is_admin(staff, settings, self.owners()):
            raise TicketError("Seul le membre du staff qui a claim ce ticket (ou un admin) peut le libérer.")
        ticket = {**ticket, "claimed_by": None}
        await self.db.update_ticket(ticket["id"], claimed_by=None)
        channel = guild.get_channel(ticket["channel_id"])
        if settings.get("claim_lock") and channel:
            await channel.edit(overwrites=self.build_overwrites(guild, ticket, ttype, settings))
        await self.refresh_control(guild, ticket)
        if channel:
            await channel.send(view=layouts.notice(self.tr(settings, ticket, "unclaimed", staff=staff.mention,
                                                       user=f"<@{ticket['owner_id']}>")),
                               allowed_mentions=discord.AllowedMentions.none())
        await self.db.log(guild.id, "unclaim", staff.id, ticket["id"])

    async def transfer(self, guild: discord.Guild, ticket: dict, actor: discord.Member, target: discord.Member):
        settings, ttype = await self._context(ticket)
        if not is_staff(target, settings, ttype, self.owners()):
            raise TicketError(f"{target.mention} ne fait pas partie du staff de ce type de ticket.")
        if ticket["claimed_by"] not in (None, actor.id) and not is_admin(actor, settings, self.owners()):
            raise TicketError("Seul le staff qui a claim ce ticket (ou un admin) peut le transférer.")
        ticket = {**ticket, "claimed_by": target.id}
        await self.db.update_ticket(ticket["id"], claimed_by=target.id)
        channel = guild.get_channel(ticket["channel_id"])
        if channel:
            if settings.get("claim_lock"):
                await channel.edit(overwrites=self.build_overwrites(guild, ticket, ttype, settings))
            await channel.send(view=layouts.ok(self.tr(settings, ticket, "ticket_transferred", user=target.mention,
                                                       staff=actor.mention)))
        await self.refresh_control(guild, ticket)
        await self.db.log(guild.id, "transfer", actor.id, ticket["id"], str(target.id))

    # ================================================================ closing

    async def close_ticket(self, guild: discord.Guild, ticket: dict, closer: Optional[discord.Member],
                           reason: Optional[str]) -> None:
        if ticket["id"] in self._busy:
            raise TicketError("Une action est déjà en cours sur ce ticket.")
        self._busy.add(ticket["id"])
        try:
            await self._close(guild, ticket, closer, reason)
        finally:
            self._busy.discard(ticket["id"])

    async def _close(self, guild, ticket, closer, reason) -> None:
        settings, ttype = await self._context(ticket)
        lang = ticket.get("language")
        type_name = (ttype or {}).get("name", "Ticket")
        member_type_name = (i18n.localize_type(ttype, lang) or {}).get("name", type_name)
        channel = guild.get_channel(ticket["channel_id"] or 0)
        owner = guild.get_member(ticket["owner_id"])
        if owner is None:
            try:
                owner = await self.bot.fetch_user(ticket["owner_id"])
            except discord.HTTPException:
                owner = None

        html, file_name, path = None, f"transcript-{ticket['number']:04d}.html", ticket.get("transcript_file")
        if isinstance(channel, discord.TextChannel):
            html, _ = await build_transcript(channel, ticket, member_type_name, owner,
                                             labels=self._transcript_labels(settings, ticket))
            path = save_transcript(config.TRANSCRIPTS_DIR, guild.id, ticket["id"], html)

        closed_at = now()
        await self.db.update_ticket(ticket["id"], status="closed", closed_at=closed_at,
                                    closed_by=closer.id if closer else None, close_reason=reason,
                                    transcript_file=path)
        ticket = await self.db.get_ticket(ticket["id"])
        self.open_channels.pop(ticket["channel_id"], None)
        self.close_requests.pop(ticket["id"], None)
        staff_text = closer.mention if closer else "le système"

        # 1) DM the owner with the transcript
        dm_ok = False
        if owner and settings.get("dm_transcript") and html:
            dm_reason = await self._translated_reason(guild, settings, ticket, reason)
            text = self.tr(settings, ticket, "dm_close", number=f"{ticket['number']:04d}", type=member_type_name,
                           guild=guild.name, staff=str(closer) if closer else self.tr(settings, ticket, "system"),
                           reason=dm_reason or self.tr(settings, ticket, "none"))
            try:
                await owner.send(view=layouts.dm_close_view(text, file_name, guild, settings, lang),
                                 file=as_file(html, file_name))
                dm_ok = True
                if settings.get("rating_enabled"):
                    await owner.send(view=layouts.rating_view(
                        ticket, self.tr(settings, ticket, "rating_prompt", number=f"{ticket['number']:04d}"), settings))
            except discord.HTTPException:
                pass

        # 2) Copy in the transcript channel + log
        claimer = f"<@{ticket['claimed_by']}>" if ticket["claimed_by"] else "—"
        info = [f"**Ticket** #{ticket['number']:04d} — {type_name}",
                f"**Propriétaire** <@{ticket['owner_id']}>",
                f"**Fermé par** {staff_text}",
                f"**Claim** {claimer}",
                f"**Langue** {i18n.label(lang or settings['default_language'])}",
                f"**Raison** {reason or 'Aucune'}",
                f"**Ouvert** {ts(ticket['created_at'], 'f')} • **Durée** {ts(ticket['created_at'], 'R')}",
                f"**MP envoyé** {'✅' if dm_ok else '❌'}"]
        await self.log_event(guild, "📄 Transcription", info, layouts.COLOR_INFO, html, file_name,
                             channel_key="transcript_channel_id")
        await self.log_event(guild, "🔒 Ticket fermé", info, layouts.COLOR_ERR)

        # 3) Move the channel to the admin-only archive
        if isinstance(channel, discord.TextChannel):
            archive_ow = self.archive_overwrites(guild, settings)
            category, new_ids = await self._pick_category(guild, settings["archive_category_ids"],
                                                          "📁 Archives tickets", archive_ow)
            if new_ids is not None:
                settings = {**settings, "archive_category_ids": new_ids}
                await self.db.save_settings(guild.id, settings)
            await self._with_safe_name(channel.edit, self._channel_name(settings["closed_name_template"], ticket, ttype, owner),
                                       category=category, overwrites=archive_ow, reason=f"Ticket fermé ({staff_text})")
            await channel.send(view=layouts.archived_view(ticket, closer.id if closer else None, reason),
                               allowed_mentions=discord.AllowedMentions.none())
        await self.db.log(guild.id, "close", closer.id if closer else None, ticket["id"], reason)

    async def _translated_reason(self, guild: discord.Guild, settings: dict, ticket: dict,
                                 reason: Optional[str]) -> Optional[str]:
        """The staff writes the close reason in its language: the member receives it in the ticket's language."""
        translations = getattr(self.bot, "translations", None)
        lang = ticket.get("language") or settings["default_language"]
        if (not reason or not translations or not settings.get("translation_enabled") or not ticket.get("translate", 1)
                or lang == settings.get("staff_language")):
            return reason
        result = await translations.translate(guild.id, settings, reason, lang)
        return result.text if result else reason

    def _transcript_labels(self, settings: dict, ticket: dict) -> dict:
        return {k: self.tr(settings, ticket, f"tr_{k}") for k in ("opened", "closed", "messages", "generated")} | {
            "lang": ticket.get("language") or settings["default_language"]}

    async def set_language(self, guild: discord.Guild, ticket: dict, lang: str, actor: discord.Member) -> None:
        settings, ttype = await self._context(ticket)
        if lang not in settings["languages"]:
            raise TicketError("Cette langue n'est pas activée sur le serveur (dashboard > Paramètres > Langues).")
        ticket = {**ticket, "language": lang}
        await self.db.update_ticket(ticket["id"], language=lang)
        channel = guild.get_channel(ticket["channel_id"] or 0)
        if channel and ticket["status"] == "open":
            await channel.edit(overwrites=self.build_overwrites(guild, ticket, ttype, settings))
            await channel.send(view=layouts.notice(self.tr(settings, ticket, "language_set",
                                                           language=i18n.label(lang))))
        await self.refresh_control(guild, ticket)
        await self.db.log(guild.id, "language", actor.id, ticket["id"], lang)

    # ================================================================ reopen / delete

    async def reopen(self, guild: discord.Guild, ticket: dict, admin: discord.Member) -> None:
        settings, ttype = await self._context(ticket)
        channel = guild.get_channel(ticket["channel_id"] or 0)
        if not isinstance(channel, discord.TextChannel):
            raise TicketError("Le salon de ce ticket n'existe plus, il ne peut pas être réouvert.")
        ticket = {**ticket, "status": "open"}
        base_ow = {guild.default_role: PO(view_channel=False), guild.me: PO(**BOT_PERMS)}
        category, new_ids = await self._pick_category(guild, (ttype or {}).get("discord_category_ids", []),
                                                      f"🎫 {(ttype or {}).get('name', 'Tickets')}", base_ow)
        if ttype and new_ids is not None:
            await self.db.update_type(ttype["id"], discord_category_ids=new_ids)
        template = (ttype or {}).get("channel_name_template") or settings["channel_name_template"]
        owner = guild.get_member(ticket["owner_id"])
        await self._with_safe_name(channel.edit, self._channel_name(template, ticket, ttype, owner), category=category,
                                   overwrites=self.build_overwrites(guild, ticket, ttype, settings),
                                   reason=f"Ticket réouvert par {admin}")
        await self.db.update_ticket(ticket["id"], status="open", closed_at=None, closed_by=None, close_reason=None,
                                    reopen_count=ticket["reopen_count"] + 1, last_activity=now(),
                                    inactivity_warned=0)
        self.open_channels[channel.id] = ticket["id"]
        await channel.send(view=layouts.ok(self.tr(settings, ticket, "reopened", user=f"<@{ticket['owner_id']}>",
                                                   staff=admin.mention),
                                           self.tr(settings, ticket, "reopened_title")),
                           allowed_mentions=discord.AllowedMentions(users=True))
        await self.db.log(guild.id, "reopen", admin.id, ticket["id"])
        await self.log_event(guild, "🔓 Ticket réouvert", [
            f"**Ticket** #{ticket['number']:04d} ({channel.mention})", f"**Admin** {admin.mention}"], layouts.COLOR_OK)

    async def delete(self, guild: discord.Guild, ticket: dict, admin: Optional[discord.Member]) -> None:
        channel = guild.get_channel(ticket["channel_id"] or 0)
        path = ticket.get("transcript_file")
        if isinstance(channel, discord.TextChannel) and ticket["status"] == "open":
            settings, ttype = await self._context(ticket)
            html, _ = await build_transcript(channel, ticket, (ttype or {}).get("name", "Ticket"),
                                             guild.get_member(ticket["owner_id"]),
                                             labels=self._transcript_labels(settings, ticket))
            path = save_transcript(config.TRANSCRIPTS_DIR, guild.id, ticket["id"], html)
        await self.db.update_ticket(ticket["id"], status="deleted", transcript_file=path,
                                    closed_at=ticket.get("closed_at") or now())
        self.open_channels.pop(ticket["channel_id"], None)
        if channel:
            await channel.delete(reason=f"Ticket supprimé par {admin or 'le système'}")
        await self.db.log(guild.id, "delete", admin.id if admin else None, ticket["id"])
        await self.log_event(guild, "🗑️ Ticket supprimé", [
            f"**Ticket** #{ticket['number']:04d}", f"**Par** {admin.mention if admin else 'Système'}"],
            layouts.COLOR_MUTED)

    # ================================================================ members management

    async def set_participant(self, guild: discord.Guild, ticket: dict, user: discord.Member, add: bool,
                              actor: discord.Member) -> None:
        settings, ttype = await self._context(ticket)
        participants = set(ticket["participants"])
        if user.id == ticket["owner_id"]:
            raise TicketError("C'est le propriétaire du ticket.")
        if add:
            participants.add(user.id)
        else:
            participants.discard(user.id)
        ticket = {**ticket, "participants": sorted(participants)}
        await self.db.update_ticket(ticket["id"], participants=ticket["participants"])
        channel = guild.get_channel(ticket["channel_id"])
        ow = self.build_overwrites(guild, ticket, ttype, settings)
        if not add:
            ow[user] = PO(view_channel=False)
        await channel.edit(overwrites=ow)
        await channel.send(view=layouts.notice(self.tr(
            settings, ticket, "participant_added" if add else "participant_removed",
            user=user.mention, staff=actor.mention)),
            allowed_mentions=discord.AllowedMentions(users=[user]) if add else discord.AllowedMentions.none())
        await self.db.log(guild.id, "add" if add else "remove", actor.id, ticket["id"], str(user.id))

    # ================================================================ blacklist

    async def blacklist(self, guild: discord.Guild, user: discord.abc.User, moderator: discord.Member,
                        reason: str, duration: str | None) -> dict:
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise TicketError("Une raison (3 caractères minimum) est obligatoire.")
        try:
            seconds = parse_duration(duration)
        except ValueError as exc:
            raise TicketError(str(exc))
        settings = await self.db.get_settings(guild.id)
        if user.bot:
            raise TicketError("Impossible de blacklister un bot.")
        if user.id == moderator.id:
            raise TicketError("Tu ne peux pas te blacklister toi-même.")
        target = guild.get_member(user.id)
        if target and is_admin(target, settings, self.owners()):
            raise TicketError("Impossible de blacklister un administrateur.")
        expires_at = now() + seconds if seconds else None
        entry_id = await self.db.add_blacklist(guild.id, user.id, moderator.id, reason, expires_at)
        entry = await self.db.fetchone("SELECT * FROM blacklist WHERE id = ?", entry_id)
        history = await self.db.blacklist_history(guild.id, user.id)
        await self.db.log(guild.id, "blacklist", moderator.id, None, f"{user.id}: {reason}")
        await self.log_event(guild, "⛔ Membre blacklisté des tickets", [
            f"**Membre** {user.mention} (`{user.id}`)", f"**Modérateur** {moderator.mention}",
            f"**Raison** {reason}", f"**Expiration** {expires_text(expires_at)}",
            f"**Sanctions au total** {len(history)}"], layouts.COLOR_ERR)
        if settings.get("dm_on_blacklist"):
            try:
                await user.send(view=layouts.error(i18n.t(settings, None, "dm_blacklist", guild=guild.name,
                                                       reason=reason, expires=expires_text(
                                                           expires_at, i18n.t(settings, None, "permanent")))))
            except discord.HTTPException:
                pass
        return {**entry, "_history": len(history)}

    async def unblacklist(self, guild: discord.Guild, user_id: int, moderator: Optional[discord.Member],
                          reason: str) -> None:
        if not await self.db.revoke_blacklist(guild.id, user_id, moderator.id if moderator else None, reason):
            raise TicketError("Ce membre n'a aucune sanction active.")
        settings = await self.db.get_settings(guild.id)
        await self.db.log(guild.id, "unblacklist", moderator.id if moderator else None, None, f"{user_id}: {reason}")
        await self.log_event(guild, "✅ Blacklist levée", [
            f"**Membre** <@{user_id}> (`{user_id}`)",
            f"**Par** {moderator.mention if moderator else 'Expiration automatique'}",
            f"**Raison** {reason}"], layouts.COLOR_OK)
        if settings.get("dm_on_blacklist"):
            try:
                user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
                await user.send(view=layouts.ok(i18n.t(settings, None, "dm_unblacklist", guild=guild.name)))
            except discord.HTTPException:
                pass

    async def blacklist_from_interaction(self, interaction, target, duration: str, reason: str) -> None:
        settings = await self.db.get_settings(interaction.guild_id)
        types = await self.db.get_types(interaction.guild_id)
        if not is_any_staff(interaction.user, settings, types, self.owners()):
            return await self.reply(interaction, layouts.error("Réservé aux modérateurs."))
        try:
            entry = await self.blacklist(interaction.guild, target, interaction.user, reason, duration)
        except TicketError as exc:
            return await self.reply(interaction, layouts.error(str(exc)))
        await self.reply(interaction, layouts.blacklist_card(entry, target, "⛔ Membre blacklisté",
                                                             history_count=entry["_history"]))

    # ================================================================ panels

    async def publish_panel(self, panel_id: int, channel_id: int | None = None) -> discord.Message:
        panel = await self.db.get_panel(panel_id)
        if not panel:
            raise TicketError("Panel introuvable.")
        guild = self.bot.get_guild(panel["guild_id"])
        target_id = channel_id or panel["channel_id"]
        channel = guild and guild.get_channel(int(target_id or 0))
        if not isinstance(channel, discord.TextChannel):
            raise TicketError("Salon du panel invalide.")
        settings = await self.db.get_settings(guild.id)
        types = [t for t in await self.db.get_types(guild.id) if t["id"] in panel["type_ids"]]
        view = layouts.panel_view(panel, types, settings)
        message = None
        if panel["message_id"] and panel["channel_id"] == channel.id:
            try:
                message = await channel.get_partial_message(panel["message_id"]).edit(view=view)
            except discord.NotFound:
                message = None
        elif panel["message_id"] and panel["channel_id"]:
            old = guild.get_channel(panel["channel_id"])
            if old:
                try:
                    await old.get_partial_message(panel["message_id"]).delete()
                except discord.HTTPException:
                    pass
        if message is None:
            message = await channel.send(view=view)
        await self.db.update_panel(panel_id, channel_id=channel.id, message_id=message.id)
        return message

    async def refresh_panels(self, guild_id: int) -> None:
        for panel in await self.db.get_panels(guild_id):
            if panel["message_id"]:
                try:
                    await self.publish_panel(panel["id"])
                except (TicketError, discord.HTTPException) as exc:
                    log.warning("Panel %s refresh failed: %s", panel["id"], exc)

    # ================================================================ button handlers

    async def button_claim(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            try:
                await self.claim(interaction.guild, loaded[0], interaction.user)
                await self.reply(interaction, layouts.ok("Tu as pris en charge ce ticket."))
            except TicketError as exc:
                await self.reply(interaction, layouts.error(str(exc)))

    async def button_unclaim(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            try:
                await self.unclaim(interaction.guild, loaded[0], interaction.user)
                await self.reply(interaction, layouts.ok("Ticket libéré."))
            except TicketError as exc:
                await self.reply(interaction, layouts.error(str(exc)))

    async def button_close(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, None)
        if not loaded:
            return
        ticket, settings, ttype = loaded
        if not is_staff(interaction.user, settings, ttype, self.owners()):
            return await self.reply(interaction, layouts.error(self.tr(settings, ticket, "err_only_staff_close")))

        async def done(inter: discord.Interaction, reason: Optional[str]):
            await inter.response.defer(ephemeral=True, thinking=True)
            await self.run_close(inter, ticket, reason)

        # The close reason is sent to the member: the modal follows the staff member's own Discord language
        staff_lang = i18n.resolve(settings, None, interaction.locale)
        await interaction.response.send_modal(ReasonModal(
            i18n.t(settings, staff_lang, "modal_close_title", number=f"{ticket['number']:04d}"),
            i18n.t(settings, staff_lang, "modal_close_label"),
            bool(settings.get("close_reason_required")), done, i18n.t(settings, staff_lang, "modal_close_placeholder")))

    async def run_close(self, interaction, ticket: dict, reason: Optional[str], closer=None):
        try:
            await self.close_ticket(interaction.guild, ticket, closer or interaction.user, reason)
            await self.reply(interaction, layouts.ok("Ticket fermé et archivé."))
        except TicketError as exc:
            await self.reply(interaction, layouts.error(str(exc)))
        except discord.HTTPException as exc:
            log.exception("Close failed")
            await self.reply(interaction, layouts.error(f"Erreur Discord : {exc.text}"))

    async def button_close_request(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, None)
        if loaded:
            await self.ask_close_request(interaction, *loaded)

    async def ask_close_request(self, interaction, ticket, settings, ttype, reason: str | None = None,
                                skip_modal: bool = False):
        """The STAFF proposes to close the ticket; only the member who opened it can accept or decline."""
        if not is_staff(interaction.user, settings, ttype, self.owners()):
            return await self.reply(interaction, layouts.error(self.tr(settings, ticket, "err_creq_staff_only")))
        if not settings.get("closerequest_enabled", True):
            return await self.reply(interaction, layouts.error(self.tr(settings, ticket, "err_creq_disabled")))

        async def done(inter: discord.Interaction, why: Optional[str]):
            self.close_requests[ticket["id"]] = (inter.user.id, why)
            text = self.tr(settings, ticket, "close_request", staff=inter.user.mention,
                           user=f"<@{ticket['owner_id']}>", reason=why or self.tr(settings, ticket, "none"))
            await inter.response.send_message(view=layouts.close_request_view(ticket, inter.user, text, settings),
                                              allowed_mentions=discord.AllowedMentions(users=True))
            await self.db.log(inter.guild_id, "close_request", inter.user.id, ticket["id"], why)

        if skip_modal:
            await done(interaction, reason)
        else:   # the modal is read by the staff member: it follows their own Discord language
            lang = i18n.resolve(settings, None, interaction.locale)
            await interaction.response.send_modal(ReasonModal(
                i18n.t(settings, lang, "modal_creq_title"), i18n.t(settings, lang, "modal_creq_label"), False,
                done, i18n.t(settings, lang, "modal_creq_placeholder")))

    async def _answer_close_request(self, interaction, ticket_id: int):
        """Load the ticket and check that the person answering is the member who opened it."""
        loaded = await self.load_by_id(interaction, ticket_id, None)
        if not loaded:
            return None
        ticket, settings, _ = loaded
        if interaction.user.id != ticket["owner_id"]:
            await self.reply(interaction, layouts.error(self.tr(settings, ticket, "err_creq_owner_only")))
            return None
        return ticket, settings

    async def button_close_request_accept(self, interaction, ticket_id: int, requester_id: int | None = None):
        loaded = await self._answer_close_request(interaction, ticket_id)
        if not loaded:
            return
        ticket, settings = loaded
        requester, why = self.close_requests.get(ticket_id, (requester_id, None))
        closer = interaction.guild.get_member(requester) if requester else None   # closed « by » the staff who asked
        await interaction.response.edit_message(view=layouts.ok(
            self.tr(settings, ticket, "close_validated", user=interaction.user.mention)))
        await self.run_close(interaction, ticket, why or self.tr(settings, ticket, "close_accepted_reason"), closer)

    async def button_close_request_deny(self, interaction, ticket_id: int, requester_id: int | None = None):
        loaded = await self._answer_close_request(interaction, ticket_id)
        if not loaded:
            return
        ticket, settings = loaded
        self.close_requests.pop(ticket_id, None)
        await self.db.log(interaction.guild_id, "close_request_denied", interaction.user.id, ticket_id)
        await interaction.response.edit_message(view=layouts.error(
            self.tr(settings, ticket, "close_request_denied", user=interaction.user.mention)))

    async def button_reopen(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "admin", status="closed")
        if not loaded:
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.reopen(interaction.guild, loaded[0], interaction.user)
            await self.reply(interaction, layouts.ok("Ticket réouvert."))
        except TicketError as exc:
            await self.reply(interaction, layouts.error(str(exc)))

    async def button_transcript(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "admin", status=None)
        if not loaded:
            return
        path = loaded[0].get("transcript_file")
        if not path or not os.path.exists(path):
            return await self.reply(interaction, layouts.error("Aucune transcription disponible."))
        name = f"transcript-{loaded[0]['number']:04d}.html"
        await interaction.response.send_message(
            view=layouts.card("📄 Transcription", [f"Ticket #{loaded[0]['number']:04d}"], file_name=name),
            file=discord.File(path, filename=name), ephemeral=True)

    async def button_delete(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "admin", status=None)
        if loaded:
            await interaction.response.send_message(view=layouts.delete_confirm_view(loaded[0]), ephemeral=True)

    async def button_delete_confirm(self, interaction, ticket_id: int):
        loaded = await self.load_by_id(interaction, ticket_id, "admin", status=None)
        if not loaded:
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        if loaded[0]["status"] == "deleted":
            return await self.reply(interaction, layouts.error("Déjà supprimé."))
        await self.delete(interaction.guild, loaded[0], interaction.user)
        try:
            await self.reply(interaction, layouts.ok("Ticket supprimé."))
        except discord.HTTPException:
            pass

    async def button_rate(self, interaction, ticket_id: int, rating: int):
        ticket = await self.db.get_ticket(ticket_id)
        settings = await self.db.get_settings(ticket["guild_id"]) if ticket else {}
        if not ticket or ticket["owner_id"] != interaction.user.id:
            return await self.reply(interaction, layouts.error(i18n.t(settings, None, "err_not_your_ticket")))
        if ticket["rating"]:
            return await self.reply(interaction, layouts.error(self.tr(settings, ticket, "err_already_rated")))
        rating = max(1, min(5, rating))
        await self.db.update_ticket(ticket_id, rating=rating)
        await interaction.response.edit_message(view=layouts.ok(self.tr(settings, ticket, "rating_thanks",
                                                                        rating=rating)))
        guild = self.bot.get_guild(ticket["guild_id"])
        claimer = f"<@{ticket['claimed_by']}>" if ticket["claimed_by"] else "—"
        if guild:
            await self.log_event(guild, "⭐ Nouvel avis", [
                f"**Ticket** #{ticket['number']:04d}", f"**Membre** <@{ticket['owner_id']}>",
                f"**Staff** {claimer}",
                f"**Note** {'⭐' * rating} ({rating}/5)"], layouts.COLOR_WARN)
