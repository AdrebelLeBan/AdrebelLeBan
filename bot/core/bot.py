import discord
from discord.ext import commands
from discord import app_commands
import logging
import os
from typing import Optional
from config import config
from bot.core.database import AsyncDatabase
from bot.core.emojis import EmojiManager
from bot.core.i18n import I18n
from bot.core.permissions import PermissionSystem

logger = logging.getLogger("akabot.bot")

COGS = [
    "bot.cogs.moderation",
    "bot.cogs.antiraid",
    "bot.cogs.antispam",
    "bot.cogs.automod",
    "bot.cogs.logs",
    "bot.cogs.tickets",
    "bot.cogs.custom_commands",
    "bot.cogs.invite_filter",
    "bot.cogs.tempvoc",
    "bot.cogs.support_clans",
    "bot.cogs.counters",
    "bot.cogs.giveaways",
    "bot.cogs.invites",
    "bot.cogs.levels",
    "bot.cogs.modmail",
    "bot.cogs.rolemenu",
    "bot.cogs.games",
    "bot.cogs.embed_editor",
    "bot.cogs.help",
]


class AkaBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(
            command_prefix=self._get_prefix,
            intents=intents,
            help_command=None,
            max_messages=10000,  # cache plus large : logs de suppression/édition
        )
        self.db: AsyncDatabase = AsyncDatabase()
        self.i18n: I18n = I18n()
        self.fev: EmojiManager = EmojiManager()
        self.permissions: PermissionSystem = None  # Initialized after db connect

    async def _get_prefix(self, bot, message: discord.Message):
        if message.guild:
            guild = await self.db.get_guild(message.guild.id)
            if guild and guild["prefix"]:
                return commands.when_mentioned_or(guild["prefix"])(bot, message)
        return commands.when_mentioned_or(config.PREFIX)(bot, message)

    async def setup_hook(self):
        await self.db.connect()
        self.permissions = PermissionSystem(self.db)
        await self.fev.sync(self)
        os.makedirs("data", exist_ok=True)
        for cog in COGS:
            try:
                await self.load_extension(cog)
                logger.info(f"Loaded cog: {cog}")
            except Exception as e:
                logger.error(f"Failed to load cog {cog}: {e}", exc_info=True)
        await self.tree.sync()
        logger.info("Command tree synced")

    async def on_ready(self):
        logger.info(f"AkaBot ready! Logged in as {self.user} (ID: {self.user.id})")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching, name=f"{len(self.guilds)} servers | /help"
            )
        )
        for guild in self.guilds:
            await self.db.ensure_guild(guild.id)
            self.tree.copy_global_to(guild=guild)
            try:
                await self.tree.sync(guild=guild)
                logger.info(f"Slash commands synced to guild: {guild.name}")
            except Exception as e:
                logger.warning(f"Could not sync to guild {guild.name}: {e}")

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        await self.process_commands(message)

    async def on_guild_join(self, guild: discord.Guild):
        await self.db.ensure_guild(guild.id)
        logger.info(f"Joined guild: {guild.name} ({guild.id})")
        # Try to send welcome message
        channel = guild.system_channel or next(
            (c for c in guild.text_channels if c.permissions_for(guild.me).send_messages), None
        )
        if channel:
            embed = discord.Embed(
                title="Thanks for adding AkaBot!",
                description=(
                    "Hello! I'm AkaBot, a comprehensive Discord bot.\n\n"
                    "Use `/help` to see all commands.\n"
                    "Use `/logs set` to configure logging.\n"
                    "Use `/antispam config` to configure antispam.\n\n"
                    "Thank you for choosing AkaBot!"
                ),
                color=discord.Color.blue(),
            )
            embed.set_thumbnail(url=self.user.display_avatar.url)
            try:
                await channel.send(embed=embed)
            except discord.Forbidden:
                pass

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.MissingPermissions):
            await ctx.send(embed=discord.Embed(
                description=f"You don't have permission to use this command.",
                color=discord.Color.red()
            ), delete_after=10)
        elif isinstance(error, commands.BotMissingPermissions):
            await ctx.send(embed=discord.Embed(
                description=f"I don't have the required permissions: {', '.join(error.missing_permissions)}",
                color=discord.Color.red()
            ), delete_after=10)
        elif isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(embed=discord.Embed(
                description=f"Missing required argument: `{error.param.name}`",
                color=discord.Color.red()
            ), delete_after=10)
        elif isinstance(error, commands.BadArgument):
            await ctx.send(embed=discord.Embed(
                description=f"Invalid argument: {error}",
                color=discord.Color.red()
            ), delete_after=10)
        elif isinstance(error, commands.CommandOnCooldown):
            await ctx.send(embed=discord.Embed(
                description=f"Command on cooldown. Try again in {error.retry_after:.1f}s",
                color=discord.Color.orange()
            ), delete_after=5)
        else:
            logger.error(f"Unhandled command error: {error}", exc_info=error)

    async def close(self):
        await self.db.close()
        await super().close()
