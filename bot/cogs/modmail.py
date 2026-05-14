import discord
from discord.ext import commands
from discord import app_commands
import logging
from datetime import datetime

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.modmail")


class Modmail(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # Only handle DMs
        if message.guild or message.author.bot:
            return
        if not message.content and not message.attachments:
            return
        user = message.author
        # Find guilds where modmail is configured
        guild_rows = await self.bot.db.fetchall(
            "SELECT * FROM guilds WHERE modmail_channel IS NOT NULL"
        )
        if not guild_rows:
            return
        if len(guild_rows) > 1:
            # Ask user which server
            guild_list = []
            for row in guild_rows:
                guild = self.bot.get_guild(row["guild_id"])
                if guild and guild.get_member(user.id):
                    guild_list.append(guild)
            if not guild_list:
                return
            if len(guild_list) == 1:
                await self._handle_modmail(user, guild_list[0], message)
            else:
                names = "\n".join(f"`{i+1}.` {g.name}" for i, g in enumerate(guild_list))
                embed = discord.Embed(
                    title="Modmail — Select Server",
                    description=f"You are in multiple servers with modmail. Reply with the number:\n{names}",
                    color=discord.Color.blue(),
                )
                await user.send(embed=embed)
        else:
            row = guild_rows[0]
            guild = self.bot.get_guild(row["guild_id"])
            if guild:
                await self._handle_modmail(user, guild, message)

    async def _handle_modmail(self, user: discord.User, guild: discord.Guild, message: discord.Message):
        # Check blacklist
        if await self.bot.db.is_modmail_blacklisted(guild.id, user.id):
            return
        guild_data = await self.bot.db.get_guild(guild.id)
        if not guild_data or not guild_data["modmail_channel"]:
            return
        inbox_channel = guild.get_channel(guild_data["modmail_channel"])
        if not inbox_channel:
            return
        # Check existing open modmail
        existing = await self.bot.db.get_open_modmail(guild.id, user.id)
        if existing:
            thread_id = existing["thread_id"]
            thread = guild.get_thread(thread_id)
            if not thread:
                try:
                    thread = await guild.fetch_channel(thread_id)
                except Exception:
                    thread = None
            if thread:
                embed = discord.Embed(
                    description=message.content or "",
                    color=discord.Color.blue(),
                    timestamp=datetime.utcnow(),
                )
                embed.set_author(name=str(user), icon_url=user.display_avatar.url)
                for att in message.attachments:
                    embed.add_field(name="Attachment", value=att.url, inline=False)
                await thread.send(embed=embed)
                await message.add_reaction("📬")
                return
        # Create new thread
        try:
            thread = await inbox_channel.create_thread(
                name=f"📬 {user} (ID: {user.id})",
                type=discord.ChannelType.private_thread,
                auto_archive_duration=1440,
                reason=f"Modmail from {user}",
            )
        except Exception:
            try:
                thread = await inbox_channel.create_thread(
                    name=f"modmail-{user.id}",
                    message=discord.Object(id=inbox_channel.last_message_id or inbox_channel.id),
                )
            except Exception as e:
                logger.error(f"Failed to create modmail thread: {e}")
                return
        modmail_id = await self.bot.db.create_modmail(guild.id, user.id, thread.id)
        header = discord.Embed(
            title=f"New Modmail: {user}",
            description=f"**User:** {user.mention} (`{user.id}`)\n**Server:** {guild.name}\n\nReply in this thread to respond to the user.",
            color=discord.Color.blue(),
            timestamp=datetime.utcnow(),
        )
        header.set_thumbnail(url=user.display_avatar.url)
        await thread.send(embed=header)
        msg_embed = discord.Embed(
            description=message.content or "",
            color=discord.Color.green(),
            timestamp=datetime.utcnow(),
        )
        msg_embed.set_author(name=str(user), icon_url=user.display_avatar.url)
        for att in message.attachments:
            msg_embed.add_field(name="Attachment", value=att.url, inline=False)
        await thread.send(embed=msg_embed)
        # DM confirmation
        confirm = discord.Embed(
            title="📬 Message Sent",
            description=f"Your message has been sent to **{guild.name}** support team. We'll get back to you soon!",
            color=discord.Color.green(),
        )
        try:
            await user.send(embed=confirm)
            await message.add_reaction("📬")
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_message_without_command(self, message: discord.Message):
        # Forward staff replies from modmail thread to user
        if not message.guild or message.author.bot:
            return
        if not isinstance(message.channel, discord.Thread):
            return
        parent = message.channel.parent
        if not parent:
            return
        guild_data = await self.bot.db.get_guild(message.guild.id)
        if not guild_data or guild_data["modmail_channel"] != parent.id:
            return
        # Find the modmail entry for this thread
        mm = await self.bot.db.fetchone(
            "SELECT * FROM modmail WHERE thread_id = ? AND status = 'open'", (message.channel.id,)
        )
        if not mm:
            return
        user = self.bot.get_user(mm["user_id"])
        if not user:
            try:
                user = await self.bot.fetch_user(mm["user_id"])
            except Exception:
                return
        embed = discord.Embed(
            description=message.content or "",
            color=discord.Color.orange(),
            timestamp=datetime.utcnow(),
        )
        embed.set_author(name=f"Staff: {message.author}", icon_url=message.author.display_avatar.url)
        embed.set_footer(text=f"From: {message.guild.name}")
        try:
            await user.send(embed=embed)
            await message.add_reaction("✅")
        except Exception:
            await message.add_reaction("❌")

    @commands.hybrid_group(name="modmail", description="Gérer le modmail", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def modmail(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @modmail.command(name="setup", description="Configurer le salon modmail")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Salon de réception des modmails")
    async def modmail_setup(self, ctx: commands.Context, channel: discord.TextChannel):
        await self.bot.db.update_guild(ctx.guild.id, modmail_channel=channel.id)
        await ctx.send(embed=EmbedBuilder.success(f"Modmail inbox set to {channel.mention}."))

    @modmail.command(name="disable", description="Désactiver le modmail")
    @commands.has_permissions(manage_guild=True)
    async def modmail_disable(self, ctx: commands.Context):
        await self.bot.db.update_guild(ctx.guild.id, modmail_channel=None)
        await ctx.send(embed=EmbedBuilder.success("Modmail disabled."))

    @modmail.command(name="close", description="Fermer un modmail")
    @commands.has_permissions(manage_messages=True)
    async def modmail_close(self, ctx: commands.Context):
        if not isinstance(ctx.channel, discord.Thread):
            return await ctx.send(embed=EmbedBuilder.error("This must be used in a modmail thread."), ephemeral=True)
        mm = await self.bot.db.fetchone(
            "SELECT * FROM modmail WHERE thread_id = ? AND status = 'open'", (ctx.channel.id,)
        )
        if not mm:
            return await ctx.send(embed=EmbedBuilder.error("No open modmail found for this thread."), ephemeral=True)
        await self.bot.db.close_modmail(mm["id"])
        user = self.bot.get_user(mm["user_id"])
        if user:
            close_embed = discord.Embed(
                title="📭 Modmail Closed",
                description=f"Your modmail in **{ctx.guild.name}** has been closed.",
                color=discord.Color.red(),
            )
            try:
                await user.send(embed=close_embed)
            except Exception:
                pass
        await ctx.channel.edit(name=f"closed-{ctx.channel.name}", archived=True)
        await ctx.send(embed=EmbedBuilder.success("Modmail closed."))

    @modmail.command(name="blacklist", description="Blacklister un utilisateur")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(user="Utilisateur à blacklister")
    async def modmail_blacklist(self, ctx: commands.Context, user: discord.User):
        await self.bot.db.blacklist_modmail(ctx.guild.id, user.id)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} blacklisted from modmail."))

    @modmail.command(name="unblacklist", description="Retirer du blacklist modmail")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(user="Utilisateur")
    async def modmail_unblacklist(self, ctx: commands.Context, user: discord.User):
        await self.bot.db.unblacklist_modmail(ctx.guild.id, user.id)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} removed from modmail blacklist."))


async def setup(bot):
    await bot.add_cog(Modmail(bot))
