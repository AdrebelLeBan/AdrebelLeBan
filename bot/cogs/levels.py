import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone, timedelta
import logging
import json
import random

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.levels")


def xp_for_level(level: int) -> int:
    return 5 * (level ** 2) + 50 * level + 100


def level_from_xp(total_xp: int) -> tuple[int, int]:
    """Returns (level, xp_in_current_level)."""
    level = 0
    xp = total_xp
    while xp >= xp_for_level(level + 1):
        xp -= xp_for_level(level + 1)
        level += 1
    return level, xp


class Levels(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._xp_cooldowns: dict[tuple, datetime] = {}

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or not isinstance(message.author, discord.Member):
            return
        config = await self.bot.db.get_level_config(message.guild.id)
        xp_min = config["xp_min"] if config else 10
        xp_max = config["xp_max"] if config else 25
        cooldown_secs = config["cooldown"] if config else 60
        ignored_channels = json.loads(config["ignored_channels"]) if config and config["ignored_channels"] else []
        if message.channel.id in ignored_channels:
            return
        key = (message.guild.id, message.author.id)
        now = datetime.now(timezone.utc)
        last = self._xp_cooldowns.get(key)
        if last and (now - last).total_seconds() < cooldown_secs:
            return
        self._xp_cooldowns[key] = now
        old_data = await self.bot.db.get_level(message.guild.id, message.author.id)
        old_xp = old_data["xp"] if old_data else 0
        old_level = level_from_xp(old_xp)[0]
        xp_gain = random.randint(xp_min, xp_max)
        await self.bot.db.add_xp(message.guild.id, message.author.id, xp_gain)
        new_data = await self.bot.db.get_level(message.guild.id, message.author.id)
        new_xp = new_data["xp"] if new_data else old_xp + xp_gain
        new_level, _ = level_from_xp(new_xp)
        # Update stored level
        if new_level != old_level:
            await self.bot.db.execute(
                "UPDATE levels SET level = ? WHERE guild_id = ? AND user_id = ?",
                (new_level, message.guild.id, message.author.id)
            )
            await self._on_level_up(message, new_level, config)

    async def _on_level_up(self, message: discord.Message, new_level: int, config):
        guild = message.guild
        member = message.author
        # Level rewards
        rewards = await self.bot.db.get_level_rewards(guild.id)
        for r in rewards:
            if new_level >= r["level_needed"]:
                role = guild.get_role(r["role_id"])
                if role and role not in member.roles:
                    try:
                        await member.add_roles(role, reason=f"Level {new_level} reward")
                    except Exception:
                        pass
        # Level-up message
        levelup_channel_id = config["levelup_channel"] if config else None
        levelup_msg = config["levelup_message"] if config else None
        target_channel = guild.get_channel(levelup_channel_id) if levelup_channel_id else message.channel
        if not target_channel:
            target_channel = message.channel
        msg_text = levelup_msg or f"🎉 Congratulations {member.mention}! You reached level **{new_level}**!"
        msg_text = msg_text.replace("{user}", member.mention).replace("{level}", str(new_level)).replace("{guild}", guild.name)
        try:
            await target_channel.send(msg_text)
        except Exception:
            pass

    @commands.hybrid_command(name="level", description="Voir le niveau d'un membre")
    @app_commands.describe(member="Membre (défaut: vous)")
    async def level(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        data = await self.bot.db.get_level(ctx.guild.id, member.id)
        if not data:
            return await ctx.send(embed=EmbedBuilder.info(f"{member.display_name} has no XP yet."))
        total_xp = data["xp"]
        level, xp_in_level = level_from_xp(total_xp)
        xp_needed = xp_for_level(level + 1)
        embed = discord.Embed(
            title=f"📊 Level: {member.display_name}",
            color=discord.Color.blue(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Level", value=str(level), inline=True)
        embed.add_field(name="XP", value=f"{xp_in_level}/{xp_needed}", inline=True)
        embed.add_field(name="Total XP", value=str(total_xp), inline=True)
        progress = int((xp_in_level / xp_needed) * 20)
        bar = "█" * progress + "░" * (20 - progress)
        embed.add_field(name="Progress", value=f"`[{bar}]` {xp_in_level}/{xp_needed}", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="leaderboard", description="Classement XP")
    async def leaderboard(self, ctx: commands.Context):
        lb = await self.bot.db.get_leaderboard(ctx.guild.id, 10)
        if not lb:
            return await ctx.send(embed=EmbedBuilder.info("No data yet."))
        lines = []
        for i, row in enumerate(lb, 1):
            member = ctx.guild.get_member(row["user_id"])
            name = member.display_name if member else f"User {row['user_id']}"
            level, _ = level_from_xp(row["xp"])
            lines.append(f"`{i}.` {name} — Level **{level}** ({row['xp']} XP)")
        await ctx.send(embed=EmbedBuilder.info("XP Leaderboard", "\n".join(lines)))

    @commands.hybrid_command(name="setxp", description="Définir l'XP d'un membre")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(member="Membre", amount="Montant XP")
    async def setxp(self, ctx: commands.Context, member: discord.Member, amount: int):
        await self.bot.db.set_xp(ctx.guild.id, member.id, amount)
        await ctx.send(embed=EmbedBuilder.success(f"XP of {member.mention} set to {amount}."))

    @commands.hybrid_command(name="resetxp", description="Réinitialiser l'XP d'un membre")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(member="Membre")
    async def resetxp(self, ctx: commands.Context, member: discord.Member):
        await self.bot.db.set_xp(ctx.guild.id, member.id, 0)
        await ctx.send(embed=EmbedBuilder.success(f"XP of {member.mention} reset."))

    @commands.hybrid_group(name="levelreward", description="Récompenses de niveau", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def levelreward(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @levelreward.command(name="add", description="Ajouter une récompense de niveau")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(level="Niveau requis", role="Rôle")
    async def levelreward_add(self, ctx: commands.Context, level: int, role: discord.Role):
        rid = await self.bot.db.add_level_reward(ctx.guild.id, level, role.id)
        await ctx.send(embed=EmbedBuilder.success(f"Level reward added (ID: {rid}): Level {level} → {role.mention}"))

    @levelreward.command(name="remove", description="Supprimer une récompense de niveau")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(reward_id="ID de la récompense")
    async def levelreward_remove(self, ctx: commands.Context, reward_id: int):
        await self.bot.db.remove_level_reward(reward_id)
        await ctx.send(embed=EmbedBuilder.success(f"Level reward `{reward_id}` removed."))

    @levelreward.command(name="list", description="Liste des récompenses")
    async def levelreward_list(self, ctx: commands.Context):
        rewards = await self.bot.db.get_level_rewards(ctx.guild.id)
        if not rewards:
            return await ctx.send(embed=EmbedBuilder.info("No level rewards."))
        lines = [f"`{r['id']}` — Level {r['level_needed']} → <@&{r['role_id']}>" for r in rewards]
        await ctx.send(embed=EmbedBuilder.info(f"Level Rewards ({len(rewards)})", "\n".join(lines)))

    @commands.hybrid_group(name="levelconfig", description="Configuration du système de niveaux", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def levelconfig(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @levelconfig.command(name="xp_rate", description="Définir le taux XP")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(min_xp="XP min", max_xp="XP max")
    async def levelconfig_xp_rate(self, ctx: commands.Context, min_xp: int, max_xp: int):
        await self.bot.db.update_level_config(ctx.guild.id, xp_min=min_xp, xp_max=max_xp)
        await ctx.send(embed=EmbedBuilder.success(f"XP rate set to {min_xp}-{max_xp}."))

    @levelconfig.command(name="cooldown", description="Définir le cooldown XP")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(seconds="Cooldown en secondes")
    async def levelconfig_cooldown(self, ctx: commands.Context, seconds: int):
        await self.bot.db.update_level_config(ctx.guild.id, cooldown=seconds)
        await ctx.send(embed=EmbedBuilder.success(f"XP cooldown set to {seconds}s."))

    @levelconfig.command(name="ignored_channels", description="Ignorer un salon pour l'XP")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon à ignorer")
    async def levelconfig_ignored(self, ctx: commands.Context, channel: discord.TextChannel):
        config = await self.bot.db.get_level_config(ctx.guild.id)
        ignored = json.loads(config["ignored_channels"]) if config and config["ignored_channels"] else []
        if channel.id not in ignored:
            ignored.append(channel.id)
        await self.bot.db.update_level_config(ctx.guild.id, ignored_channels=json.dumps(ignored))
        await ctx.send(embed=EmbedBuilder.success(f"{channel.mention} added to ignored channels."))


async def setup(bot):
    await bot.add_cog(Levels(bot))
