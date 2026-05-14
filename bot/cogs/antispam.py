import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timedelta
from collections import defaultdict, deque
import re
import logging
import json

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.antispam")

INVITE_RE = re.compile(r"discord(?:\.gg|\.com/invite)/[a-zA-Z0-9-]+")
LINK_RE = re.compile(r"https?://\S+")


class AntiSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._message_cache: dict[int, dict[int, deque]] = defaultdict(lambda: defaultdict(lambda: deque(maxlen=20)))
        self._warned: dict[tuple, int] = {}

    async def _get_config(self, guild_id: int):
        cfg = await self.bot.db.get_antispam_config(guild_id)
        if not cfg:
            await self.bot.db.ensure_antispam_config(guild_id)
            cfg = await self.bot.db.get_antispam_config(guild_id)
        return cfg

    async def _apply_action(self, message: discord.Message, action: str, reason: str):
        member = message.author
        guild = message.guild
        try:
            await message.delete()
        except Exception:
            pass
        key = (guild.id, member.id)
        self._warned[key] = self._warned.get(key, 0) + 1
        count = self._warned[key]
        try:
            if action == "warn" or count <= 2:
                await self.bot.db.add_warning(guild.id, member.id, self.bot.user.id, reason)
                await self.bot.db.add_sanction(guild.id, member.id, self.bot.user.id, "warn", reason)
                try:
                    await message.channel.send(f"⚠️ {member.mention} : {reason}", delete_after=5)
                except Exception:
                    pass
            elif action == "mute" or count <= 4:
                await member.timeout(discord.utils.utcnow() + timedelta(minutes=10), reason=reason)
            elif action == "kick":
                await member.kick(reason=reason)
            elif action == "ban":
                await member.ban(reason=reason, delete_message_days=1)
        except Exception as e:
            logger.error(f"AntiSpam action error: {e}")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or not isinstance(message.author, discord.Member):
            return
        cfg = await self._get_config(message.guild.id)
        if not cfg or not cfg["enabled"]:
            return

        ignored_channels = json.loads(cfg["ignored_channels"] or "[]")
        ignored_roles = json.loads(cfg["ignored_roles"] or "[]")

        if message.channel.id in ignored_channels:
            return
        member_role_ids = [r.id for r in message.author.roles]
        if any(r in ignored_roles for r in member_role_ids):
            return
        if message.author.guild_permissions.manage_messages:
            return

        now = datetime.utcnow()
        cache = self._message_cache[message.guild.id][message.author.id]
        cache.append({"content": message.content, "time": now, "attachments": len(message.attachments)})

        # Fast message spam
        if cfg["fast_enabled"]:
            window = timedelta(seconds=cfg["fast_window"])
            recent = [m for m in cache if (now - m["time"]) <= window]
            if len(recent) >= cfg["fast_threshold"]:
                await self._apply_action(message, cfg["action"], f"Antispam: messages trop rapides ({len(recent)}/{cfg['fast_window']}s)")
                self._message_cache[message.guild.id][message.author.id].clear()
                return

        # Duplicate message
        if cfg["duplicate_enabled"]:
            content_list = [m["content"] for m in list(cache)[-cfg["duplicate_threshold"]:] if m["content"]]
            if len(content_list) >= cfg["duplicate_threshold"] and len(set(content_list)) == 1:
                await self._apply_action(message, cfg["action"], "Antispam: message dupliqué")
                return

        # Mention spam
        if cfg["mention_enabled"]:
            total_mentions = len(message.mentions) + len(message.role_mentions)
            if total_mentions >= cfg["mention_threshold"]:
                await self._apply_action(message, cfg["action"], f"Antispam: trop de mentions ({total_mentions})")
                return

        # Emoji spam
        if cfg["emoji_enabled"]:
            emoji_count = len(re.findall(r"<a?:[a-zA-Z0-9_]+:\d+>|[\U00010000-\U0010FFFF]", message.content))
            if emoji_count >= cfg["emoji_threshold"]:
                await self._apply_action(message, cfg["action"], f"Antispam: trop d'emojis ({emoji_count})")
                return

        # Caps spam
        if cfg["caps_enabled"] and len(message.content) > 10:
            caps = sum(1 for c in message.content if c.isupper())
            pct = (caps / len(message.content)) * 100
            if pct >= cfg["caps_percentage"]:
                await self._apply_action(message, cfg["action"], f"Antispam: trop de majuscules ({pct:.0f}%)")
                return

        # Link spam
        if cfg["link_enabled"]:
            links = LINK_RE.findall(message.content)
            recent_links = sum(1 for m in cache if LINK_RE.search(m["content"] or ""))
            if recent_links >= cfg["link_threshold"]:
                await self._apply_action(message, cfg["action"], f"Antispam: trop de liens")
                return

        # Attachment spam
        if cfg["attachment_enabled"] and len(message.attachments) > 0:
            recent_attach = sum(m["attachments"] for m in cache)
            if recent_attach >= cfg["attachment_threshold"]:
                await self._apply_action(message, cfg["action"], "Antispam: trop de pièces jointes")
                return

        # Line spam
        if cfg["line_enabled"]:
            lines = message.content.count("\n")
            if lines >= cfg["line_threshold"]:
                await self._apply_action(message, cfg["action"], f"Antispam: trop de lignes ({lines})")
                return

        # Invite link
        if cfg["invite_enabled"] and INVITE_RE.search(message.content):
            await self._apply_action(message, cfg["action"], "Antispam: invitation Discord détectée")
            return

    # ── Commands ───────────────────────────────────────────────────────────
    @commands.hybrid_group(name="antispam", description="Configurer l'antispam", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def antispam(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @antispam.command(name="enable", description="Activer l'antispam")
    @commands.has_permissions(manage_guild=True)
    async def antispam_enable(self, ctx: commands.Context):
        await self.bot.db.update_antispam_config(ctx.guild.id, enabled=1)
        await ctx.send(embed=EmbedBuilder.success(description="Antispam activé."))

    @antispam.command(name="disable", description="Désactiver l'antispam")
    @commands.has_permissions(manage_guild=True)
    async def antispam_disable(self, ctx: commands.Context):
        await self.bot.db.update_antispam_config(ctx.guild.id, enabled=0)
        await ctx.send(embed=EmbedBuilder.success(description="Antispam désactivé."))

    @antispam.command(name="config", description="Modifier un paramètre antispam")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(setting="Paramètre", value="Valeur")
    async def antispam_config(self, ctx: commands.Context, setting: str, value: str):
        int_settings = {"duplicate_threshold", "fast_threshold", "fast_window", "mention_threshold",
                        "emoji_threshold", "caps_percentage", "link_threshold", "attachment_threshold",
                        "line_threshold", "duplicate_enabled", "fast_enabled", "mention_enabled",
                        "emoji_enabled", "caps_enabled", "link_enabled", "attachment_enabled",
                        "line_enabled", "invite_enabled"}
        str_settings = {"action"}
        if setting in int_settings:
            try:
                await self.bot.db.update_antispam_config(ctx.guild.id, **{setting: int(value)})
            except ValueError:
                return await ctx.send(embed=EmbedBuilder.error(description="Valeur entière requise."))
        elif setting in str_settings:
            if setting == "action" and value not in ("warn", "mute", "kick", "ban"):
                return await ctx.send(embed=EmbedBuilder.error(description="Actions valides : warn, mute, kick, ban"))
            await self.bot.db.update_antispam_config(ctx.guild.id, **{setting: value})
        else:
            return await ctx.send(embed=EmbedBuilder.error(description=f"Paramètre inconnu: `{setting}`"))
        await ctx.send(embed=EmbedBuilder.success(description=f"`{setting}` → `{value}`"))

    @antispam.command(name="ignore-channel", description="Ignorer un salon pour l'antispam")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon à ignorer")
    async def antispam_ignore_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        cfg = await self._get_config(ctx.guild.id)
        lst = json.loads(cfg["ignored_channels"] or "[]")
        if channel.id not in lst:
            lst.append(channel.id)
            await self.bot.db.update_antispam_config(ctx.guild.id, ignored_channels=json.dumps(lst))
            await ctx.send(embed=EmbedBuilder.success(description=f"{channel.mention} ignoré par l'antispam."))
        else:
            await ctx.send(embed=EmbedBuilder.info(description="Déjà ignoré."))

    @antispam.command(name="ignore-role", description="Ignorer un rôle pour l'antispam")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(role="Rôle à ignorer")
    async def antispam_ignore_role(self, ctx: commands.Context, role: discord.Role):
        cfg = await self._get_config(ctx.guild.id)
        lst = json.loads(cfg["ignored_roles"] or "[]")
        if role.id not in lst:
            lst.append(role.id)
            await self.bot.db.update_antispam_config(ctx.guild.id, ignored_roles=json.dumps(lst))
            await ctx.send(embed=EmbedBuilder.success(description=f"{role.mention} ignoré par l'antispam."))
        else:
            await ctx.send(embed=EmbedBuilder.info(description="Déjà ignoré."))

    @antispam.command(name="status", description="Voir la configuration antispam")
    @commands.has_permissions(manage_guild=True)
    async def antispam_status(self, ctx: commands.Context):
        cfg = await self._get_config(ctx.guild.id)
        e = discord.Embed(title="🛡️ Configuration Antispam", color=0x3498DB)
        e.add_field(name="Activé", value="✅" if cfg["enabled"] else "❌", inline=True)
        e.add_field(name="Action", value=cfg["action"], inline=True)
        e.add_field(name="Fast msg", value=f"{cfg['fast_threshold']}/{cfg['fast_window']}s" if cfg["fast_enabled"] else "❌", inline=True)
        e.add_field(name="Duplicats", value=str(cfg["duplicate_threshold"]) if cfg["duplicate_enabled"] else "❌", inline=True)
        e.add_field(name="Mentions", value=str(cfg["mention_threshold"]) if cfg["mention_enabled"] else "❌", inline=True)
        e.add_field(name="Majuscules", value=f"{cfg['caps_percentage']}%" if cfg["caps_enabled"] else "❌", inline=True)
        e.add_field(name="Liens", value=str(cfg["link_threshold"]) if cfg["link_enabled"] else "❌", inline=True)
        e.add_field(name="Invitations", value="✅" if cfg["invite_enabled"] else "❌", inline=True)
        await ctx.send(embed=e)


async def setup(bot):
    await bot.add_cog(AntiSpam(bot))
