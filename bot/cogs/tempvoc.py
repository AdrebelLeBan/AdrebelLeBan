import discord
from discord.ext import commands
from discord import app_commands
import logging

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.tempvoc")


class TempVoc(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        guild = member.guild

        # Check if joined a panel channel
        if after.channel:
            panel = await self.bot.db.get_tempvoc_panel(after.channel.id)
            if panel:
                # Check required/forbidden roles
                forbidden_roles = []
                required_roles = []
                import json
                try:
                    forbidden_roles = json.loads(panel["forbidden_roles"] or "[]")
                    required_roles = json.loads(panel["required_roles"] or "[]")
                except Exception:
                    pass
                member_role_ids = [r.id for r in member.roles]
                if any(r in forbidden_roles for r in member_role_ids):
                    await member.move_to(None)
                    return
                if required_roles and not any(r in required_roles for r in member_role_ids):
                    await member.move_to(None)
                    return

                # Create temp VC
                category = guild.get_channel(panel["category_id"]) if panel["category_id"] else after.channel.category
                channel_name = panel["channel_name"].replace("{username}", member.display_name).replace("{user}", str(member))
                try:
                    vc = await guild.create_voice_channel(
                        name=channel_name,
                        category=category,
                        reason=f"TempVoc for {member}",
                    )
                    await vc.set_permissions(member, connect=True, manage_channels=True, move_members=True, mute_members=True, deafen_members=True)
                    await member.move_to(vc)
                    await self.bot.db.create_tempvoc_channel(guild.id, vc.id, member.id, panel["id"])
                except Exception as e:
                    logger.error(f"TempVoc create error: {e}")

        # Check if temp VC is empty → delete
        if before.channel:
            temp = await self.bot.db.get_tempvoc_channel(before.channel.id)
            if temp:
                ch = guild.get_channel(before.channel.id)
                if ch and len(ch.members) == 0:
                    try:
                        await ch.delete(reason="TempVoc: empty channel")
                        await self.bot.db.delete_tempvoc_channel(before.channel.id)
                    except Exception:
                        pass

    @commands.hybrid_group(name="tempvoc", description="Salons vocaux temporaires", invoke_without_command=True)
    @commands.has_permissions(manage_channels=True)
    async def tempvoc(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @tempvoc.command(name="panel", description="Créer un panel de salon vocal temporaire")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(category="Catégorie", name="Nom du canal créateur")
    async def tempvoc_panel(self, ctx: commands.Context, category: discord.CategoryChannel = None, name: str = "➕ Create Channel"):
        cat = category or ctx.channel.category
        try:
            panel_ch = await ctx.guild.create_voice_channel(
                name=name,
                category=cat,
                reason=f"TempVoc panel created by {ctx.author}",
            )
        except Exception as e:
            return await ctx.send(embed=EmbedBuilder.error(f"Failed: {e}"))
        panel_id = await self.bot.db.create_tempvoc_panel(
            ctx.guild.id, panel_ch.id, cat.id if cat else None, "{username}'s Channel"
        )
        await ctx.send(embed=EmbedBuilder.success(f"TempVoc panel created: {panel_ch.mention} (ID: {panel_id})"))

    # VC owner commands
    @commands.hybrid_group(name="vc", description="Gérer votre salon vocal temporaire", invoke_without_command=True)
    async def vc(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    async def _get_owned_vc(self, ctx) -> discord.VoiceChannel:
        member = ctx.author if isinstance(ctx, commands.Context) else ctx.user
        if not member.voice or not member.voice.channel:
            return None
        ch = member.voice.channel
        temp = await self.bot.db.get_tempvoc_channel(ch.id)
        if not temp or temp["owner_id"] != member.id:
            return None
        return ch

    @vc.command(name="rename", description="Renommer votre salon vocal")
    @app_commands.describe(name="Nouveau nom")
    async def vc_rename(self, ctx: commands.Context, *, name: str):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.edit(name=name)
        await ctx.send(embed=EmbedBuilder.success(f"Renamed to `{name}`."))

    @vc.command(name="public", description="Rendre votre salon public")
    async def vc_public(self, ctx: commands.Context):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=True)
        await ctx.send(embed=EmbedBuilder.success("Channel is now public."))

    @vc.command(name="private", description="Rendre votre salon privé")
    async def vc_private(self, ctx: commands.Context):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send(embed=EmbedBuilder.success("Channel is now private."))

    @vc.command(name="limit", description="Définir la limite d'utilisateurs")
    @app_commands.describe(limit="Limite (0 = illimité)")
    async def vc_limit(self, ctx: commands.Context, limit: int):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.edit(user_limit=max(0, min(99, limit)))
        await ctx.send(embed=EmbedBuilder.success(f"User limit set to `{limit}`."))

    @vc.command(name="add", description="Ajouter un utilisateur à votre salon privé")
    @app_commands.describe(user="Utilisateur")
    async def vc_add(self, ctx: commands.Context, user: discord.Member):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.set_permissions(user, connect=True, view_channel=True)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} can now join your channel."))

    @vc.command(name="remove", description="Retirer un utilisateur de votre salon")
    @app_commands.describe(user="Utilisateur")
    async def vc_remove(self, ctx: commands.Context, user: discord.Member):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        await ch.set_permissions(user, connect=False)
        if user.voice and user.voice.channel == ch:
            await user.move_to(None)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} removed from your channel."))

    @vc.command(name="kick", description="Expulser un utilisateur de votre salon")
    @app_commands.describe(user="Utilisateur")
    async def vc_kick(self, ctx: commands.Context, user: discord.Member):
        ch = await self._get_owned_vc(ctx)
        if not ch:
            return await ctx.send(embed=EmbedBuilder.error("You don't own a temp VC."), ephemeral=True)
        if user.voice and user.voice.channel == ch:
            await user.move_to(None)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} was kicked from your channel."))


async def setup(bot):
    await bot.add_cog(TempVoc(bot))
