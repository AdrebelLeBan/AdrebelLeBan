import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional


def is_mod():
    """Check if user has moderation permissions."""
    async def predicate(ctx: commands.Context) -> bool:
        if not ctx.guild:
            return False
        member = ctx.author
        if member.guild_permissions.manage_guild or member.guild_permissions.administrator:
            return True
        if ctx.bot.permissions:
            role_ids = [r.id for r in member.roles]
            return await ctx.bot.permissions.has_permission(
                ctx.guild.id, member.id, "moderation", role_ids
            )
        return False
    return commands.check(predicate)


def is_admin():
    """Check if user has admin permissions."""
    async def predicate(ctx: commands.Context) -> bool:
        if not ctx.guild:
            return False
        member = ctx.author
        return member.guild_permissions.administrator
    return commands.check(predicate)


def app_is_mod():
    """App command check for moderation."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.user
        if member.guild_permissions.manage_guild or member.guild_permissions.administrator:
            return True
        if interaction.client.permissions:
            role_ids = [r.id for r in member.roles]
            return await interaction.client.permissions.has_permission(
                interaction.guild.id, member.id, "moderation", role_ids
            )
        return False
    return app_commands.check(predicate)


def app_is_admin():
    """App command check for admin."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        return interaction.user.guild_permissions.administrator
    return app_commands.check(predicate)
