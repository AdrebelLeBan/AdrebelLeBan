"""Logs complets du serveur (hors logs de modération automatique).

Un salon dédié par catégorie (comme ``🗑️・message-delete``, ``✏️・message-edit``…),
créés automatiquement avec ``/logs setup``. Les anti-spam / anti-insultes /
anti-liens / alertes sont volontairement exclus : ce sont des logs de bots de
modération, gérés par leurs propres modules.
"""
import asyncio
import io
import logging
from typing import Dict, List, Literal, Optional, Set

import discord
from discord import app_commands
from discord.ext import commands

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.logs")

# clé = nom du salon ; valeur = (emoji du salon, description)
CATEGORIES: Dict[str, tuple] = {
    "message-delete": ("🗑️", "Messages supprimés (single + bulk)"),
    "message-edit": ("✏️", "Messages modifiés"),
    "voice-logs": ("🔊", "Activité vocale (join, leave, move, mute, stream…)"),
    "join": ("📥", "Arrivées de membres"),
    "leave": ("🚪", "Départs, expulsions"),
    "members": ("👤", "Pseudo, avatar, timeout, boost"),
    "roles": ("🎭", "Rôles donnés/retirés et modification des rôles"),
    "channels": ("📁", "Création / suppression / modification de salons"),
    "server": ("⚙️", "Paramètres du serveur, emojis, stickers"),
    "bans": ("🔨", "Bannissements et débannissements"),
    "random": ("🎲", "Divers : threads, invitations, webhooks, évènements, pins"),
}
CategoryName = Literal[
    "message-delete", "message-edit", "voice-logs", "join", "leave",
    "members", "roles", "channels", "server", "bans", "random",
]

COLORS = {
    "green": 0x2ECC71,
    "red": 0xE74C3C,
    "orange": 0xE67E22,
    "blue": 0x3498DB,
    "purple": 0x9B59B6,
    "teal": 0x1ABC9C,
    "yellow": 0xF1C40F,
    "grey": 0x95A5A6,
}

CATEGORY_TITLE = "📋・LOGS"


def clip(text: Optional[str], limit: int = 1024) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def ts(dt) -> str:
    if dt is None:
        return "—"
    t = int(dt.timestamp())
    return f"<t:{t}:F> (<t:{t}:R>)"


def user_str(u) -> str:
    return f"{u.mention} (`{u}`)"


def perm_label(name: str) -> str:
    return name.replace("_", " ")


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._channels: Dict[int, Dict[str, int]] = {}
        self._ignored: Dict[int, Set[int]] = {}

    # ── Infra ──────────────────────────────────────────────────────────────
    def e(self, key: str) -> str:
        return self.bot.fev(key)

    async def _load(self, guild_id: int) -> Dict[str, int]:
        if guild_id not in self._channels:
            rows = await self.bot.db.fetchall(
                "SELECT category, channel_id FROM log_channels WHERE guild_id = ?", (guild_id,)
            )
            self._channels[guild_id] = {r["category"]: r["channel_id"] for r in rows}
            rows = await self.bot.db.fetchall(
                "SELECT channel_id FROM log_ignored_channels WHERE guild_id = ?", (guild_id,)
            )
            self._ignored[guild_id] = {r["channel_id"] for r in rows}
        return self._channels[guild_id]

    async def _is_ignored(self, guild_id: int, channel_id: int) -> bool:
        chans = await self._load(guild_id)
        # on n'enregistre jamais les messages des salons de logs eux-mêmes (boucle)
        return channel_id in self._ignored[guild_id] or channel_id in chans.values()

    async def _send(self, guild: discord.Guild, category: str, embed: discord.Embed,
                    file: Optional[discord.File] = None):
        chans = await self._load(guild.id)
        channel_id = chans.get(category)
        if not channel_id:
            return
        channel = guild.get_channel(channel_id)
        if channel is None:
            return
        try:
            await channel.send(embed=embed, file=file) if file else await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning("Envoi log %s impossible (guild %s) : %s", category, guild.id, exc)

    def _embed(self, emoji: str, title: str, color: str, *, user=None,
               description: Optional[str] = None, footer_id=None) -> discord.Embed:
        embed = discord.Embed(
            title=f"{self.e(emoji)} {title}",
            description=description,
            color=COLORS[color],
            timestamp=discord.utils.utcnow(),
        )
        if user is not None:
            embed.set_author(name=user.name, icon_url=user.display_avatar.url)
        fid = footer_id if footer_id is not None else getattr(user, "id", None)
        if fid is not None:
            embed.set_footer(text=f"ID : {fid}")
        return embed

    async def _audit(self, guild: discord.Guild, action: discord.AuditLogAction,
                     target_id: Optional[int] = None, seconds: int = 10):
        """Retrouve l'auteur d'une action via le journal d'audit (best effort)."""
        if not guild.me or not guild.me.guild_permissions.view_audit_log:
            return None
        await asyncio.sleep(1)  # l'entrée d'audit arrive un peu après l'évènement
        try:
            async for entry in guild.audit_logs(limit=10, action=action):
                if (discord.utils.utcnow() - entry.created_at).total_seconds() > seconds:
                    break
                if target_id is None or getattr(entry.target, "id", None) == target_id:
                    return entry
        except (discord.Forbidden, discord.HTTPException):
            pass
        return None

    def _by(self, embed: discord.Embed, entry, label: str = "Par"):
        if entry is not None and entry.user is not None:
            embed.add_field(name=label, value=user_str(entry.user), inline=True)
            if entry.reason:
                embed.add_field(name="Raison", value=clip(entry.reason), inline=False)

    # ── Configuration ──────────────────────────────────────────────────────
    @commands.hybrid_group(name="logs", description="Configurer les logs du serveur", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def logs_group(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @logs_group.command(name="setup", description="Créer automatiquement la catégorie et les salons de logs")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def logs_setup(self, ctx: commands.Context):
        await ctx.defer()
        guild = ctx.guild
        chans = await self._load(guild.id)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, embed_links=True, attach_files=True,
                read_message_history=True,
            ),
        }
        category = discord.utils.get(guild.categories, name=CATEGORY_TITLE)
        if category is None:
            category = await guild.create_category(CATEGORY_TITLE, overwrites=overwrites,
                                                   reason="Setup des logs")
        created: List[str] = []
        for name, (emoji, desc) in CATEGORIES.items():
            existing = guild.get_channel(chans.get(name, 0))
            if existing is not None:
                continue
            channel = await guild.create_text_channel(
                f"{emoji}・{name}", category=category, topic=desc, reason="Setup des logs"
            )
            await self._set_channel(guild.id, name, channel.id)
            created.append(channel.mention)
        desc = "Salons créés :\n" + "\n".join(created) if created else "Tout est déjà configuré."
        await ctx.send(embed=EmbedBuilder.success("Logs configurés", desc))

    async def _set_channel(self, guild_id: int, category: str, channel_id: int):
        await self.bot.db.execute(
            "INSERT INTO log_channels (guild_id, category, channel_id) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, category) DO UPDATE SET channel_id = excluded.channel_id",
            (guild_id, category, channel_id),
        )
        self._channels.pop(guild_id, None)

    @logs_group.command(name="set", description="Définir le salon d'une catégorie de logs")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(category="Catégorie de logs", channel="Salon")
    async def logs_set(self, ctx: commands.Context, category: CategoryName, channel: discord.TextChannel):
        await self._set_channel(ctx.guild.id, category, channel.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"`{category}` → {channel.mention}"))

    @logs_group.command(name="disable", description="Désactiver une catégorie de logs")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(category="Catégorie de logs")
    async def logs_disable(self, ctx: commands.Context, category: CategoryName):
        await self.bot.db.execute(
            "DELETE FROM log_channels WHERE guild_id = ? AND category = ?", (ctx.guild.id, category)
        )
        self._channels.pop(ctx.guild.id, None)
        await ctx.send(embed=EmbedBuilder.success(description=f"Catégorie `{category}` désactivée."))

    @logs_group.command(name="status", description="Voir la configuration des logs")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def logs_status(self, ctx: commands.Context):
        chans = await self._load(ctx.guild.id)
        lines = []
        for name, (emoji, desc) in CATEGORIES.items():
            ch = ctx.guild.get_channel(chans.get(name, 0))
            state = ch.mention if ch else f"{self.e('cross')} non configuré"
            lines.append(f"{emoji} **{name}** — {state}")
        ignored = [f"<#{c}>" for c in self._ignored[ctx.guild.id]]
        embed = EmbedBuilder.info("Configuration des logs", "\n".join(lines))
        if ignored:
            embed.add_field(name="Salons ignorés", value=clip(", ".join(ignored)), inline=False)
        await ctx.send(embed=embed)

    @logs_group.command(name="ignore", description="Ignorer / ré-écouter les messages d'un salon")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon à (ne plus) ignorer")
    async def logs_ignore(self, ctx: commands.Context, channel: discord.TextChannel):
        await self._load(ctx.guild.id)
        if channel.id in self._ignored[ctx.guild.id]:
            await self.bot.db.execute(
                "DELETE FROM log_ignored_channels WHERE guild_id = ? AND channel_id = ?",
                (ctx.guild.id, channel.id))
            self._ignored[ctx.guild.id].discard(channel.id)
            msg = f"{channel.mention} n'est plus ignoré."
        else:
            await self.bot.db.execute(
                "INSERT OR IGNORE INTO log_ignored_channels (guild_id, channel_id) VALUES (?, ?)",
                (ctx.guild.id, channel.id))
            self._ignored[ctx.guild.id].add(channel.id)
            msg = f"{channel.mention} est maintenant ignoré (messages supprimés/modifiés)."
        await ctx.send(embed=EmbedBuilder.success(description=msg))

    @logs_group.command(name="default", description="Salon des sanctions de modération (warn, ban, kick…)")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon (vide = désactiver)")
    async def logs_default(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        await self.bot.db.update_guild(ctx.guild.id, logs_channel=channel.id if channel else None)
        msg = f"Salon des sanctions : {channel.mention}" if channel else "Salon des sanctions désactivé."
        await ctx.send(embed=EmbedBuilder.success(description=msg))

    @commands.hybrid_group(name="internallogs", description="Configurer les logs internes", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def internallogs_group(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @internallogs_group.command(name="set", description="Définir le salon de logs internes")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon")
    async def internallogs_set(self, ctx: commands.Context, channel: discord.TextChannel):
        await self.bot.db.update_guild(ctx.guild.id, internal_logs_channel=channel.id)
        await ctx.send(embed=EmbedBuilder.success(description=f"Logs internes : {channel.mention}"))

    # ── Messages ───────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        if await self._is_ignored(message.guild.id, message.channel.id):
            return
        embed = self._embed("delete", "Message supprimé", "orange", user=message.author,
                            description=clip(message.content, 4000) or "*(aucun texte)*")
        embed.add_field(name="Auteur", value=user_str(message.author), inline=True)
        embed.add_field(name="Salon", value=message.channel.mention, inline=True)
        embed.add_field(name="Envoyé", value=f"<t:{int(message.created_at.timestamp())}:R>", inline=True)
        if message.attachments:
            files = "\n".join(f"{self.e('download')} [{a.filename}]({a.url})" for a in message.attachments)
            embed.add_field(name="Pièces jointes", value=clip(files), inline=False)
            first = message.attachments[0]
            if (first.content_type or "").startswith("image/"):
                embed.set_image(url=first.url)
        if message.stickers:
            embed.add_field(name="Stickers", value=", ".join(s.name for s in message.stickers), inline=False)
        if message.reference and message.reference.message_id:
            embed.add_field(name="Réponse à", value=f"[message]({message.reference.jump_url})", inline=True)
        embed.set_footer(text=f"Auteur : {message.author.id} • Message : {message.id}")
        entry = await self._audit(message.guild, discord.AuditLogAction.message_delete, message.author.id)
        if entry is not None and getattr(entry.extra, "channel", None) is not None \
                and entry.extra.channel.id == message.channel.id:
            self._by(embed, entry, "Supprimé par (probable)")
        await self._send(message.guild, "message-delete", embed)

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if payload.cached_message is not None or payload.guild_id is None:
            return  # déjà géré par on_message_delete
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None or await self._is_ignored(guild.id, payload.channel_id):
            return
        embed = self._embed("delete", "Message supprimé (non en cache)", "orange",
                            description="Le contenu n'est plus disponible (message trop ancien ou envoyé avant le démarrage du bot).",
                            footer_id=payload.message_id)
        embed.add_field(name="Salon", value=f"<#{payload.channel_id}>", inline=True)
        embed.add_field(name="Message", value=f"`{payload.message_id}`", inline=True)
        await self._send(guild, "message-delete", embed)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None or await self._is_ignored(guild.id, payload.channel_id):
            return
        embed = self._embed("delete", "Suppression en masse", "red",
                            footer_id=payload.channel_id)
        embed.add_field(name="Salon", value=f"<#{payload.channel_id}>", inline=True)
        embed.add_field(name="Messages supprimés", value=str(len(payload.message_ids)), inline=True)
        embed.add_field(name="Récupérés du cache", value=str(len(payload.cached_messages)), inline=True)
        lines = []
        for m in sorted(payload.cached_messages, key=lambda x: x.created_at):
            content = m.content or ""
            if m.attachments:
                content += " " + " ".join(a.url for a in m.attachments)
            lines.append(f"[{m.created_at:%Y-%m-%d %H:%M:%S}] {m.author} ({m.author.id}): {content}")
        file = None
        if lines:
            file = discord.File(io.BytesIO("\n".join(lines).encode("utf-8")), filename="messages.txt")
        await self._send(guild, "message-delete", embed, file=file)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not before.guild or before.author.bot or before.content == after.content:
            return
        if await self._is_ignored(before.guild.id, before.channel.id):
            return
        embed = self._embed("edit", "Message modifié", "blue", user=before.author,
                            description=f"[Aller au message]({after.jump_url})")
        embed.add_field(name="Auteur", value=user_str(before.author), inline=True)
        embed.add_field(name="Salon", value=before.channel.mention, inline=True)
        embed.add_field(name="Avant", value=clip(before.content) or "*vide*", inline=False)
        embed.add_field(name="Après", value=clip(after.content) or "*vide*", inline=False)
        embed.set_footer(text=f"Auteur : {before.author.id} • Message : {before.id}")
        await self._send(before.guild, "message-edit", embed)

    # ── Vocal ──────────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState,
                                    after: discord.VoiceState):
        lines: List[tuple] = []  # (emoji, color, texte)
        if before.channel != after.channel:
            if before.channel and after.channel:
                lines.append(("refresh", "blue", f"{member.mention} déplacé : {before.channel.mention} → {after.channel.mention}"))
            elif after.channel:
                lines.append(("download", "green", f"{member.mention} a rejoint {after.channel.mention}"))
            else:
                lines.append(("upload", "red", f"{member.mention} a quitté {before.channel.mention}"))
        channel = after.channel or before.channel
        if channel is not None:
            checks = [
                ("mute", "🔇 mis en muet par le serveur", "🔊 démuté par le serveur"),
                ("deaf", "🔕 rendu sourd par le serveur", "🔔 plus sourd (serveur)"),
                ("self_mute", "🎙️ s'est mis en muet", "🎙️ a réactivé son micro"),
                ("self_deaf", "🎧 s'est mis en sourdine", "🎧 a réactivé le son"),
                ("self_stream", "📺 a lancé un partage d'écran", "📺 a arrêté son partage d'écran"),
                ("self_video", "📷 a activé sa caméra", "📷 a coupé sa caméra"),
                ("suppress", "🔇 est passé auditeur (stage)", "🎤 peut parler (stage)"),
            ]
            for attr, on_text, off_text in checks:
                b, a = getattr(before, attr), getattr(after, attr)
                if b != a:
                    lines.append(("bell", "teal", f"{member.mention} {on_text if a else off_text} dans {channel.mention}"))
        for emoji, color, text in lines:
            embed = self._embed(emoji, "Vocal", color, user=member, description=text)
            await self._send(member.guild, "voice-logs", embed)

    @commands.Cog.listener()
    async def on_stage_instance_create(self, stage: discord.StageInstance):
        embed = self._embed("star", "Stage démarré", "green", description=f"**{stage.topic}** dans {stage.channel.mention}",
                            footer_id=stage.id)
        await self._send(stage.guild, "voice-logs", embed)

    @commands.Cog.listener()
    async def on_stage_instance_delete(self, stage: discord.StageInstance):
        embed = self._embed("star", "Stage terminé", "red", description=f"**{stage.topic}** dans {stage.channel.mention}",
                            footer_id=stage.id)
        await self._send(stage.guild, "voice-logs", embed)

    # ── Arrivées / départs ─────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        age = (discord.utils.utcnow() - member.created_at).days
        title = "Bot ajouté" if member.bot else "Membre rejoint"
        embed = self._embed("bot" if member.bot else "download", title, "green", user=member,
                            description=f"{member.mention} (`{member}`)")
        embed.add_field(name="Compte créé", value=ts(member.created_at), inline=False)
        embed.add_field(name="Membres", value=str(member.guild.member_count), inline=True)
        if age < 7 and not member.bot:
            embed.add_field(name="Attention", value=f"{self.e('important')} Compte de {age} jour(s)", inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        await self._send(member.guild, "join", embed)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        guild = member.guild
        title, color, entry = "Membre parti", "red", None
        kick = await self._audit(guild, discord.AuditLogAction.kick, member.id)
        if kick is not None:
            title, entry = "Membre expulsé", kick
        elif await self._audit(guild, discord.AuditLogAction.ban, member.id, seconds=5):
            title = "Membre parti (banni)"
        embed = self._embed("upload", title, color, user=member,
                            description=f"{member.mention} (`{member}`)")
        embed.add_field(name="Avait rejoint", value=ts(member.joined_at), inline=False)
        roles = [r.mention for r in reversed(member.roles) if r != guild.default_role]
        if roles:
            embed.add_field(name="Rôles", value=clip(", ".join(roles)), inline=False)
        embed.add_field(name="Membres", value=str(guild.member_count), inline=True)
        self._by(embed, entry, "Expulsé par")
        embed.set_thumbnail(url=member.display_avatar.url)
        await self._send(guild, "leave", embed)

    # ── Membres ────────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        guild = after.guild
        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles]
            removed = [r for r in before.roles if r not in after.roles]
            if added or removed:
                embed = self._embed("crown", "Rôles du membre modifiés", "purple", user=after,
                                    description=user_str(after))
                if added:
                    embed.add_field(name=f"{self.e('check')} Ajoutés", value=clip(", ".join(r.mention for r in added)), inline=True)
                if removed:
                    embed.add_field(name=f"{self.e('cross')} Retirés", value=clip(", ".join(r.mention for r in removed)), inline=True)
                entry = await self._audit(guild, discord.AuditLogAction.member_role_update, after.id)
                self._by(embed, entry)
                await self._send(guild, "roles", embed)

        if before.nick != after.nick:
            embed = self._embed("edit", "Pseudo modifié", "teal", user=after, description=user_str(after))
            embed.add_field(name="Avant", value=before.nick or f"*{before.name}*", inline=True)
            embed.add_field(name="Après", value=after.nick or f"*{after.name}*", inline=True)
            entry = await self._audit(guild, discord.AuditLogAction.member_update, after.id)
            if entry is not None and entry.user.id != after.id:
                self._by(embed, entry)
            await self._send(guild, "members", embed)

        if before.timed_out_until != after.timed_out_until:
            if after.timed_out_until:
                embed = self._embed("shield", "Membre mis en timeout", "red", user=after, description=user_str(after))
                embed.add_field(name="Jusqu'à", value=ts(after.timed_out_until), inline=False)
            else:
                embed = self._embed("check", "Timeout retiré", "green", user=after, description=user_str(after))
            entry = await self._audit(guild, discord.AuditLogAction.member_update, after.id)
            self._by(embed, entry)
            await self._send(guild, "members", embed)

        if before.premium_since != after.premium_since:
            if after.premium_since:
                embed = self._embed("booster", "Nouveau boost", "purple", user=after, description=f"{after.mention} booste le serveur !")
            else:
                embed = self._embed("booster", "Boost retiré", "grey", user=after, description=f"{after.mention} ne booste plus le serveur.")
            await self._send(guild, "members", embed)

        if before.guild_avatar != after.guild_avatar:
            embed = self._embed("user", "Avatar de serveur modifié", "teal", user=after, description=user_str(after))
            embed.set_thumbnail(url=after.display_avatar.url)
            await self._send(guild, "members", embed)

    @commands.Cog.listener()
    async def on_user_update(self, before: discord.User, after: discord.User):
        changes = []
        if before.name != after.name:
            changes.append(("Nom d'utilisateur", before.name, after.name))
        if before.global_name != after.global_name:
            changes.append(("Nom d'affichage", before.global_name or "—", after.global_name or "—"))
        avatar_changed = before.avatar != after.avatar
        if not changes and not avatar_changed:
            return
        for guild in self.bot.guilds:
            if guild.get_member(after.id) is None:
                continue
            embed = self._embed("user", "Profil modifié", "teal", user=after, description=user_str(after))
            for label, old, new in changes:
                embed.add_field(name=label, value=f"{clip(old, 200)} → {clip(new, 200)}", inline=False)
            if avatar_changed:
                embed.add_field(name="Avatar", value="Photo de profil modifiée", inline=False)
                embed.set_thumbnail(url=after.display_avatar.url)
            await self._send(guild, "members", embed)

    # ── Bans ───────────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        embed = self._embed("ban", "Membre banni", "red", user=user, description=user_str(user))
        entry = await self._audit(guild, discord.AuditLogAction.ban, user.id)
        self._by(embed, entry, "Banni par")
        embed.set_thumbnail(url=user.display_avatar.url)
        await self._send(guild, "bans", embed)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        embed = self._embed("check", "Membre débanni", "green", user=user, description=user_str(user))
        entry = await self._audit(guild, discord.AuditLogAction.unban, user.id)
        self._by(embed, entry, "Débanni par")
        await self._send(guild, "bans", embed)

    # ── Rôles ──────────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        embed = self._embed("star", "Rôle créé", "green", description=f"{role.mention} (`{role.name}`)",
                            footer_id=role.id)
        self._by(embed, await self._audit(role.guild, discord.AuditLogAction.role_create, role.id), "Créé par")
        await self._send(role.guild, "roles", embed)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        embed = self._embed("delete", "Rôle supprimé", "red", description=f"`{role.name}`", footer_id=role.id)
        embed.add_field(name="Couleur", value=str(role.color), inline=True)
        embed.add_field(name="Membres", value=str(len(role.members)), inline=True)
        self._by(embed, await self._audit(role.guild, discord.AuditLogAction.role_delete, role.id), "Supprimé par")
        await self._send(role.guild, "roles", embed)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role):
        embed = self._embed("edit", "Rôle modifié", "purple", description=after.mention, footer_id=after.id)
        changed = False
        if before.name != after.name:
            embed.add_field(name="Nom", value=f"`{before.name}` → `{after.name}`", inline=False); changed = True
        if before.color != after.color:
            embed.add_field(name="Couleur", value=f"{before.color} → {after.color}", inline=True); changed = True
        if before.hoist != after.hoist:
            embed.add_field(name="Affiché séparément", value=f"{before.hoist} → {after.hoist}", inline=True); changed = True
        if before.mentionable != after.mentionable:
            embed.add_field(name="Mentionnable", value=f"{before.mentionable} → {after.mentionable}", inline=True); changed = True
        if before.permissions != after.permissions:
            gained = [perm_label(n) for n, v in after.permissions if v and not getattr(before.permissions, n)]
            lost = [perm_label(n) for n, v in after.permissions if not v and getattr(before.permissions, n)]
            if gained:
                embed.add_field(name=f"{self.e('check')} Permissions ajoutées", value=clip(", ".join(gained)), inline=False)
            if lost:
                embed.add_field(name=f"{self.e('cross')} Permissions retirées", value=clip(", ".join(lost)), inline=False)
            changed = True
        if not changed:
            return  # position seule : trop bruyant
        self._by(embed, await self._audit(after.guild, discord.AuditLogAction.role_update, after.id))
        await self._send(after.guild, "roles", embed)

    # ── Salons ─────────────────────────────────────────────────────────────
    @staticmethod
    def _ch_type(channel) -> str:
        return channel.type.name.replace("_", " ")

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        embed = self._embed("channel", "Salon créé", "green",
                            description=f"{channel.mention} (`{channel.name}`)", footer_id=channel.id)
        embed.add_field(name="Type", value=self._ch_type(channel), inline=True)
        if channel.category:
            embed.add_field(name="Catégorie", value=channel.category.name, inline=True)
        self._by(embed, await self._audit(channel.guild, discord.AuditLogAction.channel_create, channel.id), "Créé par")
        await self._send(channel.guild, "channels", embed)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        embed = self._embed("delete", "Salon supprimé", "red", description=f"`{channel.name}`", footer_id=channel.id)
        embed.add_field(name="Type", value=self._ch_type(channel), inline=True)
        if channel.category:
            embed.add_field(name="Catégorie", value=channel.category.name, inline=True)
        self._by(embed, await self._audit(channel.guild, discord.AuditLogAction.channel_delete, channel.id), "Supprimé par")
        await self._send(channel.guild, "channels", embed)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
        embed = self._embed("edit", "Salon modifié", "blue", description=after.mention, footer_id=after.id)
        changed = False

        def diff(label: str, old, new, inline: bool = True):
            nonlocal changed
            if old != new:
                embed.add_field(name=label, value=f"{clip(str(old), 400)} → {clip(str(new), 400)}", inline=inline)
                changed = True

        diff("Nom", before.name, after.name)
        if before.category != after.category:
            diff("Catégorie", before.category.name if before.category else "—",
                 after.category.name if after.category else "—")
        for attr, label in (("topic", "Sujet"), ("nsfw", "NSFW"), ("slowmode_delay", "Slowmode (s)"),
                            ("bitrate", "Bitrate"), ("user_limit", "Limite d'utilisateurs"),
                            ("rtc_region", "Région")):
            if hasattr(before, attr):
                diff(label, getattr(before, attr) or "—", getattr(after, attr) or "—")
        if before.overwrites != after.overwrites:
            b, a = before.overwrites, after.overwrites
            added = [t.mention for t in a if t not in b]
            removed = [t.mention for t in b if t not in a]
            edited = [t.mention for t in a if t in b and a[t] != b[t]]
            parts = []
            if added: parts.append(f"{self.e('check')} Ajoutés : {', '.join(added)}")
            if removed: parts.append(f"{self.e('cross')} Retirés : {', '.join(removed)}")
            if edited: parts.append(f"{self.e('edit')} Modifiés : {', '.join(edited)}")
            embed.add_field(name="Permissions du salon", value=clip("\n".join(parts)) or "Modifiées", inline=False)
            changed = True
        if not changed:
            return  # position seule
        self._by(embed, await self._audit(after.guild, discord.AuditLogAction.channel_update, after.id))
        await self._send(after.guild, "channels", embed)

    # ── Serveur ────────────────────────────────────────────────────────────
    GUILD_FIELDS = (
        ("name", "Nom"), ("description", "Description"), ("owner", "Propriétaire"),
        ("verification_level", "Niveau de vérification"), ("explicit_content_filter", "Filtre de contenu"),
        ("default_notifications", "Notifications par défaut"), ("afk_channel", "Salon AFK"),
        ("afk_timeout", "Délai AFK (s)"), ("system_channel", "Salon système"),
        ("rules_channel", "Salon des règles"), ("preferred_locale", "Langue"),
        ("mfa_level", "2FA modérateurs"), ("premium_tier", "Niveau de boost"),
    )

    @staticmethod
    def _fmt(value) -> str:
        if value is None:
            return "—"
        if isinstance(value, (str, int)):
            return str(value)
        return getattr(value, "mention", None) or getattr(value, "name", None) or str(value)

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        embed = self._embed("shield", "Serveur modifié", "yellow", footer_id=after.id)
        changed = False
        for attr, label in self.GUILD_FIELDS:
            old, new = getattr(before, attr, None), getattr(after, attr, None)
            if old != new:
                embed.add_field(name=label, value=f"{clip(self._fmt(old), 400)} → {clip(self._fmt(new), 400)}", inline=False)
                changed = True
        for attr, label in (("icon", "Icône"), ("banner", "Bannière"), ("splash", "Splash d'invitation")):
            if getattr(before, attr) != getattr(after, attr):
                embed.add_field(name=label, value="Modifiée", inline=True)
                changed = True
                if attr == "icon" and after.icon:
                    embed.set_thumbnail(url=after.icon.url)
        if not changed:
            return
        self._by(embed, await self._audit(after, discord.AuditLogAction.guild_update, after.id))
        await self._send(after, "server", embed)

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before, after):
        b = {e.id: e for e in before}
        a = {e.id: e for e in after}
        lines = [f"{self.e('check')} {a[i]} `:{a[i].name}:`" for i in a if i not in b]
        lines += [f"{self.e('delete')} `:{b[i].name}:`" for i in b if i not in a]
        lines += [f"{self.e('edit')} {a[i]} `:{b[i].name}:` → `:{a[i].name}:`" for i in a if i in b and a[i].name != b[i].name]
        if lines:
            embed = self._embed("star", "Emojis du serveur modifiés", "yellow", description=clip("\n".join(lines), 4000))
            await self._send(guild, "server", embed)

    @commands.Cog.listener()
    async def on_guild_stickers_update(self, guild: discord.Guild, before, after):
        b = {s.id: s for s in before}
        a = {s.id: s for s in after}
        lines = [f"{self.e('check')} **{a[i].name}**" for i in a if i not in b]
        lines += [f"{self.e('delete')} **{b[i].name}**" for i in b if i not in a]
        lines += [f"{self.e('edit')} **{b[i].name}** → **{a[i].name}**" for i in a if i in b and a[i].name != b[i].name]
        if lines:
            embed = self._embed("star", "Stickers du serveur modifiés", "yellow", description=clip("\n".join(lines), 4000))
            await self._send(guild, "server", embed)

    # ── Divers (#random) ───────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if invite.guild is None:
            return
        guild = self.bot.get_guild(invite.guild.id)
        if guild is None:
            return
        embed = self._embed("link", "Invitation créée", "green", user=invite.inviter,
                            description=f"`{invite.code}` → {invite.channel.mention if invite.channel else '—'}",
                            footer_id=invite.inviter.id if invite.inviter else None)
        embed.add_field(name="Durée", value=f"{invite.max_age // 3600}h" if invite.max_age else "Illimitée", inline=True)
        embed.add_field(name="Utilisations max", value=str(invite.max_uses or "∞"), inline=True)
        if invite.inviter:
            embed.add_field(name="Créée par", value=user_str(invite.inviter), inline=True)
        await self._send(guild, "random", embed)

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite):
        if invite.guild is None:
            return
        guild = self.bot.get_guild(invite.guild.id)
        if guild is None:
            return
        embed = self._embed("link", "Invitation supprimée", "red", description=f"`{invite.code}`",
                            footer_id=invite.code)
        await self._send(guild, "random", embed)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        embed = self._embed("ticket", "Thread créé", "green",
                            description=f"{thread.mention} dans {thread.parent.mention if thread.parent else '—'}",
                            footer_id=thread.id)
        if thread.owner_id:
            embed.add_field(name="Créé par", value=f"<@{thread.owner_id}>", inline=True)
        await self._send(thread.guild, "random", embed)

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread):
        embed = self._embed("delete", "Thread supprimé", "red", description=f"`{thread.name}`", footer_id=thread.id)
        await self._send(thread.guild, "random", embed)

    @commands.Cog.listener()
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread):
        embed = self._embed("edit", "Thread modifié", "blue", description=after.mention, footer_id=after.id)
        changed = False
        for attr, label in (("name", "Nom"), ("archived", "Archivé"), ("locked", "Verrouillé"),
                            ("slowmode_delay", "Slowmode (s)")):
            if getattr(before, attr) != getattr(after, attr):
                embed.add_field(name=label, value=f"{getattr(before, attr)} → {getattr(after, attr)}", inline=True)
                changed = True
        if changed:
            await self._send(after.guild, "random", embed)

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel):
        embed = self._embed("bug", "Webhooks modifiés", "yellow", description=f"Dans {channel.mention}",
                            footer_id=channel.id)
        for action in (discord.AuditLogAction.webhook_create, discord.AuditLogAction.webhook_update,
                       discord.AuditLogAction.webhook_delete):
            entry = await self._audit(channel.guild, action)
            if entry is not None:
                embed.add_field(name="Action", value=action.name.replace("_", " "), inline=True)
                self._by(embed, entry)
                break
        await self._send(channel.guild, "random", embed)

    @commands.Cog.listener()
    async def on_guild_channel_pins_update(self, channel, last_pin):
        guild = getattr(channel, "guild", None)
        if guild is None:
            return
        embed = self._embed("pinned", "Messages épinglés modifiés", "yellow", description=f"Dans {channel.mention}",
                            footer_id=channel.id)
        await self._send(guild, "random", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event: discord.ScheduledEvent):
        embed = self._embed("calendar", "Évènement créé", "green", description=f"**{event.name}**", footer_id=event.id)
        embed.add_field(name="Début", value=ts(event.start_time), inline=False)
        if event.creator:
            embed.add_field(name="Créé par", value=user_str(event.creator), inline=True)
        await self._send(event.guild, "random", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event: discord.ScheduledEvent):
        embed = self._embed("calendar", "Évènement supprimé", "red", description=f"**{event.name}**", footer_id=event.id)
        await self._send(event.guild, "random", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_update(self, before: discord.ScheduledEvent, after: discord.ScheduledEvent):
        embed = self._embed("calendar", "Évènement modifié", "blue", description=f"**{after.name}**", footer_id=after.id)
        changed = False
        for attr, label in (("name", "Nom"), ("description", "Description"), ("start_time", "Début"), ("status", "Statut")):
            if getattr(before, attr) != getattr(after, attr):
                embed.add_field(name=label, value=f"{clip(str(getattr(before, attr)), 400)} → {clip(str(getattr(after, attr)), 400)}", inline=False)
                changed = True
        if changed:
            await self._send(after.guild, "random", embed)


async def setup(bot):
    await bot.add_cog(Logs(bot))
