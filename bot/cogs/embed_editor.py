import discord
from discord.ext import commands
from discord import app_commands
import logging
import json

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.embed_editor")


class EmbedCreateModal(discord.ui.Modal, title="Create Embed"):
    title_field = discord.ui.TextInput(label="Title", required=False, max_length=256)
    description_field = discord.ui.TextInput(label="Description", style=discord.TextStyle.paragraph, required=False, max_length=4096)
    color_field = discord.ui.TextInput(label="Color (hex, e.g. #7289DA)", required=False, default="#7289DA", max_length=10)
    footer_field = discord.ui.TextInput(label="Footer", required=False, max_length=2048)
    image_field = discord.ui.TextInput(label="Image URL", required=False, max_length=500)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            color_str = self.color_field.value.strip().lstrip("#")
            color = int(color_str, 16) if color_str else 0x7289DA
        except ValueError:
            color = 0x7289DA
        embed = discord.Embed(
            title=self.title_field.value or None,
            description=self.description_field.value or None,
            color=color,
        )
        if self.footer_field.value:
            embed.set_footer(text=self.footer_field.value)
        if self.image_field.value:
            embed.set_image(url=self.image_field.value)
        # Store in session
        interaction.client._embed_sessions = getattr(interaction.client, "_embed_sessions", {})
        interaction.client._embed_sessions[interaction.user.id] = embed
        view = EmbedEditorView(embed)
        await interaction.response.send_message(
            content="Embed preview (use buttons to edit/send):",
            embed=embed,
            view=view,
            ephemeral=True,
        )


class AddFieldModal(discord.ui.Modal, title="Add Field"):
    name_field = discord.ui.TextInput(label="Field Name", max_length=256)
    value_field = discord.ui.TextInput(label="Field Value", style=discord.TextStyle.paragraph, max_length=1024)
    inline_field = discord.ui.TextInput(label="Inline? (yes/no)", default="no", max_length=3)

    def __init__(self, embed: discord.Embed, view):
        super().__init__()
        self._embed = embed
        self._view = view

    async def on_submit(self, interaction: discord.Interaction):
        inline = self.inline_field.value.strip().lower() in ("yes", "y", "true", "1")
        self._embed.add_field(name=self.name_field.value, value=self.value_field.value, inline=inline)
        interaction.client._embed_sessions[interaction.user.id] = self._embed
        await interaction.response.edit_message(embed=self._embed, view=self._view)


class EditDescModal(discord.ui.Modal, title="Edit Description"):
    desc = discord.ui.TextInput(label="Description", style=discord.TextStyle.paragraph, required=False, max_length=4096)

    def __init__(self, embed: discord.Embed, view):
        super().__init__()
        self._embed = embed
        self._view = view
        self.desc.default = embed.description or ""

    async def on_submit(self, interaction: discord.Interaction):
        self._embed.description = self.desc.value or None
        interaction.client._embed_sessions[interaction.user.id] = self._embed
        await interaction.response.edit_message(embed=self._embed, view=self._view)


class EmbedEditorView(discord.ui.View):
    def __init__(self, embed: discord.Embed):
        super().__init__(timeout=300)
        self._embed = embed

    @discord.ui.button(label="Edit Description", style=discord.ButtonStyle.secondary, row=0)
    async def edit_desc(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = EditDescModal(self._embed, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Add Field", style=discord.ButtonStyle.secondary, row=0)
    async def add_field(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = AddFieldModal(self._embed, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Clear Fields", style=discord.ButtonStyle.danger, row=0)
    async def clear_fields(self, interaction: discord.Interaction, button: discord.ui.Button):
        self._embed.clear_fields()
        await interaction.response.edit_message(embed=self._embed, view=self)

    @discord.ui.button(label="Set Author", style=discord.ButtonStyle.secondary, row=1)
    async def set_author(self, interaction: discord.Interaction, button: discord.ui.Button):
        self._embed.set_author(name=str(interaction.user), icon_url=interaction.user.display_avatar.url)
        await interaction.response.edit_message(embed=self._embed, view=self)

    @discord.ui.button(label="Done / Preview", style=discord.ButtonStyle.primary, row=1)
    async def done(self, interaction: discord.Interaction, button: discord.ui.Button):
        interaction.client._embed_sessions[interaction.user.id] = self._embed
        await interaction.response.send_message("Embed saved! Use `/embed send` to send it.", ephemeral=True)


class EmbedEditor(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        if not hasattr(self.bot, "_embed_sessions"):
            self.bot._embed_sessions = {}

    @commands.hybrid_group(name="embed", description="Éditeur d'embeds", invoke_without_command=True)
    async def embed_group(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @embed_group.command(name="create", description="Créer un embed interactif")
    async def embed_create(self, ctx: commands.Context):
        if ctx.interaction:
            modal = EmbedCreateModal()
            await ctx.interaction.response.send_modal(modal)
        else:
            await ctx.send(embed=EmbedBuilder.info("Use `/embed create` for the interactive editor."))

    @embed_group.command(name="send", description="Envoyer l'embed en cours dans un salon")
    @app_commands.describe(channel="Salon de destination")
    async def embed_send(self, ctx: commands.Context, channel: discord.TextChannel):
        embed = self.bot._embed_sessions.get(ctx.author.id)
        if not embed:
            return await ctx.send(embed=EmbedBuilder.error("No embed in session. Use `/embed create` first."), ephemeral=True)
        try:
            await channel.send(embed=embed)
            await ctx.send(embed=EmbedBuilder.success(f"Embed sent to {channel.mention}."), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error(f"Failed: {e}"), ephemeral=True)

    @embed_group.command(name="dm", description="Envoyer l'embed en DM à un utilisateur")
    @app_commands.describe(user="Utilisateur")
    async def embed_dm(self, ctx: commands.Context, user: discord.User):
        embed = self.bot._embed_sessions.get(ctx.author.id)
        if not embed:
            return await ctx.send(embed=EmbedBuilder.error("No embed in session."), ephemeral=True)
        try:
            await user.send(embed=embed)
            await ctx.send(embed=EmbedBuilder.success(f"Embed sent to {user.mention} via DM."), ephemeral=True)
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error("Could not DM this user."), ephemeral=True)

    @embed_group.command(name="edit", description="Modifier un embed existant")
    @app_commands.describe(message_id="ID du message à modifier")
    async def embed_edit(self, ctx: commands.Context, message_id: str):
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
        except Exception:
            return await ctx.send(embed=EmbedBuilder.error("Message not found."), ephemeral=True)
        if msg.author != ctx.guild.me:
            return await ctx.send(embed=EmbedBuilder.error("I can only edit my own messages."), ephemeral=True)
        if not msg.embeds:
            return await ctx.send(embed=EmbedBuilder.error("That message has no embeds."), ephemeral=True)
        embed = msg.embeds[0].copy()
        self.bot._embed_sessions[ctx.author.id] = embed
        view = EmbedEditorView(embed)
        if ctx.interaction:
            await ctx.interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        else:
            await ctx.send(embed=embed, view=view)

    @embed_group.command(name="import", description="Importer un embed depuis un message")
    @app_commands.describe(message_id="ID du message source")
    async def embed_import(self, ctx: commands.Context, message_id: str):
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
        except Exception:
            return await ctx.send(embed=EmbedBuilder.error("Message not found."), ephemeral=True)
        if not msg.embeds:
            return await ctx.send(embed=EmbedBuilder.error("That message has no embeds."), ephemeral=True)
        embed = msg.embeds[0].copy()
        self.bot._embed_sessions[ctx.author.id] = embed
        await ctx.send(embed=EmbedBuilder.success("Embed imported to your session. Use `/embed send` to send it."), ephemeral=True)


async def setup(bot):
    await bot.add_cog(EmbedEditor(bot))
