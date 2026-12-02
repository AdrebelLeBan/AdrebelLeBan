from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands, tasks

from core import i18n, layouts, notices, voice
from core.bot import TicketBot
from core.database import now
from core.utils import ts

log = logging.getLogger("tickets.tasks")


class Tasks(commands.Cog):
    def __init__(self, bot: TicketBot):
        self.bot = bot
        self.blacklist_expiry.start()
        self.inactivity.start()
        self.archive_cleanup.start()
        self.old_tickets_closing.start()
        self.voice_presence.start()

    async def cog_unload(self):
        self.blacklist_expiry.cancel()
        self.inactivity.cancel()
        self.archive_cleanup.cancel()
        self.old_tickets_closing.cancel()
        self.voice_presence.cancel()

    @tasks.loop(minutes=1)
    async def blacklist_expiry(self):
        for entry in await self.bot.db.expired_blacklists():
            guild = self.bot.get_guild(entry["guild_id"])
            if guild is None:
                await self.bot.db.execute("UPDATE blacklist SET active = 0 WHERE id = ?", entry["id"])
                continue
            try:
                await self.bot.tickets.unblacklist(guild, entry["user_id"], None, "Expiration de la sanction")
            except Exception:  # noqa: BLE001 - never kill the loop
                log.exception("Blacklist expiry failed for %s", entry["id"])

    @tasks.loop(minutes=1)
    async def voice_presence(self):
        """Keeps the bot in its voice channel (reconnects after a disconnection, follows a changed setting)."""
        for guild in self.bot.guilds:
            try:
                await voice.ensure_connected(self.bot, guild)
            except Exception:  # noqa: BLE001
                log.exception("Présence vocale impossible")

    @voice_presence.before_loop
    async def _before_voice(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before, after):
        """The bot was disconnected / moved by someone: come back quickly (the loop would take up to a minute)."""
        if member.id == self.bot.user.id and before.channel and (after.channel is None or after.channel != before.channel):
            await asyncio.sleep(5)
            try:
                await voice.ensure_connected(self.bot, member.guild)
            except Exception:  # noqa: BLE001
                log.exception("Reconnexion vocale impossible")

    @tasks.loop(minutes=30)
    async def old_tickets_closing(self):
        """Old-system channels warned 72 h ago: archived (admin-only), never deleted."""
        try:
            for name in await notices.archive_due(self.bot):
                log.info("Ancien ticket archivé : #%s", name)
        except Exception:  # noqa: BLE001
            log.exception("Fermeture des anciens tickets impossible")

    @old_tickets_closing.before_loop
    async def _before_old_closing(self):
        await self.bot.wait_until_ready()

    @tasks.loop(minutes=5)
    async def inactivity(self):
        rows = await self.bot.db.fetchall("SELECT * FROM tickets WHERE status = 'open'")
        for ticket in rows:
            guild = self.bot.get_guild(ticket["guild_id"])
            if not guild:
                continue
            settings = await self.bot.db.get_settings(guild.id)
            hours = float(settings.get("inactivity_hours") or 0)
            if hours <= 0:
                continue
            idle = now() - ticket["last_activity"]
            grace = float(settings.get("inactivity_grace_hours") or 0) * 3600
            channel = guild.get_channel(ticket["channel_id"] or 0)
            if not channel:
                continue
            try:
                if not ticket["inactivity_warned"] and idle >= hours * 3600:
                    when = ts(now() + int(grace), "R")
                    await channel.send(view=layouts.notice(i18n.t(settings, ticket.get("language"), "inactivity_warning",
                                                                  user=f"<@{ticket['owner_id']}>", when=when),
                                                           layouts.COLOR_WARN),
                                       allowed_mentions=discord.AllowedMentions(users=True))
                    await self.bot.db.update_ticket(ticket["id"], inactivity_warned=1)
                elif ticket["inactivity_warned"] and idle >= hours * 3600 + grace:
                    await self.bot.tickets.close_ticket(guild, ticket, None, i18n.t(settings, ticket.get("language"),
                                                                                   "auto_close_reason"))
            except Exception:  # noqa: BLE001
                log.exception("Inactivity check failed for ticket %s", ticket["id"])

    @tasks.loop(hours=1)
    async def archive_cleanup(self):
        rows = await self.bot.db.fetchall("SELECT * FROM tickets WHERE status = 'closed'")
        for ticket in rows:
            guild = self.bot.get_guild(ticket["guild_id"])
            if not guild:
                continue
            days = float((await self.bot.db.get_settings(guild.id)).get("delete_archived_after_days") or 0)
            if days > 0 and ticket["closed_at"] and now() - ticket["closed_at"] > days * 86400:
                try:
                    await self.bot.tickets.delete(guild, ticket, None)
                except Exception:  # noqa: BLE001
                    log.exception("Archive cleanup failed for ticket %s", ticket["id"])

    @blacklist_expiry.before_loop
    @inactivity.before_loop
    @archive_cleanup.before_loop
    async def before(self):
        await self.bot.wait_until_ready()


async def setup(bot: TicketBot):
    await bot.add_cog(Tasks(bot))
