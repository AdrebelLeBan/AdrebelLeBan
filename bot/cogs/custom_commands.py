import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime
import logging
import json

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.custom_commands")


class CCCreateModal(discord.ui.Modal, title="Create Custom Command"):
    name_field = discord.ui.TextInput(label="Command Name", placeholder="e.g. hello", max_length=32)
    content_field = discord.ui.TextInput(label="Response Content", style=discord.TextStyle.paragraph, placeholder="Text response...", required=False, max_length=2000)
    embed_title = discord.ui.TextInput(label="Embed Title (optional)", required=False, max_length=256)
    embed_desc = discord.ui.TextInput(label="Embed Description (optional)", style=discord.TextStyle.paragraph, required=False, max_length=2048)
    cooldown_field = discord.ui.TextInput(label="Cooldown (seconds)", placeholder="0", default="0", max_length=5)

    async def on_submit(self, interaction: discord.Interaction):
        name = self.name_field.value.strip().lower()
        cooldown = int(self.cooldown_field.value or "0")
        kwargs = {
            "content": self.content_field.value or None,
            "cooldown": cooldown,
            "response_target": "here",
        }
        if self.embed_title.value or self.embed_desc.value:
            embed_data = {"title": self.embed_title.value, "description": self.embed_desc.value}
            kwargs["embed_data"] = json.dumps(embed_data)
            kwargs["response_type"] = "embed"
        else:
            kwargs["response_type"] = "message"
        try:
            await interaction.client.db.create_custom_command(interaction.guild.id, name, **kwargs)
            await interaction.response.send_message(embed=EmbedBuilder.success(f"Command `{name}` created!"), ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(embed=EmbedBuilder.error(f"Error: {e}"), ephemeral=True)


class CustomCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._cooldowns: dict = {}

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        if not message.content:
            return
        prefix_row = await self.bot.db.get_guild(message.guild.id)
        prefix = prefix_row["prefix"] if prefix_row else "!"
        if not message.content.startswith(prefix):
            return
        cmd_name = message.content[len(prefix):].split()[0].lower()
        cc = await self.bot.db.get_custom_command(message.guild.id, cmd_name)
        if not cc:
            return
        # Check cooldown
        key = (message.guild.id, cmd_name, message.author.id)
        if cc["cooldown"] > 0:
            last_used = self._cooldowns.get(key)
            now = datetime.utcnow().timestamp()
            if last_used and (now - last_used) < cc["cooldown"]:
                return
            self._cooldowns[key] = now

        await self._execute_cc(message.channel, message.author, cc, message.guild)

    async def _execute_cc(self, channel, user, cc, guild):
        try:
            if cc["response_type"] == "embed" and cc["embed_data"]:
                data = json.loads(cc["embed_data"])
                embed = discord.Embed(
                    title=data.get("title", ""),
                    description=data.get("description", ""),
                    color=discord.Color.blue(),
                )
                target = self._get_target(cc, channel, guild)
                await target.send(embed=embed)
            else:
                content = cc["content"] or "*(empty response)*"
                target = self._get_target(cc, channel, guild)
                await target.send(content)
            # Add roles
            if cc["add_roles"] and isinstance(user, discord.Member):
                role_ids = json.loads(cc["add_roles"])
                for rid in role_ids:
                    role = guild.get_role(rid)
                    if role:
                        await user.add_roles(role)
            # Remove roles
            if cc["remove_roles"] and isinstance(user, discord.Member):
                role_ids = json.loads(cc["remove_roles"])
                for rid in role_ids:
                    role = guild.get_role(rid)
                    if role:
                        await user.remove_roles(role)
        except Exception as e:
            logger.error(f"Custom command execution error: {e}")

    def _get_target(self, cc, default_channel, guild):
        if cc["response_target"] == "here" or not cc["target_channel"]:
            return default_channel
        ch = guild.get_channel(cc["target_channel"])
        return ch or default_channel

    @commands.hybrid_group(name="cc", description="Commandes personnalisées", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def cc(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @cc.command(name="create", description="Créer une commande personnalisée (wizard)")
    @commands.has_permissions(manage_guild=True)
    async def cc_create(self, ctx: commands.Context):
        if ctx.interaction:
            modal = CCCreateModal()
            await ctx.interaction.response.send_modal(modal)
        else:
            await ctx.send(embed=EmbedBuilder.info("Use the slash command `/cc create` for the interactive wizard."))

    @cc.command(name="delete", description="Supprimer une commande personnalisée")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(name="Nom de la commande")
    async def cc_delete(self, ctx: commands.Context, name: str):
        cc = await self.bot.db.get_custom_command(ctx.guild.id, name.lower())
        if not cc:
            return await ctx.send(embed=EmbedBuilder.error(f"Command `{name}` not found."), ephemeral=True)
        await self.bot.db.delete_custom_command(ctx.guild.id, name.lower())
        await ctx.send(embed=EmbedBuilder.success(f"Command `{name}` deleted."))

    @cc.command(name="list", description="Liste des commandes personnalisées")
    async def cc_list(self, ctx: commands.Context):
        ccs = await self.bot.db.get_custom_commands(ctx.guild.id)
        if not ccs:
            return await ctx.send(embed=EmbedBuilder.info("No custom commands."))
        lines = [f"• `{c['name']}` — type: `{c['response_type']}`, cooldown: `{c['cooldown']}s` {'✅' if c['enabled'] else '❌'}" for c in ccs[:20]]
        embed = EmbedBuilder.info(f"Custom Commands ({len(ccs)})", "\n".join(lines))
        await ctx.send(embed=embed)

    @cc.command(name="edit", description="Modifier une commande personnalisée")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(name="Nom", content="Nouveau contenu")
    async def cc_edit(self, ctx: commands.Context, name: str, *, content: str):
        cc = await self.bot.db.get_custom_command(ctx.guild.id, name.lower())
        if not cc:
            return await ctx.send(embed=EmbedBuilder.error(f"Command `{name}` not found."), ephemeral=True)
        await self.bot.db.update_custom_command(ctx.guild.id, name.lower(), content=content, response_type="message")
        await ctx.send(embed=EmbedBuilder.success(f"Command `{name}` updated."))


async def setup(bot):
    await bot.add_cog(CustomCommands(bot))
