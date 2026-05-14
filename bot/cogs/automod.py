import discord
from discord.ext import commands
from discord import app_commands
import logging

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.automod")


class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="automod", description="Gérer l'AutoMod Discord", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def automod(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @automod.command(name="status", description="Voir les règles AutoMod actives")
    @commands.has_permissions(manage_guild=True)
    async def automod_status(self, ctx: commands.Context):
        try:
            rules = await ctx.guild.fetch_automod_rules()
        except discord.Forbidden:
            return await ctx.send(embed=EmbedBuilder.error(description="Je n'ai pas les permissions pour lire l'AutoMod."))
        if not rules:
            return await ctx.send(embed=EmbedBuilder.info(description="Aucune règle AutoMod configurée."))
        e = discord.Embed(title="🤖 Règles AutoMod", color=0x5865F2)
        for rule in rules[:10]:
            actions_str = ", ".join(a.type.name for a in rule.actions)
            e.add_field(
                name=f"{'✅' if rule.enabled else '❌'} {rule.name}",
                value=f"Type: `{rule.trigger.type.name}` | Actions: `{actions_str}`",
                inline=False,
            )
        await ctx.send(embed=e)

    @automod.command(name="enable", description="Activer une règle AutoMod")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(rule_id="ID de la règle")
    async def automod_enable(self, ctx: commands.Context, rule_id: str):
        try:
            rules = await ctx.guild.fetch_automod_rules()
            rule = next((r for r in rules if str(r.id) == rule_id), None)
            if not rule:
                return await ctx.send(embed=EmbedBuilder.error(description="Règle introuvable."))
            await rule.edit(enabled=True)
            await ctx.send(embed=EmbedBuilder.success(description=f"Règle `{rule.name}` activée."))
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error(description="Permissions insuffisantes."))

    @automod.command(name="disable", description="Désactiver une règle AutoMod")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(rule_id="ID de la règle")
    async def automod_disable(self, ctx: commands.Context, rule_id: str):
        try:
            rules = await ctx.guild.fetch_automod_rules()
            rule = next((r for r in rules if str(r.id) == rule_id), None)
            if not rule:
                return await ctx.send(embed=EmbedBuilder.error(description="Règle introuvable."))
            await rule.edit(enabled=False)
            await ctx.send(embed=EmbedBuilder.success(description=f"Règle `{rule.name}` désactivée."))
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error(description="Permissions insuffisantes."))

    @automod.command(name="create-keyword", description="Créer une règle de mots-clés")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(name="Nom de la règle", keywords="Mots-clés séparés par des virgules")
    async def automod_create_keyword(self, ctx: commands.Context, name: str, *, keywords: str):
        kw_list = [k.strip() for k in keywords.split(",") if k.strip()]
        try:
            rule = await ctx.guild.create_automod_rule(
                name=name,
                event_type=discord.AutoModRuleEventType.message_send,
                trigger=discord.AutoModTrigger(
                    type=discord.AutoModRuleTriggerType.keyword,
                    keyword_filter=kw_list,
                ),
                actions=[discord.AutoModRuleAction(type=discord.AutoModRuleActionType.block_message)],
                enabled=True,
            )
            await ctx.send(embed=EmbedBuilder.success(description=f"Règle `{rule.name}` créée (ID: `{rule.id}`)."))
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error(description="Permissions insuffisantes."))
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error(description=f"Erreur : {e}"))


async def setup(bot):
    await bot.add_cog(AutoMod(bot))
