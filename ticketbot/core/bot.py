from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from . import bio, diagnostics, emojis, oldclose, renamer, layouts, notices, presence, presets
from .config import config
from .database import Database
from .interactions import PanelSelect, TicketButton
from .roblox import RobloxClient
from .service import TicketError, TicketService
from .translation import TranslationService
from .utils import is_staff

log = logging.getLogger("tickets")

COGS = ("cogs.tickets", "cogs.blacklist", "cogs.admin", "cogs.tasks")


class TicketBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True           # dashboard permission checks + overwrites
        intents.message_content = True  # transcripts
        super().__init__(command_prefix=commands.when_mentioned, intents=intents,
                         allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True))
        self.db = Database(config.DATABASE_PATH)
        self.tickets: TicketService | None = None
        self.translations: TranslationService | None = None
        self.roblox = RobloxClient()
        self.web_runner = None
        self._preset_checked = False
        self._background: set[asyncio.Task] = set()

    async def setup_hook(self) -> None:
        await self.db.connect()
        self.tickets = TicketService(self)
        await self.tickets.load()
        self.translations = TranslationService(self)
        log.info("Traduction automatique : %s", self.translations.provider_name or "désactivée (aucun moteur)")
        self.add_dynamic_items(TicketButton, PanelSelect)
        self.tree.on_error = self.on_app_command_error
        for cog in COGS:
            await self.load_extension(cog)

        from web.server import start_web
        self.web_runner = await start_web(self)

        await self.sync_commands()

    async def sync_commands(self) -> bool:
        """Register the slash commands. A failure is logged but never stops the bot."""
        try:
            if config.DEV_GUILD_ID:
                guild = discord.Object(config.DEV_GUILD_ID)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
            else:
                await self.tree.sync()
        except discord.Forbidden:
            if config.DEV_GUILD_ID:
                log.error(
                    "Synchronisation refusée (50001 Missing Access) pour DEV_GUILD_ID=%s : ce n'est pas l'ID d'un "
                    "serveur où le bot est présent, ou le bot a été invité sans le scope « applications.commands ». "
                    "Vide DEV_GUILD_ID dans le .env, ou invite le bot avec les scopes « bot » + « applications.commands ». "
                    "Les slash commands ne sont PAS à jour.", config.DEV_GUILD_ID)
            else:
                log.error("Synchronisation globale refusée (403) : vérifie le token et le Client ID dans le .env.")
            return False
        except discord.HTTPException as exc:
            log.error("Synchronisation des slash commands impossible : %s", exc)
            return False
        log.info("Slash commands synchronisées")
        return True

    async def on_ready(self) -> None:
        log.info("Connecté en tant que %s (%s) sur %d serveur(s)", self.user, self.user.id, len(self.guilds))
        await self.apply_presence()
        await emojis.load(self)
        if not self._preset_checked:   # on_ready can fire again after a reconnect
            self._preset_checked = True
            await presets.apply_pending(self)
            await presets.run_add_panel(self)
            await diagnostics.run_pending(self)
            await bio.run_pending(self)
            await emojis.run_pending(self)
            await emojis.run_set_type_emojis(self)
            await renamer.run_pending(self)
            for job in (notices.run_pending, notices.run_pending_dm, notices.run_pending_open, notices.run_pending_old72, oldclose.run_pending):   # slow (one message per second or less): in the background
                task = asyncio.create_task(job(self))
                self._background.add(task)
                task.add_done_callback(self._background.discard)

    async def apply_presence(self) -> None:
        """Set the bot's status / activity from the dashboard settings (« Statut du bot »)."""
        activity, status = presence.build(await self.db.get_bot_config("presence"))
        await self.change_presence(activity=activity, status=status)

    async def close(self) -> None:
        if self.web_runner:
            await self.web_runner.cleanup()
        for task in list(self._background):
            task.cancel()
        if self.translations:
            await self.translations.close()
        await self.roblox.close()
        await self.db.close()
        await super().close()

    # ---------------------------------------------------------- activity tracking
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
            return
        ticket_id = self.tickets.open_channels.get(message.channel.id)
        if ticket_id is None:
            return
        ticket = await self.db.get_ticket(ticket_id)
        if not ticket:
            return
        settings = await self.db.get_settings(message.guild.id)
        ttype = await self.db.get_type(ticket["type_id"]) if ticket["type_id"] else None
        by_staff = message.author.id != ticket["owner_id"] and isinstance(message.author, discord.Member) \
            and is_staff(message.author, settings, ttype, config.OWNER_IDS)
        await self.db.touch_ticket(message.channel.id, by_staff)
        if await self._translation_command(message, ticket, settings, by_staff):
            return
        self.translations.schedule(message, ticket, ttype, settings)

    async def _translation_command(self, message: discord.Message, ticket: dict, settings: dict, by_staff: bool) -> bool:
        """`!tradoff` / `!tradon` typed by the staff in a ticket: turns the automatic translation off / on for THIS
        ticket (same switch as /ticket translate). Returns True when the message was such a command."""
        command = message.content.strip().lower()
        if command not in ("!tradoff", "!tradon"):
            return False
        if not by_staff:
            return True   # not for members: ignored, and never translated
        enable = command == "!tradon"
        if enable and not (self.translations.available and settings.get("translation_enabled")):
            text = "La traduction automatique n'est pas activée sur ce serveur (dashboard › Paramètres › Traduction)."
        else:
            await self.db.update_ticket(ticket["id"], translate=int(enable))
            await self.db.log(message.guild.id, "translate_on" if enable else "translate_off", message.author.id, ticket["id"])
            text = ("🌐 Traduction automatique **réactivée** pour ce ticket." if enable
                    else "🌐 Traduction automatique **désactivée** pour ce ticket. (`!tradon` pour la réactiver)")
        try:
            await message.channel.send(view=layouts.notice(text), allowed_mentions=discord.AllowedMentions.none())
            await message.delete()
        except discord.HTTPException:
            pass
        return True

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or not after.guild or before.content == after.content:
            return
        ticket_id = self.tickets.open_channels.get(after.channel.id)
        ticket = ticket_id and await self.db.get_ticket(ticket_id)
        if ticket:
            settings = await self.db.get_settings(after.guild.id)
            ttype = await self.db.get_type(ticket["type_id"]) if ticket["type_id"] else None
            await self.translations.on_edit(after, ticket, ttype, settings)

    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if before.roles != after.roles:
            try:
                await notices.on_role_gained(self, before, after)
            except Exception:  # noqa: BLE001 - never break the event loop
                log.exception("Message privé automatique impossible")

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        ticket = await self.db.get_ticket_by_channel(channel.id)
        if ticket and ticket["status"] != "deleted":
            await self.db.update_ticket(ticket["id"], status="deleted")
            self.tickets.open_channels.pop(channel.id, None)
            await self.db.log(channel.guild.id, "channel_deleted", None, ticket["id"])

    # ---------------------------------------------------------- errors
    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, TicketError):
            text = str(original)
        elif isinstance(error, app_commands.CheckFailure):
            text = str(error) or "Tu n'as pas la permission d'utiliser cette commande."
        elif isinstance(error, app_commands.CommandOnCooldown):
            text = f"Doucement ! Réessaie dans {error.retry_after:.0f}s."
        else:
            log.exception("Erreur de commande", exc_info=original)
            text = "Une erreur inattendue est survenue."
        try:
            await TicketService.reply(interaction, layouts.error(text))
        except discord.HTTPException:
            pass
