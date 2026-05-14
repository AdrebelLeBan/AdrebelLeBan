import discord
from discord.ext import commands
from discord import app_commands
import logging

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.invites")


class Invites(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._invite_cache: dict[int, dict[str, int]] = {}

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            await self._cache_invites(guild)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        await self._cache_invites(guild)

    async def _cache_invites(self, guild: discord.Guild):
        try:
            invites = await guild.invites()
            self._invite_cache[guild.id] = {inv.code: inv.uses for inv in invites}
        except Exception:
            self._invite_cache[guild.id] = {}

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if invite.guild:
            self._invite_cache.setdefault(invite.guild.id, {})[invite.code] = invite.uses or 0

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        try:
            new_invites = await guild.invites()
        except Exception:
            return
        old_cache = self._invite_cache.get(guild.id, {})
        inviter = None
        used_code = None
        for inv in new_invites:
            old_uses = old_cache.get(inv.code, 0)
            if inv.uses and inv.uses > old_uses:
                inviter = inv.inviter
                used_code = inv.code
                break
        self._invite_cache[guild.id] = {inv.code: inv.uses for inv in new_invites}
        if inviter:
            await self.bot.db.track_invite(guild.id, inviter.id, member.id, used_code)
            # Check invite rewards
            count_row = await self.bot.db.get_invite_count(guild.id, inviter.id)
            if count_row:
                total = (count_row["total"] or 0) + (count_row["bonus"] or 0)
                rewards = await self.bot.db.get_invite_rewards(guild.id)
                inviter_member = guild.get_member(inviter.id)
                if inviter_member:
                    for reward in rewards:
                        if total >= reward["invites_needed"]:
                            role = guild.get_role(reward["role_id"])
                            if role and role not in inviter_member.roles:
                                await inviter_member.add_roles(role, reason=f"Invite reward: {total} invites")

    @commands.hybrid_command(name="invites", description="Voir les invitations d'un utilisateur")
    @app_commands.describe(member="Membre (défaut: vous)")
    async def invites(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        count = await self.bot.db.get_invite_count(ctx.guild.id, member.id)
        total = count["total"] if count else 0
        bonus = count["bonus"] if count else 0
        embed = discord.Embed(
            title=f"Invitations de {member}",
            description=f"**Total:** {total + bonus}\n**Organiques:** {total}\n**Bonus:** {bonus}",
            color=discord.Color.blue(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="inviteleaderboard", description="Classement des invitations")
    async def inviteleaderboard(self, ctx: commands.Context):
        lb = await self.bot.db.get_invite_leaderboard(ctx.guild.id, 10)
        if not lb:
            return await ctx.send(embed=EmbedBuilder.info("No invite data."))
        lines = []
        for i, row in enumerate(lb, 1):
            member = ctx.guild.get_member(row["user_id"])
            name = member.display_name if member else f"User {row['user_id']}"
            total = (row["total"] or 0) + (row["bonus"] or 0)
            lines.append(f"`{i}.` {name} — **{total}** invites")
        await ctx.send(embed=EmbedBuilder.info("Invite Leaderboard", "\n".join(lines)))

    @commands.hybrid_command(name="inviteadd", description="Ajouter des invitations manuellement")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(member="Membre", amount="Montant")
    async def inviteadd(self, ctx: commands.Context, member: discord.Member, amount: int):
        await self.bot.db.adjust_invites(ctx.guild.id, member.id, amount)
        await ctx.send(embed=EmbedBuilder.success(f"Added {amount} invite(s) to {member.mention}."))

    @commands.hybrid_command(name="inviteremove", description="Retirer des invitations")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(member="Membre", amount="Montant")
    async def inviteremove(self, ctx: commands.Context, member: discord.Member, amount: int):
        await self.bot.db.adjust_invites(ctx.guild.id, member.id, -amount)
        await ctx.send(embed=EmbedBuilder.success(f"Removed {amount} invite(s) from {member.mention}."))

    @commands.hybrid_command(name="invitereset", description="Réinitialiser les invitations d'un membre")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(member="Membre")
    async def invitereset(self, ctx: commands.Context, member: discord.Member):
        await self.bot.db.reset_invites(ctx.guild.id, member.id)
        await ctx.send(embed=EmbedBuilder.success(f"Invites reset for {member.mention}."))

    @commands.hybrid_group(name="reward", description="Récompenses d'invitations", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def reward(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @reward.command(name="add", description="Ajouter une récompense")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(invites_needed="Invitations requises", role="Rôle à attribuer")
    async def reward_add(self, ctx: commands.Context, invites_needed: int, role: discord.Role):
        rid = await self.bot.db.add_invite_reward(ctx.guild.id, invites_needed, role.id)
        await ctx.send(embed=EmbedBuilder.success(f"Reward added (ID: {rid}): {invites_needed} invites → {role.mention}"))

    @reward.command(name="remove", description="Supprimer une récompense")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(reward_id="ID de la récompense")
    async def reward_remove(self, ctx: commands.Context, reward_id: int):
        await self.bot.db.remove_invite_reward(reward_id)
        await ctx.send(embed=EmbedBuilder.success(f"Reward `{reward_id}` removed."))

    @reward.command(name="list", description="Liste des récompenses")
    async def reward_list(self, ctx: commands.Context):
        rewards = await self.bot.db.get_invite_rewards(ctx.guild.id)
        if not rewards:
            return await ctx.send(embed=EmbedBuilder.info("No invite rewards configured."))
        lines = [f"`{r['id']}` — {r['invites_needed']} invites → <@&{r['role_id']}>" for r in rewards]
        await ctx.send(embed=EmbedBuilder.info(f"Invite Rewards ({len(rewards)})", "\n".join(lines)))


async def setup(bot):
    await bot.add_cog(Invites(bot))
