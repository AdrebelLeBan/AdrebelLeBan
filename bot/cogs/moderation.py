import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone, timedelta
import logging
import json
from typing import Optional

from bot.core.embeds import EmbedBuilder
from bot.utils.converters import parse_duration, format_duration
from bot.utils.formatters import user_mention, truncate

logger = logging.getLogger("akabot.moderation")


async def _send_log(bot, guild: discord.Guild, embed: discord.Embed):
    g = await bot.db.get_guild(guild.id)
    if g and g["logs_channel"]:
        ch = guild.get_channel(g["logs_channel"])
        if ch:
            try:
                await ch.send(embed=embed)
            except Exception:
                pass


async def _internal_log(bot, guild_id: int, user_id: int, command: str, args: str, result: str):
    await bot.db.add_internal_log(guild_id, user_id, command, args, result)
    g = await bot.db.get_guild(guild_id)
    if g and g["internal_logs_channel"]:
        guild = bot.get_guild(guild_id)
        if guild:
            ch = guild.get_channel(g["internal_logs_channel"])
            if ch:
                e = discord.Embed(
                    description=f"**Commande** : `{command}`\n**Args** : {args}\n**Résultat** : {result}",
                    color=0x95A5A6,
                    timestamp=datetime.utcnow(),
                )
                e.set_footer(text=f"User ID: {user_id}")
                try:
                    await ch.send(embed=e)
                except Exception:
                    pass


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _check_hierarchy(self, mod: discord.Member, target: discord.Member) -> bool:
        return mod.top_role > target.top_role or mod.guild.owner == mod

    def _bot_check_hierarchy(self, target: discord.Member) -> bool:
        me = target.guild.me
        return me.top_role > target.top_role

    # ── warn ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="warn", description="Avertir un membre")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(member="Membre à avertir", reason="Raison")
    async def warn(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Aucune raison"):
        if member == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error(description="Vous ne pouvez pas vous avertir vous-même."), ephemeral=True)
        wid = await self.bot.db.add_warning(ctx.guild.id, member.id, ctx.author.id, reason)
        count = await self.bot.db.count_warnings(ctx.guild.id, member.id)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "warn", reason)
        embed = EmbedBuilder.moderation("Avertissement", member, ctx.author, reason, **{"Avert. total": count, "ID": f"#{wid}"})
        await ctx.send(embed=embed)
        try:
            dm_embed = discord.Embed(
                title=f"⚠️ Avertissement sur {ctx.guild.name}",
                description=f"**Raison :** {reason}\n**Total :** {count} avertissement(s)",
                color=0xFFAA00
            )
            await member.send(embed=dm_embed)
        except Exception:
            pass
        await _send_log(self.bot, ctx.guild, embed)
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "warn", f"{member} | {reason}", f"#{wid}")

    # ── kick ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="kick", description="Expulser un membre")
    @commands.has_permissions(kick_members=True)
    @app_commands.describe(member="Membre à expulser", reason="Raison")
    async def kick(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Aucune raison"):
        if not self._check_hierarchy(ctx.author, member):
            return await ctx.send(embed=EmbedBuilder.error(description="Vous ne pouvez pas agir sur ce membre (hiérarchie)."), ephemeral=True)
        if not self._bot_check_hierarchy(member):
            return await ctx.send(embed=EmbedBuilder.error(description="Je ne peux pas expulser ce membre (hiérarchie)."), ephemeral=True)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "kick", reason)
        embed = EmbedBuilder.moderation("Expulsion (Kick)", member, ctx.author, reason)
        try:
            dm_e = discord.Embed(title=f"👢 Vous avez été expulsé de {ctx.guild.name}", description=f"**Raison :** {reason}", color=0xFF4444)
            await member.send(embed=dm_e)
        except Exception:
            pass
        await member.kick(reason=f"{ctx.author}: {reason}")
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "kick", str(member), "ok")

    # ── ban ───────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="ban", description="Bannir un membre")
    @commands.has_permissions(ban_members=True)
    @app_commands.describe(member="Membre à bannir", reason="Raison", delete_days="Jours de messages à supprimer")
    async def ban(self, ctx: commands.Context, member: discord.Member, delete_days: int = 0, *, reason: str = "Aucune raison"):
        if not self._check_hierarchy(ctx.author, member):
            return await ctx.send(embed=EmbedBuilder.error(description="Hiérarchie insuffisante."), ephemeral=True)
        if not self._bot_check_hierarchy(member):
            return await ctx.send(embed=EmbedBuilder.error(description="Je ne peux pas bannir ce membre."), ephemeral=True)
        await self.bot.db.add_ban(ctx.guild.id, member.id, ctx.author.id, reason)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "ban", reason)
        embed = EmbedBuilder.moderation("Bannissement", member, ctx.author, reason)
        try:
            dm_e = discord.Embed(title=f"🔨 Vous avez été banni de {ctx.guild.name}", description=f"**Raison :** {reason}", color=0xFF4444)
            await member.send(embed=dm_e)
        except Exception:
            pass
        await member.ban(reason=f"{ctx.author}: {reason}", delete_message_days=max(0, min(7, delete_days)))
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "ban", str(member), "ok")

    # ── tempban ───────────────────────────────────────────────────────────
    @commands.hybrid_command(name="tempban", description="Bannir temporairement un membre")
    @commands.has_permissions(ban_members=True)
    @app_commands.describe(member="Membre", duration="Durée (ex: 1d, 2h)", reason="Raison")
    async def tempban(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = "Aucune raison"):
        td = parse_duration(duration)
        if not td:
            return await ctx.send(embed=EmbedBuilder.error(description="Durée invalide. Ex: `1d`, `2h`, `30m`"), ephemeral=True)
        if not self._check_hierarchy(ctx.author, member):
            return await ctx.send(embed=EmbedBuilder.error(description="Hiérarchie insuffisante."), ephemeral=True)
        expires = datetime.now(timezone.utc) + td
        await self.bot.db.add_ban(ctx.guild.id, member.id, ctx.author.id, reason, expires)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "tempban", reason, duration)
        embed = EmbedBuilder.moderation("Bannissement temporaire", member, ctx.author, reason, **{"Durée": format_duration(td)})
        try:
            dm_e = discord.Embed(title=f"🔨 Bannissement temporaire de {ctx.guild.name}", description=f"**Raison :** {reason}\n**Durée :** {format_duration(td)}", color=0xFF4444)
            await member.send(embed=dm_e)
        except Exception:
            pass
        await member.ban(reason=f"[TEMPBAN {format_duration(td)}] {ctx.author}: {reason}")
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "tempban", f"{member} {duration}", "ok")
        # Schedule unban
        self.bot.loop.call_later(td.total_seconds(), lambda: self.bot.loop.create_task(self._do_unban(ctx.guild, member.id, "Tempban expiré")))

    async def _do_unban(self, guild: discord.Guild, user_id: int, reason: str):
        try:
            user = await self.bot.fetch_user(user_id)
            await guild.unban(user, reason=reason)
            await self.bot.db.deactivate_ban(guild.id, user_id)
        except Exception:
            pass

    # ── unban ─────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="unban", description="Débannir un utilisateur")
    @commands.has_permissions(ban_members=True)
    @app_commands.describe(user_id="ID de l'utilisateur", reason="Raison")
    async def unban(self, ctx: commands.Context, user_id: str, *, reason: str = "Aucune raison"):
        try:
            uid = int(user_id)
            user = await self.bot.fetch_user(uid)
        except (ValueError, discord.NotFound):
            return await ctx.send(embed=EmbedBuilder.error(description="Utilisateur introuvable."), ephemeral=True)
        try:
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason}")
        except discord.NotFound:
            return await ctx.send(embed=EmbedBuilder.error(description="Cet utilisateur n'est pas banni."), ephemeral=True)
        await self.bot.db.deactivate_ban(ctx.guild.id, uid)
        embed = EmbedBuilder.moderation("Débannissement", user, ctx.author, reason)
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)

    # ── banlist ───────────────────────────────────────────────────────────
    @commands.hybrid_command(name="banlist", description="Liste des bannissements")
    @commands.has_permissions(ban_members=True)
    async def banlist(self, ctx: commands.Context):
        bans = await self.bot.db.get_active_bans(ctx.guild.id)
        if not bans:
            return await ctx.send(embed=EmbedBuilder.info(description="Aucun bannissement enregistré."))
        lines = []
        for b in bans:
            try:
                user = await self.bot.fetch_user(b["user_id"])
                name = str(user)
            except Exception:
                name = f"ID:{b['user_id']}"
            exp = f" (expire: {b['expires_at']})" if b["expires_at"] else ""
            lines.append(f"• **{name}** — {b['reason'] or 'Sans raison'}{exp}")
        embed = EmbedBuilder.info(title=f"Bannissements ({len(bans)})", description="\n".join(lines[:20]))
        await ctx.send(embed=embed)

    # ── mute (timeout) ────────────────────────────────────────────────────
    @commands.hybrid_command(name="mute", description="Muter un membre (timeout)")
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="Membre", reason="Raison")
    async def mute(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Aucune raison"):
        if not self._check_hierarchy(ctx.author, member):
            return await ctx.send(embed=EmbedBuilder.error(description="Hiérarchie insuffisante."), ephemeral=True)
        until = discord.utils.utcnow() + timedelta(days=28)
        await member.timeout(until, reason=f"{ctx.author}: {reason}")
        await self.bot.db.add_mute(ctx.guild.id, member.id, ctx.author.id, reason)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "mute", reason)
        embed = EmbedBuilder.moderation("Mute", member, ctx.author, reason)
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "mute", str(member), "ok")

    # ── tempmute ──────────────────────────────────────────────────────────
    @commands.hybrid_command(name="tempmute", description="Muter temporairement un membre")
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="Membre", duration="Durée (ex: 10m, 1h)", reason="Raison")
    async def tempmute(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = "Aucune raison"):
        td = parse_duration(duration)
        if not td:
            return await ctx.send(embed=EmbedBuilder.error(description="Durée invalide."), ephemeral=True)
        td = min(td, timedelta(days=28))
        until = discord.utils.utcnow() + td
        await member.timeout(until, reason=f"{ctx.author}: {reason}")
        expires = datetime.now(timezone.utc) + td
        await self.bot.db.add_mute(ctx.guild.id, member.id, ctx.author.id, reason, expires)
        await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, "tempmute", reason, duration)
        embed = EmbedBuilder.moderation("Mute temporaire", member, ctx.author, reason, **{"Durée": format_duration(td)})
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, embed)

    # ── unmute ────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="unmute", description="Démuter un membre")
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="Membre")
    async def unmute(self, ctx: commands.Context, member: discord.Member):
        await member.timeout(None, reason=f"Unmuted by {ctx.author}")
        await self.bot.db.deactivate_mute(ctx.guild.id, member.id)
        embed = EmbedBuilder.success(description=f"{member.mention} a été démuté.")
        await ctx.send(embed=embed)
        await _send_log(self.bot, ctx.guild, EmbedBuilder.moderation("Unmute", member, ctx.author))

    # ── unmuteall ─────────────────────────────────────────────────────────
    @commands.hybrid_command(name="unmuteall", description="Démuter tous les membres")
    @commands.has_permissions(moderate_members=True)
    async def unmuteall(self, ctx: commands.Context):
        count = 0
        async with ctx.typing():
            for member in ctx.guild.members:
                if member.is_timed_out():
                    try:
                        await member.timeout(None)
                        count += 1
                    except Exception:
                        pass
        await ctx.send(embed=EmbedBuilder.success(description=f"**{count}** membre(s) démuté(s)."))

    # ── cmute ─────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="cmute", description="Muter un membre dans ce salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(member="Membre", reason="Raison")
    async def cmute(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Aucune raison"):
        overwrite = ctx.channel.overwrites_for(member)
        overwrite.send_messages = False
        await ctx.channel.set_permissions(member, overwrite=overwrite, reason=f"{ctx.author}: {reason}")
        await self.bot.db.add_channel_mute(ctx.guild.id, ctx.channel.id, member.id, ctx.author.id, reason)
        await ctx.send(embed=EmbedBuilder.success(description=f"{member.mention} muté dans ce salon."))

    # ── uncmute ───────────────────────────────────────────────────────────
    @commands.hybrid_command(name="uncmute", description="Démuter un membre dans ce salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(member="Membre")
    async def uncmute(self, ctx: commands.Context, member: discord.Member):
        overwrite = ctx.channel.overwrites_for(member)
        overwrite.send_messages = None
        await ctx.channel.set_permissions(member, overwrite=overwrite)
        await self.bot.db.remove_channel_mute(ctx.guild.id, ctx.channel.id, member.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"{member.mention} démuté dans ce salon."))

    # ── mutelist ──────────────────────────────────────────────────────────
    @commands.hybrid_command(name="mutelist", description="Liste des membres mutés")
    @commands.has_permissions(moderate_members=True)
    async def mutelist(self, ctx: commands.Context):
        muted = [m for m in ctx.guild.members if m.is_timed_out()]
        if not muted:
            return await ctx.send(embed=EmbedBuilder.info(description="Aucun membre muté."))
        lines = [f"• {m.mention} (`{m}`) — expire <t:{int(m.timed_out_until.timestamp())}:R>" for m in muted]
        await ctx.send(embed=EmbedBuilder.info(title=f"Membres mutés ({len(muted)})", description="\n".join(lines[:20])))

    # ── nick ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="nick", description="Changer le pseudo d'un membre")
    @commands.has_permissions(manage_nicknames=True)
    @app_commands.describe(member="Membre", nickname="Nouveau pseudo (vide pour réinitialiser)")
    async def nick(self, ctx: commands.Context, member: discord.Member, *, nickname: str = None):
        old = member.display_name
        await member.edit(nick=nickname)
        if nickname:
            await ctx.send(embed=EmbedBuilder.success(description=f"Pseudo de {member.mention} changé : `{old}` → `{nickname}`"))
        else:
            await ctx.send(embed=EmbedBuilder.success(description=f"Pseudo de {member.mention} réinitialisé."))

    # ── derank ────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="derank", description="Retirer tous les rôles d'un membre")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(member="Membre")
    async def derank(self, ctx: commands.Context, member: discord.Member):
        roles = [r for r in member.roles if r != ctx.guild.default_role and r < ctx.guild.me.top_role]
        if roles:
            await member.remove_roles(*roles, reason=f"Derank by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success(description=f"{len(roles)} rôle(s) retiré(s) de {member.mention}."))
        await _internal_log(self.bot, ctx.guild.id, ctx.author.id, "derank", str(member), f"{len(roles)} roles removed")

    # ── addrole ───────────────────────────────────────────────────────────
    @commands.hybrid_command(name="addrole", description="Ajouter un rôle à un membre")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(member="Membre", role="Rôle")
    async def addrole(self, ctx: commands.Context, member: discord.Member, role: discord.Role):
        if role >= ctx.guild.me.top_role:
            return await ctx.send(embed=EmbedBuilder.error(description="Ce rôle est au-dessus de moi."), ephemeral=True)
        await member.add_roles(role, reason=f"Added by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success(description=f"Rôle {role.mention} ajouté à {member.mention}."))

    # ── delrole ───────────────────────────────────────────────────────────
    @commands.hybrid_command(name="delrole", description="Retirer un rôle d'un membre")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(member="Membre", role="Rôle")
    async def delrole(self, ctx: commands.Context, member: discord.Member, role: discord.Role):
        await member.remove_roles(role, reason=f"Removed by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success(description=f"Rôle {role.mention} retiré de {member.mention}."))

    # ── lock ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="lock", description="Verrouiller un salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Salon (défaut: actuel)", reason="Raison")
    async def lock(self, ctx: commands.Context, channel: discord.TextChannel = None, *, reason: str = "Aucune raison"):
        channel = channel or ctx.channel
        overwrite = channel.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"{ctx.author}: {reason}")
        await ctx.send(embed=EmbedBuilder.success(description=f"🔒 {channel.mention} verrouillé."))

    # ── unlock ────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="unlock", description="Déverrouiller un salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Salon (défaut: actuel)")
    async def unlock(self, ctx: commands.Context, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        overwrite = channel.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=overwrite)
        await ctx.send(embed=EmbedBuilder.success(description=f"🔓 {channel.mention} déverrouillé."))

    # ── hide ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="hide", description="Cacher un salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Salon (défaut: actuel)")
    async def hide(self, ctx: commands.Context, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        overwrite = channel.overwrites_for(ctx.guild.default_role)
        overwrite.view_channel = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=overwrite)
        await ctx.send(embed=EmbedBuilder.success(description=f"👁️ {channel.mention} caché."))

    # ── unhide ────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="unhide", description="Révéler un salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Salon (défaut: actuel)")
    async def unhide(self, ctx: commands.Context, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        overwrite = channel.overwrites_for(ctx.guild.default_role)
        overwrite.view_channel = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=overwrite)
        await ctx.send(embed=EmbedBuilder.success(description=f"👁️ {channel.mention} visible."))

    # ── lockname / unlockname ─────────────────────────────────────────────
    @commands.hybrid_command(name="lockname", description="Verrouiller le nom d'un salon")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Salon")
    async def lockname(self, ctx: commands.Context, channel: discord.abc.GuildChannel = None):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role, manage_channels=False)
        await ctx.send(embed=EmbedBuilder.success(description=f"Nom de {channel.mention} verrouillé."))

    @commands.hybrid_command(name="unlockname", description="Déverrouiller le nom d'un salon")
    @commands.has_permissions(manage_channels=True)
    async def unlockname(self, ctx: commands.Context, channel: discord.abc.GuildChannel = None):
        channel = channel or ctx.channel
        overwrite = channel.overwrites_for(ctx.guild.default_role)
        overwrite.manage_channels = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=overwrite)
        await ctx.send(embed=EmbedBuilder.success(description=f"Nom de {channel.mention} déverrouillé."))

    # ── clear ─────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="clear", description="Supprimer des messages en masse")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(amount="Nombre de messages", member="Filtrer par membre")
    async def clear(self, ctx: commands.Context, amount: int, member: discord.Member = None):
        if amount < 1 or amount > 500:
            return await ctx.send(embed=EmbedBuilder.error(description="Entre 1 et 500 messages."), ephemeral=True)
        if ctx.interaction:
            await ctx.interaction.response.defer(ephemeral=True)

        def check(m):
            if member:
                return m.author == member
            return True

        deleted = await ctx.channel.purge(limit=amount + 1, check=check, bulk=True)
        real = len(deleted) - (1 if not ctx.interaction else 0)
        msg = await ctx.channel.send(embed=EmbedBuilder.success(description=f"🗑️ **{real}** message(s) supprimé(s)."))
        import asyncio
        await asyncio.sleep(5)
        try:
            await msg.delete()
        except Exception:
            pass

    # ── note ──────────────────────────────────────────────────────────────
    @commands.hybrid_command(name="note", description="Ajouter une note sur un membre")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(member="Membre", note="Note")
    async def note(self, ctx: commands.Context, member: discord.Member, *, note: str):
        nid = await self.bot.db.add_note(ctx.guild.id, member.id, ctx.author.id, note)
        notes = await self.bot.db.get_notes(ctx.guild.id, member.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"Note #{nid} ajoutée sur {member.mention}. Total : {len(notes)}."), ephemeral=True)

    # ── notes (voir notes) ────────────────────────────────────────────────
    @commands.hybrid_command(name="notes", description="Voir les notes d'un membre")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(member="Membre")
    async def notes(self, ctx: commands.Context, member: discord.Member):
        notes = await self.bot.db.get_notes(ctx.guild.id, member.id)
        if not notes:
            return await ctx.send(embed=EmbedBuilder.info(description=f"Aucune note pour {member.mention}."), ephemeral=True)
        lines = [f"`#{n['id']}` <t:{int(datetime.fromisoformat(n['created_at']).replace(tzinfo=timezone.utc).timestamp())}:d> — {truncate(n['note'], 80)}" for n in notes]
        await ctx.send(embed=EmbedBuilder.info(title=f"Notes sur {member}", description="\n".join(lines[:15])), ephemeral=True)

    # ── sanctions (historique) ────────────────────────────────────────────
    @commands.hybrid_command(name="sanctions", description="Historique des sanctions d'un membre")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(member="Membre")
    async def sanctions(self, ctx: commands.Context, member: discord.Member):
        sanctions = await self.bot.db.get_sanctions(ctx.guild.id, member.id)
        warns = await self.bot.db.get_warnings(ctx.guild.id, member.id)
        if not sanctions and not warns:
            return await ctx.send(embed=EmbedBuilder.info(description=f"{member.mention} n'a aucune sanction."))
        e = discord.Embed(title=f"Sanctions de {member}", color=0xE74C3C, timestamp=datetime.utcnow())
        e.set_thumbnail(url=member.display_avatar.url)
        e.add_field(name="Avertissements", value=str(len(warns)), inline=True)
        e.add_field(name="Sanctions totales", value=str(len(sanctions)), inline=True)
        last = sanctions[:5]
        if last:
            lines = [f"`{s['type'].upper()}` — {s['reason'] or 'Sans raison'}" for s in last]
            e.add_field(name="Dernières sanctions", value="\n".join(lines), inline=False)
        await ctx.send(embed=e)

    # ── sanction ──────────────────────────────────────────────────────────
    @commands.hybrid_command(name="sanction", description="Appliquer une sanction générique")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(member="Membre", sanction_type="Type (warn/mute/kick/ban)", reason="Raison")
    async def sanction(self, ctx: commands.Context, member: discord.Member, sanction_type: str, *, reason: str = "Aucune raison"):
        st = sanction_type.lower()
        if st == "warn":
            await ctx.invoke(self.warn, member=member, reason=reason)
        elif st == "kick":
            await ctx.invoke(self.kick, member=member, reason=reason)
        elif st == "ban":
            await ctx.invoke(self.ban, member=member, reason=reason)
        elif st == "mute":
            await ctx.invoke(self.mute, member=member, reason=reason)
        else:
            await self.bot.db.add_sanction(ctx.guild.id, member.id, ctx.author.id, st, reason)
            await ctx.send(embed=EmbedBuilder.success(description=f"Sanction `{st}` enregistrée pour {member.mention}."))


async def setup(bot):
    await bot.add_cog(Moderation(bot))
