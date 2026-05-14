import discord
from discord.ext import commands
from discord import app_commands
import logging
import re

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.support_clans")


class SupportClans(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _check_triggers(self, member: discord.Member):
        triggers = await self.bot.db.get_support_triggers(member.guild.id)
        if not triggers:
            return
        for t in triggers:
            role = member.guild.get_role(t["role_id"])
            if not role:
                continue
            matched = False
            if t["trigger_type"] == "status":
                activities = member.activities or []
                for activity in activities:
                    if hasattr(activity, "name") and activity.name and t["value"].lower() in activity.name.lower():
                        matched = True
                    if hasattr(activity, "state") and activity.state and t["value"].lower() in activity.state.lower():
                        matched = True
                    if hasattr(activity, "details") and activity.details and t["value"].lower() in activity.details.lower():
                        matched = True
            elif t["trigger_type"] == "clan":
                if hasattr(member, "clan") and member.clan:
                    clan_name = getattr(member.clan, "name", "") or ""
                    clan_tag = getattr(member.clan, "tag", "") or ""
                    matched = t["value"].lower() in clan_name.lower() or t["value"].lower() in clan_tag.lower()

            if matched and role not in member.roles:
                try:
                    await member.add_roles(role, reason=f"SupportClans: {t['trigger_type']} trigger")
                except Exception as e:
                    logger.error(f"Failed to add role: {e}")
            elif not matched and role in member.roles:
                try:
                    await member.remove_roles(role, reason=f"SupportClans: {t['trigger_type']} trigger removed")
                except Exception as e:
                    logger.error(f"Failed to remove role: {e}")

    @commands.Cog.listener()
    async def on_presence_update(self, before: discord.Member, after: discord.Member):
        await self._check_triggers(after)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        await self._check_triggers(after)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        await self._check_triggers(member)

    @commands.hybrid_group(name="support", description="Système de rôles automatiques", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def support(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @support.command(name="add", description="Ajouter un déclencheur")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(trigger_type="Type (status/clan/invite)", value="Valeur", role="Rôle à attribuer")
    async def support_add(self, ctx: commands.Context, trigger_type: str, value: str, role: discord.Role):
        valid = {"status", "clan", "invite"}
        if trigger_type not in valid:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid type. Use: {', '.join(valid)}"), ephemeral=True)
        tid = await self.bot.db.add_support_trigger(ctx.guild.id, trigger_type, value, role.id)
        await ctx.send(embed=EmbedBuilder.success(f"Trigger added (ID: {tid}): `{trigger_type}` = `{value}` → {role.mention}"))

    @support.command(name="remove", description="Supprimer un déclencheur")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(trigger_id="ID du déclencheur")
    async def support_remove(self, ctx: commands.Context, trigger_id: int):
        await self.bot.db.remove_support_trigger(trigger_id)
        await ctx.send(embed=EmbedBuilder.success(f"Trigger `{trigger_id}` removed."))

    @support.command(name="list", description="Liste des déclencheurs")
    @commands.has_permissions(manage_guild=True)
    async def support_list(self, ctx: commands.Context):
        triggers = await self.bot.db.get_support_triggers(ctx.guild.id)
        if not triggers:
            return await ctx.send(embed=EmbedBuilder.info("No triggers configured."))
        lines = [f"`{t['id']}` — `{t['trigger_type']}` = `{t['value']}` → <@&{t['role_id']}>" for t in triggers]
        await ctx.send(embed=EmbedBuilder.info(f"Support Triggers ({len(triggers)})", "\n".join(lines)))


async def setup(bot):
    await bot.add_cog(SupportClans(bot))
