import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone, timedelta
from collections import defaultdict, deque
import asyncio
import logging
import json

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.antiraid")


class AntiRaid(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._join_times: dict[int, deque] = defaultdict(lambda: deque(maxlen=50))
        self._mass_mention: dict[int, list] = defaultdict(list)
        self._webhook_spam: dict[int, list] = defaultdict(list)
        self._invite_flood: dict[int, list] = defaultdict(list)
        self._nick_changes: dict[int, list] = defaultdict(list)
        self._perm_changes: dict[int, list] = defaultdict(list)

    async def _get_config(self, guild_id: int):
        cfg = await self.bot.db.get_antiraid_config(guild_id)
        if not cfg:
            await self.bot.db.ensure_antiraid_config(guild_id)
            cfg = await self.bot.db.get_antiraid_config(guild_id)
        return cfg

    async def _apply_sanction(self, guild: discord.Guild, member: discord.Member, action: str, reason: str):
        try:
            if action == "kick":
                await member.kick(reason=reason)
            elif action == "ban":
                await member.ban(reason=reason, delete_message_days=1)
            elif action == "timeout":
                await member.timeout(discord.utils.utcnow() + timedelta(hours=1), reason=reason)
            elif action == "derank":
                roles = [r for r in member.roles if r != guild.default_role and r < guild.me.top_role]
                if roles:
                    await member.remove_roles(*roles, reason=reason)
            elif action == "blacklist":
                await guild.ban(member, reason=reason, delete_message_days=1)
        except Exception as e:
            logger.error(f"AntiRaid sanction error: {e}")

    async def _raid_alert(self, guild: discord.Guild, title: str, description: str):
        cfg = await self._get_config(guild.id)
        g = await self.bot.db.get_guild(guild.id)
        ch_id = g["logs_channel"] if g else None
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                e = discord.Embed(title=f"🚨 AntiRaid — {title}", description=description, color=0xFF0000, timestamp=datetime.utcnow())
                try:
                    await ch.send(embed=e)
                except Exception:
                    pass

    # ── Mass join detection ────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        cfg = await self._get_config(guild.id)
        if not cfg or not cfg["enabled"]:
            return

        now = datetime.now(timezone.utc)

        # Account age filter
        if cfg["account_age_enabled"]:
            age_days = (now - member.created_at).days
            if age_days < cfg["min_account_age"]:
                await self._apply_sanction(guild, member, cfg["action"], f"AntiRaid: compte trop récent ({age_days}j)")
                await self._raid_alert(guild, "Compte trop récent", f"{member.mention} banni — compte créé il y a {age_days} jour(s).")
                return

        # Avatar filter
        if cfg["avatar_filter_enabled"] and not member.avatar:
            await self._apply_sanction(guild, member, cfg["action"], "AntiRaid: pas d'avatar")
            return

        # Bot detection
        if cfg["bot_detection_enabled"] and member.bot:
            await self._raid_alert(guild, "Bot rejoint", f"Bot {member.mention} (`{member.id}`) a rejoint sans autorisation.")

        # Mass join detection
        if cfg["mass_join_enabled"]:
            self._join_times[guild.id].append(now)
            window = timedelta(seconds=cfg["mass_join_window"])
            recent = [t for t in self._join_times[guild.id] if (now - t) <= window]
            if len(recent) >= cfg["mass_join_threshold"]:
                await self._raid_alert(guild, "Mass Join", f"{len(recent)} membres rejoints en {cfg['mass_join_window']}s — lockdown recommandé.")
                self._join_times[guild.id].clear()
                if cfg["lockdown_active"] == 0:
                    await self._auto_lockdown(guild, True)

    async def _auto_lockdown(self, guild: discord.Guild, enable: bool):
        try:
            await self.bot.db.update_antiraid_config(guild.id, lockdown_active=1 if enable else 0)
            for channel in guild.text_channels:
                try:
                    overwrite = channel.overwrites_for(guild.default_role)
                    if enable:
                        overwrite.send_messages = False
                    else:
                        overwrite.send_messages = None
                    await channel.set_permissions(guild.default_role, overwrite=overwrite, reason="AntiRaid: lockdown automatique")
                except Exception:
                    pass
            await self._raid_alert(guild, "Lockdown automatique", f"Lockdown {'activé' if enable else 'désactivé'} automatiquement.")
        except Exception as e:
            logger.error(f"Lockdown error: {e}")

    # ── Mass mention detection ─────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        cfg = await self._get_config(message.guild.id)
        if not cfg or not cfg["enabled"] or not cfg["mass_mention_enabled"]:
            return
        if len(message.mentions) + len(message.role_mentions) >= cfg["mass_mention_threshold"]:
            reason = f"AntiRaid: mass mentions ({len(message.mentions)} mentions)"
            try:
                await message.delete()
            except Exception:
                pass
            member = message.guild.get_member(message.author.id)
            if member:
                await self._apply_sanction(message.guild, member, cfg["action"], reason)
            await self._raid_alert(message.guild, "Mass Mention", f"{message.author.mention} — {len(message.mentions)} mentions.")

        # Webhook spam detection
        if cfg["webhook_spam_enabled"] and message.webhook_id:
            now = datetime.now(timezone.utc)
            self._webhook_spam[message.guild.id].append(now)
            recent = [t for t in self._webhook_spam[message.guild.id] if (now - t).seconds < 10]
            self._webhook_spam[message.guild.id] = recent
            if len(recent) >= 5:
                await self._raid_alert(message.guild, "Webhook Spam", f"Spam de webhooks détecté ({len(recent)} en 10s).")
                self._webhook_spam[message.guild.id].clear()

        # Token grabber pattern
        if any(p in message.content.lower() for p in ["discord.gift", "nitro free", "free nitro", ".exe", "stealer", "token logger"]):
            try:
                await message.delete()
            except Exception:
                pass
            member = message.guild.get_member(message.author.id)
            if member:
                await self._apply_sanction(message.guild, member, "ban", "AntiRaid: pattern token grabber")
            await self._raid_alert(message.guild, "Token Grabber Pattern", f"{message.author.mention} — message suspect supprimé.")

    # ── Commands ───────────────────────────────────────────────────────────
    @commands.hybrid_group(name="antiraid", description="Gérer l'anti-raid", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def antiraid(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @antiraid.command(name="enable", description="Activer l'anti-raid")
    @commands.has_permissions(manage_guild=True)
    async def antiraid_enable(self, ctx: commands.Context):
        await self.bot.db.update_antiraid_config(ctx.guild.id, enabled=1)
        await ctx.send(embed=EmbedBuilder.success(description="✅ Anti-raid activé."))

    @antiraid.command(name="disable", description="Désactiver l'anti-raid")
    @commands.has_permissions(manage_guild=True)
    async def antiraid_disable(self, ctx: commands.Context):
        await self.bot.db.update_antiraid_config(ctx.guild.id, enabled=0)
        await ctx.send(embed=EmbedBuilder.success(description="Anti-raid désactivé."))

    @antiraid.command(name="lockdown", description="Activer/désactiver le lockdown")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(state="on ou off")
    async def antiraid_lockdown(self, ctx: commands.Context, state: str):
        enable = state.lower() in ("on", "1", "true", "oui", "yes")
        await self._auto_lockdown(ctx.guild, enable)
        await ctx.send(embed=EmbedBuilder.success(description=f"🔒 Lockdown {'activé' if enable else 'désactivé'}."))

    @antiraid.command(name="config", description="Configurer l'anti-raid")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        setting="Paramètre (mass_join_threshold, min_account_age, action, ...)",
        value="Valeur"
    )
    async def antiraid_config(self, ctx: commands.Context, setting: str, value: str):
        int_settings = {"mass_join_threshold", "mass_join_window", "min_account_age", "mass_mention_threshold",
                        "mass_join_enabled", "account_age_enabled", "avatar_filter_enabled", "bot_detection_enabled",
                        "mass_mention_enabled", "webhook_spam_enabled", "invite_flood_enabled"}
        str_settings = {"action"}
        if setting in int_settings:
            try:
                await self.bot.db.update_antiraid_config(ctx.guild.id, **{setting: int(value)})
            except ValueError:
                return await ctx.send(embed=EmbedBuilder.error(description="Valeur entière requise."))
        elif setting in str_settings:
            if setting == "action" and value not in ("kick", "ban", "timeout", "derank", "blacklist"):
                return await ctx.send(embed=EmbedBuilder.error(description="Actions valides : kick, ban, timeout, derank, blacklist"))
            await self.bot.db.update_antiraid_config(ctx.guild.id, **{setting: value})
        else:
            return await ctx.send(embed=EmbedBuilder.error(description=f"Paramètre inconnu: `{setting}`"))
        await ctx.send(embed=EmbedBuilder.success(description=f"`{setting}` mis à jour → `{value}`"))

    @antiraid.command(name="status", description="Voir la configuration anti-raid")
    @commands.has_permissions(manage_guild=True)
    async def antiraid_status(self, ctx: commands.Context):
        cfg = await self._get_config(ctx.guild.id)
        e = discord.Embed(title="🛡️ Configuration Anti-Raid", color=0x3498DB)
        e.add_field(name="Activé", value="✅" if cfg["enabled"] else "❌", inline=True)
        e.add_field(name="Lockdown actif", value="🔒" if cfg["lockdown_active"] else "🔓", inline=True)
        e.add_field(name="Action", value=cfg["action"], inline=True)
        e.add_field(name="Mass Join seuil", value=f"{cfg['mass_join_threshold']}/{cfg['mass_join_window']}s", inline=True)
        e.add_field(name="Âge min compte", value=f"{cfg['min_account_age']}j", inline=True)
        e.add_field(name="Filtre avatar", value="✅" if cfg["avatar_filter_enabled"] else "❌", inline=True)
        await ctx.send(embed=e)


async def setup(bot):
    await bot.add_cog(AntiRaid(bot))
