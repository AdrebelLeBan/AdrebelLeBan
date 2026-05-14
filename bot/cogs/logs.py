import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone
import logging

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.logs")


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _log(self, guild: discord.Guild, embed: discord.Embed):
        g = await self.bot.db.get_guild(guild.id)
        if not g or not g["logs_channel"]:
            return
        ch = guild.get_channel(g["logs_channel"])
        if ch:
            try:
                await ch.send(embed=embed)
            except Exception:
                pass

    @commands.hybrid_group(name="logs", description="Configurer les logs publics", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def logs_group(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @logs_group.command(name="set", description="Définir le salon de logs")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon de logs")
    async def logs_set(self, ctx: commands.Context, channel: discord.TextChannel):
        await self.bot.db.update_guild(ctx.guild.id, logs_channel=channel.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"Salon de logs défini : {channel.mention}"))

    @logs_group.command(name="disable", description="Désactiver les logs")
    @commands.has_permissions(manage_guild=True)
    async def logs_disable(self, ctx: commands.Context):
        await self.bot.db.update_guild(ctx.guild.id, logs_channel=None)
        await ctx.send(embed=EmbedBuilder.success(description="Logs désactivés."))

    @commands.hybrid_group(name="internallogs", description="Configurer les logs internes", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def internallogs_group(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @internallogs_group.command(name="set", description="Définir le salon de logs internes")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon")
    async def internallogs_set(self, ctx: commands.Context, channel: discord.TextChannel):
        await self.bot.db.update_guild(ctx.guild.id, internal_logs_channel=channel.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"Logs internes : {channel.mention}"))

    # ── Discord events ─────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        e = discord.Embed(title="📥 Membre rejoint", color=0x2ECC71, timestamp=datetime.utcnow())
        e.set_author(name=str(member), icon_url=member.display_avatar.url)
        e.add_field(name="Compte créé", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        e.set_footer(text=f"ID: {member.id}")
        await self._log(member.guild, e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        e = discord.Embed(title="📤 Membre parti", color=0xFF4444, timestamp=datetime.utcnow())
        e.set_author(name=str(member), icon_url=member.display_avatar.url)
        roles = [r.mention for r in member.roles if r != member.guild.default_role]
        if roles:
            e.add_field(name="Rôles", value=", ".join(roles[:10]), inline=False)
        e.set_footer(text=f"ID: {member.id}")
        await self._log(member.guild, e)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        e = discord.Embed(title="🗑️ Message supprimé", color=0xFF8C00, timestamp=datetime.utcnow())
        e.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
        e.add_field(name="Salon", value=message.channel.mention, inline=True)
        if message.content:
            e.add_field(name="Contenu", value=message.content[:1024], inline=False)
        e.set_footer(text=f"ID: {message.author.id}")
        await self._log(message.guild, e)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not before.guild or before.author.bot or before.content == after.content:
            return
        e = discord.Embed(title="✏️ Message modifié", color=0x3498DB, timestamp=datetime.utcnow())
        e.set_author(name=str(before.author), icon_url=before.author.display_avatar.url)
        e.add_field(name="Salon", value=before.channel.mention, inline=True)
        e.add_field(name="Avant", value=before.content[:512] or "*vide*", inline=False)
        e.add_field(name="Après", value=after.content[:512] or "*vide*", inline=False)
        e.set_footer(text=f"ID: {before.author.id}")
        await self._log(before.guild, e)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles]
            removed = [r for r in before.roles if r not in after.roles]
            if added or removed:
                e = discord.Embed(title="🎭 Rôles modifiés", color=0x9B59B6, timestamp=datetime.utcnow())
                e.set_author(name=str(after), icon_url=after.display_avatar.url)
                if added:
                    e.add_field(name="Ajoutés", value=", ".join(r.mention for r in added), inline=True)
                if removed:
                    e.add_field(name="Retirés", value=", ".join(r.mention for r in removed), inline=True)
                await self._log(after.guild, e)
        if before.nick != after.nick:
            e = discord.Embed(title="📝 Pseudo modifié", color=0x1ABC9C, timestamp=datetime.utcnow())
            e.set_author(name=str(after), icon_url=after.display_avatar.url)
            e.add_field(name="Avant", value=before.nick or before.name, inline=True)
            e.add_field(name="Après", value=after.nick or after.name, inline=True)
            await self._log(after.guild, e)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        e = discord.Embed(title="➕ Salon créé", color=0x2ECC71, timestamp=datetime.utcnow())
        e.add_field(name="Salon", value=f"{channel.mention} (`{channel.name}`)", inline=True)
        e.add_field(name="Type", value=str(channel.type), inline=True)
        await self._log(channel.guild, e)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        e = discord.Embed(title="🗑️ Salon supprimé", color=0xFF4444, timestamp=datetime.utcnow())
        e.add_field(name="Salon", value=f"`{channel.name}` (ID: {channel.id})", inline=True)
        await self._log(channel.guild, e)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if before.channel == after.channel:
            return
        e = discord.Embed(title="🎙️ Vocal", color=0x1ABC9C, timestamp=datetime.utcnow())
        e.set_author(name=str(member), icon_url=member.display_avatar.url)
        if before.channel and after.channel:
            e.description = f"{member.mention} déplacé : {before.channel.mention} → {after.channel.mention}"
        elif after.channel:
            e.description = f"{member.mention} a rejoint {after.channel.mention}"
        else:
            e.description = f"{member.mention} a quitté {before.channel.mention}"
        await self._log(member.guild, e)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        e = discord.Embed(title="🔨 Membre banni", color=0xFF4444, timestamp=datetime.utcnow())
        e.set_author(name=str(user), icon_url=user.display_avatar.url)
        e.set_footer(text=f"ID: {user.id}")
        await self._log(guild, e)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        e = discord.Embed(title="✅ Membre débanni", color=0x2ECC71, timestamp=datetime.utcnow())
        e.set_author(name=str(user), icon_url=user.display_avatar.url)
        e.set_footer(text=f"ID: {user.id}")
        await self._log(guild, e)


async def setup(bot):
    await bot.add_cog(Logs(bot))
