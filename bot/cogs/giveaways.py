import discord
from discord.ext import commands
from discord import app_commands
from discord.ext import tasks
from datetime import datetime, timezone, timedelta
import logging
import json
import random
import asyncio

from bot.core.embeds import EmbedBuilder
from bot.utils.converters import parse_duration, format_duration

logger = logging.getLogger("akabot.giveaways")


class GiveawayButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎉 Enter Giveaway", style=discord.ButtonStyle.primary, custom_id="giveaway_enter")
    async def enter_giveaway(self, interaction: discord.Interaction, button: discord.ui.Button):
        giveaway = await interaction.client.db.get_giveaway_by_message(interaction.message.id)
        if not giveaway:
            return await interaction.response.send_message("Giveaway not found.", ephemeral=True)
        if giveaway["ended"]:
            return await interaction.response.send_message("This giveaway has ended.", ephemeral=True)
        entries = json.loads(giveaway["entries"])
        if interaction.user.id in entries:
            entries.remove(interaction.user.id)
            await interaction.client.db.update_giveaway(giveaway["id"], entries=json.dumps(entries))
            return await interaction.response.send_message("You have left the giveaway.", ephemeral=True)
        # Check voice requirement
        if giveaway["require_voice"]:
            if not interaction.user.voice:
                return await interaction.response.send_message("You must be in a voice channel to enter!", ephemeral=True)
        # Check required roles
        required_roles = json.loads(giveaway["required_roles"])
        if required_roles:
            member_role_ids = [r.id for r in interaction.user.roles]
            if not any(r in member_role_ids for r in required_roles):
                return await interaction.response.send_message("You don't have the required roles.", ephemeral=True)
        # Check account age
        if giveaway["min_account_age"] > 0:
            age_days = (datetime.now(timezone.utc) - interaction.user.created_at).days
            if age_days < giveaway["min_account_age"]:
                return await interaction.response.send_message(f"Your account must be at least {giveaway['min_account_age']} days old.", ephemeral=True)
        entries.append(interaction.user.id)
        await interaction.client.db.update_giveaway(giveaway["id"], entries=json.dumps(entries))
        await interaction.response.send_message(f"You have entered the giveaway! ({len(entries)} entries)", ephemeral=True)
        # Update embed
        try:
            embed = interaction.message.embeds[0]
            if embed.footer:
                embed.set_footer(text=f"{len(entries)} entries | Ends")
            await interaction.message.edit(embed=embed)
        except Exception:
            pass


class Giveaways(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.add_view(GiveawayButton())
        self.check_giveaways.start()

    def cog_unload(self):
        self.check_giveaways.cancel()

    @tasks.loop(seconds=30)
    async def check_giveaways(self):
        for guild in self.bot.guilds:
            try:
                active = await self.bot.db.get_active_giveaways(guild.id)
                for g in active:
                    ends_at = datetime.fromisoformat(g["ends_at"])
                    if ends_at.tzinfo is None:
                        ends_at = ends_at.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) >= ends_at:
                        await self._end_giveaway(guild, g)
            except Exception as e:
                logger.error(f"Giveaway check error: {e}")

    @check_giveaways.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()

    async def _end_giveaway(self, guild: discord.Guild, giveaway):
        try:
            await self.bot.db.update_giveaway(giveaway["id"], ended=1)
            channel = guild.get_channel(giveaway["channel_id"])
            if not channel:
                return
            entries = json.loads(giveaway["entries"])
            imposed = json.loads(giveaway["imposed_winners"])
            winners = []
            if imposed:
                winners = [uid for uid in imposed if uid in entries]
            remaining_count = giveaway["winners_count"] - len(winners)
            remaining_pool = [e for e in entries if e not in winners]
            if remaining_count > 0 and remaining_pool:
                picked = random.sample(remaining_pool, min(remaining_count, len(remaining_pool)))
                winners.extend(picked)
            await self.bot.db.update_giveaway(giveaway["id"], winners=json.dumps(winners))
            if not winners:
                embed = discord.Embed(
                    title=f"🎉 Giveaway Ended: {giveaway['prize']}",
                    description="No winners! Not enough entries.",
                    color=discord.Color.red(),
                    timestamp=datetime.utcnow(),
                )
            else:
                winner_mentions = " ".join(f"<@{w}>" for w in winners)
                embed = discord.Embed(
                    title=f"🎉 Giveaway Ended: {giveaway['prize']}",
                    description=f"**Winner(s):** {winner_mentions}\n**Hosted by:** <@{giveaway['host_id']}>",
                    color=discord.Color.gold(),
                    timestamp=datetime.utcnow(),
                )
                winner_mentions_str = " ".join(f"<@{w}>" for w in winners)
                await channel.send(f"🎊 Congratulations {winner_mentions_str}! You won **{giveaway['prize']}**!")
            if giveaway["message_id"]:
                try:
                    msg = await channel.fetch_message(giveaway["message_id"])
                    await msg.edit(embed=embed, view=None)
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"End giveaway error: {e}")

    @commands.hybrid_group(name="giveaway", description="Système de giveaways", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def giveaway(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @giveaway.command(name="create", description="Créer un giveaway")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        channel="Salon du giveaway",
        duration="Durée (ex: 1d, 2h)",
        prize="Prix",
        winners="Nombre de gagnants",
    )
    async def giveaway_create(self, ctx: commands.Context, channel: discord.TextChannel, duration: str, prize: str, winners: int = 1):
        td = parse_duration(duration)
        if not td:
            return await ctx.send(embed=EmbedBuilder.error("Invalid duration."), ephemeral=True)
        ends_at = datetime.now(timezone.utc) + td
        ends_ts = int(ends_at.timestamp())
        giveaway_id = await self.bot.db.create_giveaway(
            ctx.guild.id, channel.id, ctx.author.id, prize, winners, ends_at.isoformat()
        )
        embed = discord.Embed(
            title=f"🎉 Giveaway: {prize}",
            description=(
                f"**Prize:** {prize}\n"
                f"**Winners:** {winners}\n"
                f"**Ends:** <t:{ends_ts}:R>\n"
                f"**Hosted by:** {ctx.author.mention}\n\n"
                "Click the button below to enter!"
            ),
            color=discord.Color.gold(),
            timestamp=ends_at,
        )
        embed.set_footer(text=f"0 entries | Ends")
        view = GiveawayButton()
        msg = await channel.send(embed=embed, view=view)
        await self.bot.db.update_giveaway(giveaway_id, message_id=msg.id)
        await ctx.send(embed=EmbedBuilder.success(f"Giveaway created in {channel.mention} (ID: {giveaway_id})"))

    @giveaway.command(name="end", description="Terminer un giveaway de force")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(message_id="ID du message du giveaway")
    async def giveaway_end(self, ctx: commands.Context, message_id: str):
        g = await self.bot.db.get_giveaway_by_message(int(message_id))
        if not g or g["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Giveaway not found."), ephemeral=True)
        await self._end_giveaway(ctx.guild, g)
        await ctx.send(embed=EmbedBuilder.success("Giveaway ended."))

    @giveaway.command(name="reroll", description="Relancer un giveaway")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(message_id="ID du message du giveaway")
    async def giveaway_reroll(self, ctx: commands.Context, message_id: str):
        g = await self.bot.db.get_giveaway_by_message(int(message_id))
        if not g or g["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Giveaway not found."), ephemeral=True)
        entries = json.loads(g["entries"])
        if not entries:
            return await ctx.send(embed=EmbedBuilder.error("No entries to reroll from."), ephemeral=True)
        winners = random.sample(entries, min(g["winners_count"], len(entries)))
        winner_str = " ".join(f"<@{w}>" for w in winners)
        await ctx.send(embed=EmbedBuilder.success(f"Rerolled! New winner(s): {winner_str}"))

    @giveaway.command(name="delete", description="Supprimer un giveaway")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(message_id="ID du message")
    async def giveaway_delete(self, ctx: commands.Context, message_id: str):
        g = await self.bot.db.get_giveaway_by_message(int(message_id))
        if not g or g["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Giveaway not found."), ephemeral=True)
        await self.bot.db.execute("DELETE FROM giveaways WHERE id = ?", (g["id"],))
        ch = ctx.guild.get_channel(g["channel_id"])
        if ch and g["message_id"]:
            try:
                msg = await ch.fetch_message(g["message_id"])
                await msg.delete()
            except Exception:
                pass
        await ctx.send(embed=EmbedBuilder.success("Giveaway deleted."))

    @giveaway.command(name="list", description="Liste des giveaways actifs")
    async def giveaway_list(self, ctx: commands.Context):
        giveaways = await self.bot.db.get_active_giveaways(ctx.guild.id)
        if not giveaways:
            return await ctx.send(embed=EmbedBuilder.info("No active giveaways."))
        lines = [f"• `{g['id']}` — **{g['prize']}** | {g['winners_count']} winner(s) | ends <t:{int(datetime.fromisoformat(g['ends_at']).timestamp())}:R>" for g in giveaways]
        await ctx.send(embed=EmbedBuilder.info(f"Active Giveaways ({len(giveaways)})", "\n".join(lines)))


async def setup(bot):
    await bot.add_cog(Giveaways(bot))
