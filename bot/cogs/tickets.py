import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone
import logging
import io

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.tickets")


class TicketButton(discord.ui.View):
    def __init__(self, panel_id: int, label: str = "Create Ticket"):
        super().__init__(timeout=None)
        btn = discord.ui.Button(label=label, style=discord.ButtonStyle.primary, emoji="🎫", custom_id=f"ticket_open_{panel_id}")
        btn.callback = self.button_callback
        self.add_item(btn)

    async def button_callback(self, interaction: discord.Interaction):
        custom_id = interaction.data["custom_id"]
        panel_id = int(custom_id.split("_")[-1])
        panel = await interaction.client.db.get_ticket_panel(panel_id)
        if not panel:
            return await interaction.response.send_message("Panel not found.", ephemeral=True)

        # Check existing open ticket
        existing = await interaction.client.db.fetchone(
            "SELECT * FROM tickets WHERE guild_id = ? AND user_id = ? AND status = 'open'",
            (interaction.guild.id, interaction.user.id)
        )
        if existing:
            ch = interaction.guild.get_channel(existing["channel_id"])
            if ch:
                return await interaction.response.send_message(f"You already have an open ticket: {ch.mention}", ephemeral=True)

        # Create ticket channel
        category = interaction.guild.get_channel(panel["category_id"]) if panel["category_id"] else None
        staff_role = interaction.guild.get_role(panel["staff_role_id"]) if panel["staff_role_id"] else None
        ticket_count = await interaction.client.db.fetchone(
            "SELECT COUNT(*) as c FROM tickets WHERE guild_id = ?", (interaction.guild.id,)
        )
        count = ticket_count["c"] + 1 if ticket_count else 1

        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        try:
            channel = await interaction.guild.create_text_channel(
                name=f"ticket-{count:04d}",
                category=category,
                overwrites=overwrites,
                reason=f"Ticket created by {interaction.user}",
            )
        except Exception as e:
            return await interaction.response.send_message(f"Failed to create ticket channel: {e}", ephemeral=True)

        ticket_id = await interaction.client.db.create_ticket(interaction.guild.id, channel.id, interaction.user.id, panel_id)

        embed = discord.Embed(
            title="🎫 Support Ticket",
            description=f"Welcome {interaction.user.mention}! Please describe your issue and a staff member will assist you.\n\nUse `/ticket close` to close this ticket.",
            color=discord.Color.blue(),
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text=f"Ticket #{ticket_id}")
        close_view = TicketCloseView()
        await channel.send(content=f"{interaction.user.mention}{' ' + staff_role.mention if staff_role else ''}", embed=embed, view=close_view)
        await interaction.response.send_message(f"Your ticket has been created: {channel.mention}", ephemeral=True)


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="ticket_close_btn")
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Closing ticket...", ephemeral=True)
        ticket = await interaction.client.db.get_ticket(interaction.channel.id)
        if not ticket:
            return
        await interaction.client.db.close_ticket(ticket["id"])
        await interaction.channel.edit(name=f"closed-{interaction.channel.name}")
        overwrite = interaction.channel.overwrites_for(interaction.guild.default_role)
        overwrite.send_messages = False
        await interaction.channel.set_permissions(interaction.guild.default_role, overwrite=overwrite)
        embed = EmbedBuilder.info("Ticket Closed", f"Ticket closed by {interaction.user.mention}.")
        await interaction.channel.send(embed=embed)


class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.add_view(TicketCloseView())

    @commands.hybrid_group(name="ticket", description="Système de tickets", invoke_without_command=True)
    async def ticket(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @ticket.command(name="create-panel", description="Créer un panel de tickets")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        channel="Salon pour le panel",
        title="Titre du panel",
        description="Description",
        button_label="Texte du bouton",
        category="Catégorie des tickets",
        staff_role="Rôle du staff"
    )
    async def ticket_create_panel(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel,
        title: str = "Support",
        description: str = "Click the button below to create a ticket.",
        button_label: str = "Create Ticket",
        category: discord.CategoryChannel = None,
        staff_role: discord.Role = None,
    ):
        panel_id = await self.bot.db.create_ticket_panel(
            ctx.guild.id, channel.id, title, description, button_label,
            category.id if category else None, staff_role.id if staff_role else None
        )
        embed = discord.Embed(title=title, description=description, color=discord.Color.blue())
        embed.set_footer(text="Click the button below to open a ticket.")
        view = TicketButton(panel_id, button_label)
        msg = await channel.send(embed=embed, view=view)
        await self.bot.db.update_ticket_panel_message(panel_id, msg.id)
        await ctx.send(embed=EmbedBuilder.success("Ticket panel created!", f"Panel created in {channel.mention} (ID: {panel_id})"))

    @ticket.command(name="close", description="Fermer le ticket actuel")
    async def ticket_close(self, ctx: commands.Context):
        ticket = await self.bot.db.get_ticket(ctx.channel.id)
        if not ticket:
            return await ctx.send(embed=EmbedBuilder.error("Not a ticket channel."), ephemeral=True)
        await self.bot.db.close_ticket(ticket["id"])
        await ctx.send(embed=EmbedBuilder.success("Ticket closed."))
        await ctx.channel.edit(name=f"closed-{ctx.channel.name}")

    @ticket.command(name="add", description="Ajouter un utilisateur au ticket")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(user="Utilisateur à ajouter")
    async def ticket_add(self, ctx: commands.Context, user: discord.Member):
        ticket = await self.bot.db.get_ticket(ctx.channel.id)
        if not ticket:
            return await ctx.send(embed=EmbedBuilder.error("Not a ticket channel."), ephemeral=True)
        await ctx.channel.set_permissions(user, view_channel=True, send_messages=True, read_message_history=True)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} added to the ticket."))

    @ticket.command(name="remove", description="Retirer un utilisateur du ticket")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(user="Utilisateur à retirer")
    async def ticket_remove(self, ctx: commands.Context, user: discord.Member):
        ticket = await self.bot.db.get_ticket(ctx.channel.id)
        if not ticket:
            return await ctx.send(embed=EmbedBuilder.error("Not a ticket channel."), ephemeral=True)
        await ctx.channel.set_permissions(user, overwrite=None)
        await ctx.send(embed=EmbedBuilder.success(f"{user.mention} removed from the ticket."))

    @ticket.command(name="rename", description="Renommer le ticket")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(name="Nouveau nom")
    async def ticket_rename(self, ctx: commands.Context, name: str):
        ticket = await self.bot.db.get_ticket(ctx.channel.id)
        if not ticket:
            return await ctx.send(embed=EmbedBuilder.error("Not a ticket channel."), ephemeral=True)
        await ctx.channel.edit(name=name)
        await ctx.send(embed=EmbedBuilder.success(f"Ticket renamed to `{name}`."))

    @ticket.command(name="transcript", description="Exporter la transcription du ticket")
    @commands.has_permissions(manage_channels=True)
    async def ticket_transcript(self, ctx: commands.Context):
        ticket = await self.bot.db.get_ticket(ctx.channel.id)
        if not ticket:
            return await ctx.send(embed=EmbedBuilder.error("Not a ticket channel."), ephemeral=True)
        lines = []
        async for msg in ctx.channel.history(limit=500, oldest_first=True):
            ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
            content = msg.content or "[embed/attachment]"
            lines.append(f"[{ts}] {msg.author} (ID: {msg.author.id}): {content}")
        transcript = "\n".join(lines)
        buf = io.BytesIO(transcript.encode("utf-8"))
        file = discord.File(buf, filename=f"ticket-{ticket['id']}-transcript.txt")
        await ctx.send(file=file, embed=EmbedBuilder.success("Transcript exported."))


async def setup(bot):
    await bot.add_cog(Tickets(bot))
