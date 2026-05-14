import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timedelta
import logging
import re

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.invite_filter")


class InviteFilter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _check_member(self, member: discord.Member):
        filters = await self.bot.db.get_invite_filters(member.guild.id)
        if not filters:
            return
        for f in filters:
            matched = False
            pattern = f["pattern"].lower()
            ft = f["filter_type"]
            if ft == "nickname":
                val = (member.nick or "").lower()
                matched = pattern in val or re.search(pattern, val) is not None
            elif ft == "global_name":
                val = (member.global_name or member.name or "").lower()
                matched = pattern in val
            elif ft == "clan":
                # clan support limited via member data
                matched = False
            if matched:
                await self._apply_action(member, f["action"], f"InviteFilter: {ft} matched `{pattern}`")

    async def _apply_action(self, member: discord.Member, action: str, reason: str):
        guild = member.guild
        try:
            if action == "warn":
                await self.bot.db.add_warning(guild.id, member.id, self.bot.user.id, reason)
                try:
                    dm = discord.Embed(title="⚠️ Warning", description=reason, color=discord.Color.orange())
                    await member.send(embed=dm)
                except Exception:
                    pass
            elif action == "mute":
                until = datetime.utcnow() + timedelta(hours=1)
                await member.timeout(until, reason=reason)
            elif action == "kick":
                await member.kick(reason=reason)
            elif action == "ban":
                await member.ban(reason=reason)
        except Exception as e:
            logger.error(f"InviteFilter action error: {e}")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        await self._check_member(member)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.nick != after.nick or before.global_name != after.global_name:
            await self._check_member(after)

    @commands.hybrid_group(name="invitefilter", description="Filtres de profil/invitation", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def invitefilter(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @invitefilter.command(name="add", description="Ajouter un filtre")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(filter_type="Type (nickname/global_name/status/clan/server_invite)", pattern="Motif", action="Action (warn/mute/kick/ban)")
    async def invitefilter_add(self, ctx: commands.Context, filter_type: str, pattern: str, action: str = "warn"):
        valid_types = {"nickname", "global_name", "status", "clan", "server_invite"}
        valid_actions = {"warn", "mute", "kick", "ban"}
        if filter_type not in valid_types:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid type. Use: {', '.join(valid_types)}"), ephemeral=True)
        if action not in valid_actions:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid action. Use: {', '.join(valid_actions)}"), ephemeral=True)
        fid = await self.bot.db.add_invite_filter(ctx.guild.id, filter_type, pattern, action)
        await ctx.send(embed=EmbedBuilder.success(f"Filter added (ID: {fid}): `{filter_type}` contains `{pattern}` → `{action}`"))

    @invitefilter.command(name="remove", description="Supprimer un filtre")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(filter_id="ID du filtre")
    async def invitefilter_remove(self, ctx: commands.Context, filter_id: int):
        await self.bot.db.remove_invite_filter(filter_id)
        await ctx.send(embed=EmbedBuilder.success(f"Filter `{filter_id}` removed."))

    @invitefilter.command(name="list", description="Liste des filtres")
    @commands.has_permissions(manage_guild=True)
    async def invitefilter_list(self, ctx: commands.Context):
        filters = await self.bot.db.get_invite_filters(ctx.guild.id)
        if not filters:
            return await ctx.send(embed=EmbedBuilder.info("No filters configured."))
        lines = [f"`{f['id']}` — `{f['filter_type']}` contains `{f['pattern']}` → `{f['action']}`" for f in filters]
        await ctx.send(embed=EmbedBuilder.info(f"Invite Filters ({len(filters)})", "\n".join(lines)))


async def setup(bot):
    await bot.add_cog(InviteFilter(bot))
