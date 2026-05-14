import discord
from discord.ext import commands
from discord import app_commands
from discord.ext import tasks
import logging

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.counters")


class Counters(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.update_counters.start()

    def cog_unload(self):
        self.update_counters.cancel()

    @tasks.loop(minutes=5)
    async def update_counters(self):
        for guild in self.bot.guilds:
            try:
                await self._update_guild_counters(guild)
            except Exception as e:
                logger.error(f"Counter update error for {guild.id}: {e}")

    @update_counters.before_loop
    async def before_update(self):
        await self.bot.wait_until_ready()

    async def _update_guild_counters(self, guild: discord.Guild):
        counters = await self.bot.db.get_counters(guild.id)
        for c in counters:
            ch = guild.get_channel(c["channel_id"])
            if not ch:
                continue
            count = await self._get_count(guild, c["counter_type"], c["role_id"])
            if count is None:
                continue
            template = c["template"]
            new_name = template.replace("{count}", str(count))
            if c["role_id"]:
                role = guild.get_role(c["role_id"])
                if role:
                    new_name = new_name.replace("{role_name}", role.name)
            try:
                if ch.name != new_name:
                    await ch.edit(name=new_name)
            except Exception:
                pass

    async def _get_count(self, guild: discord.Guild, counter_type: str, role_id: int = None):
        if counter_type == "members":
            return guild.member_count
        elif counter_type == "online":
            return sum(1 for m in guild.members if m.status != discord.Status.offline and not m.bot)
        elif counter_type == "bots":
            return sum(1 for m in guild.members if m.bot)
        elif counter_type == "roles":
            return len(guild.roles)
        elif counter_type == "channels":
            return len(guild.channels)
        elif counter_type == "boosters":
            return guild.premium_subscription_count or 0
        elif counter_type == "custom" and role_id:
            role = guild.get_role(role_id)
            if role:
                return len(role.members)
        return None

    @commands.hybrid_group(name="counter", description="Compteurs de serveur", invoke_without_command=True)
    @commands.has_permissions(manage_channels=True)
    async def counter(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @counter.command(name="create", description="Créer un compteur")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(
        counter_type="Type (members/online/bots/roles/channels/boosters/custom)",
        template="Template du nom (ex: Members: {count})",
        role="Rôle (pour type custom)"
    )
    async def counter_create(self, ctx: commands.Context, counter_type: str, template: str, role: discord.Role = None):
        valid_types = {"members", "online", "bots", "roles", "channels", "boosters", "custom"}
        if counter_type not in valid_types:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid type. Use: {', '.join(valid_types)}"))
        if counter_type == "custom" and not role:
            return await ctx.send(embed=EmbedBuilder.error("Role required for custom counter."))
        # Get initial count
        count = await self._get_count(ctx.guild, counter_type, role.id if role else None) or 0
        name = template.replace("{count}", str(count))
        if role:
            name = name.replace("{role_name}", role.name)
        try:
            ch = await ctx.guild.create_voice_channel(
                name=name,
                reason=f"Counter created by {ctx.author}",
            )
            # Make it read-only
            await ch.set_permissions(ctx.guild.default_role, connect=False, view_channel=True)
        except Exception as e:
            return await ctx.send(embed=EmbedBuilder.error(f"Failed: {e}"))
        counter_id = await self.bot.db.create_counter(
            ctx.guild.id, ch.id, counter_type, template, role.id if role else None
        )
        await ctx.send(embed=EmbedBuilder.success(f"Counter created: {ch.mention} (ID: {counter_id})"))

    @counter.command(name="delete", description="Supprimer un compteur")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(counter_id="ID du compteur")
    async def counter_delete(self, ctx: commands.Context, counter_id: int):
        c = await self.bot.db.fetchone("SELECT * FROM counters WHERE id = ? AND guild_id = ?", (counter_id, ctx.guild.id))
        if not c:
            return await ctx.send(embed=EmbedBuilder.error(f"Counter `{counter_id}` not found."))
        ch = ctx.guild.get_channel(c["channel_id"])
        if ch:
            try:
                await ch.delete(reason="Counter deleted")
            except Exception:
                pass
        await self.bot.db.delete_counter(counter_id)
        await ctx.send(embed=EmbedBuilder.success(f"Counter `{counter_id}` deleted."))

    @counter.command(name="list", description="Liste des compteurs")
    async def counter_list(self, ctx: commands.Context):
        counters = await self.bot.db.get_counters(ctx.guild.id)
        if not counters:
            return await ctx.send(embed=EmbedBuilder.info("No counters configured."))
        lines = [f"`{c['id']}` — `{c['counter_type']}` | template: `{c['template']}` | <#{c['channel_id']}>" for c in counters]
        await ctx.send(embed=EmbedBuilder.info(f"Counters ({len(counters)})", "\n".join(lines)))


async def setup(bot):
    await bot.add_cog(Counters(bot))
