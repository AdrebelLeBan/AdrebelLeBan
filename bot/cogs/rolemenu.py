import discord
from discord.ext import commands
from discord import app_commands
import logging
import json

from bot.core.embeds import EmbedBuilder

logger = logging.getLogger("akabot.rolemenu")


class RoleSelectView(discord.ui.View):
    def __init__(self, menu_id: int, roles: list, filter_type: str):
        super().__init__(timeout=None)
        self.menu_id = menu_id
        self.filter_type = filter_type
        if roles:
            options = [
                discord.SelectOption(
                    label=r.get("name", f"Role {r['id']}"),
                    value=str(r["id"]),
                    emoji=r.get("emoji"),
                    description=r.get("description", "")[:100] if r.get("description") else None,
                )
                for r in roles[:25]
            ]
            select = discord.ui.Select(
                placeholder="Choose a role...",
                options=options,
                custom_id=f"rolemenu_select_{menu_id}",
                min_values=0,
                max_values=1 if filter_type == "once" else len(options),
            )
            select.callback = self.select_callback
            self.add_item(select)

    async def select_callback(self, interaction: discord.Interaction):
        selected_ids = [int(v) for v in interaction.data.get("values", [])]
        menu = await interaction.client.db.get_rolemenu_by_message(interaction.message.id)
        if not menu:
            return await interaction.response.send_message("Role menu not found.", ephemeral=True)
        roles_data = json.loads(menu["roles"])
        filter_type = menu["filter_type"]
        member = interaction.user
        added = []
        removed = []
        for rd in roles_data:
            role = interaction.guild.get_role(rd["id"])
            if not role:
                continue
            if rd["id"] in selected_ids:
                if filter_type == "add-only" or filter_type in ("toggle", "once"):
                    if role not in member.roles:
                        try:
                            await member.add_roles(role)
                            added.append(role.name)
                        except Exception:
                            pass
            else:
                if filter_type == "remove-only" or filter_type == "toggle":
                    if role in member.roles:
                        try:
                            await member.remove_roles(role)
                            removed.append(role.name)
                        except Exception:
                            pass
        parts = []
        if added:
            parts.append(f"Added: {', '.join(added)}")
        if removed:
            parts.append(f"Removed: {', '.join(removed)}")
        msg = ". ".join(parts) if parts else "No changes."
        await interaction.response.send_message(msg, ephemeral=True)


class RoleButtonView(discord.ui.View):
    def __init__(self, menu_id: int, roles: list, filter_type: str):
        super().__init__(timeout=None)
        self.menu_id = menu_id
        for r in roles[:25]:
            emoji = r.get("emoji")
            btn = discord.ui.Button(
                label=r.get("name", "Role"),
                emoji=emoji,
                style=discord.ButtonStyle.secondary,
                custom_id=f"rolemenu_btn_{menu_id}_{r['id']}",
            )
            btn.callback = self._make_callback(r["id"], filter_type)
            self.add_item(btn)

    def _make_callback(self, role_id: int, filter_type: str):
        async def callback(interaction: discord.Interaction):
            role = interaction.guild.get_role(role_id)
            if not role:
                return await interaction.response.send_message("Role not found.", ephemeral=True)
            member = interaction.user
            if role in member.roles:
                if filter_type in ("toggle", "remove-only"):
                    await member.remove_roles(role)
                    await interaction.response.send_message(f"Removed **{role.name}**.", ephemeral=True)
                else:
                    await interaction.response.send_message(f"You already have **{role.name}**.", ephemeral=True)
            else:
                if filter_type in ("toggle", "add-only", "once"):
                    await member.add_roles(role)
                    await interaction.response.send_message(f"Added **{role.name}**.", ephemeral=True)
                else:
                    await interaction.response.send_message(f"You don't have **{role.name}**.", ephemeral=True)
        return callback


class RoleMenu(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="rolemenu", description="Menus de rôles", invoke_without_command=True)
    @commands.has_permissions(manage_roles=True)
    async def rolemenu(self, ctx: commands.Context):
        await ctx.send_help(ctx.command)

    @rolemenu.command(name="create", description="Créer un menu de rôles")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(channel="Salon", title="Titre du menu")
    async def rolemenu_create(self, ctx: commands.Context, channel: discord.TextChannel, title: str):
        menu_id = await self.bot.db.create_rolemenu(ctx.guild.id, channel.id, title)
        embed = discord.Embed(title=title, description="Select your roles below.", color=discord.Color.blue())
        embed.set_footer(text=f"Role Menu ID: {menu_id}")
        msg = await channel.send(embed=embed)
        await self.bot.db.update_rolemenu(menu_id, message_id=msg.id)
        await ctx.send(embed=EmbedBuilder.success(f"Role menu created in {channel.mention} (ID: {menu_id})"))

    @rolemenu.command(name="add-role", description="Ajouter un rôle au menu")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(message_id="ID du message du menu", role="Rôle", emoji="Emoji (optionnel)", description="Description")
    async def rolemenu_add_role(self, ctx: commands.Context, message_id: str, role: discord.Role, emoji: str = None, description: str = None):
        menu = await self.bot.db.get_rolemenu_by_message(int(message_id))
        if not menu or menu["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Role menu not found."), ephemeral=True)
        roles = json.loads(menu["roles"])
        roles.append({"id": role.id, "name": role.name, "emoji": emoji, "description": description})
        await self.bot.db.update_rolemenu(menu["id"], roles=json.dumps(roles))
        await self._refresh_menu(ctx.guild, menu, roles)
        await ctx.send(embed=EmbedBuilder.success(f"Role {role.mention} added to the menu."))

    @rolemenu.command(name="remove-role", description="Retirer un rôle du menu")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(message_id="ID du message du menu", role="Rôle")
    async def rolemenu_remove_role(self, ctx: commands.Context, message_id: str, role: discord.Role):
        menu = await self.bot.db.get_rolemenu_by_message(int(message_id))
        if not menu or menu["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Role menu not found."), ephemeral=True)
        roles = [r for r in json.loads(menu["roles"]) if r["id"] != role.id]
        await self.bot.db.update_rolemenu(menu["id"], roles=json.dumps(roles))
        await self._refresh_menu(ctx.guild, menu, roles)
        await ctx.send(embed=EmbedBuilder.success(f"Role {role.mention} removed from the menu."))

    @rolemenu.command(name="mode", description="Changer le mode du menu (buttons/select/reactions)")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(message_id="ID du message", mode="Mode (buttons/select/reactions)")
    async def rolemenu_mode(self, ctx: commands.Context, message_id: str, mode: str):
        valid = {"buttons", "select", "reactions"}
        if mode not in valid:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid mode. Use: {', '.join(valid)}"))
        menu = await self.bot.db.get_rolemenu_by_message(int(message_id))
        if not menu or menu["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Role menu not found."), ephemeral=True)
        await self.bot.db.update_rolemenu(menu["id"], mode=mode)
        roles = json.loads(menu["roles"])
        await self._refresh_menu(ctx.guild, menu, roles, mode=mode)
        await ctx.send(embed=EmbedBuilder.success(f"Menu mode set to `{mode}`."))

    @rolemenu.command(name="filter", description="Changer le filtre du menu")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(message_id="ID du message", filter_type="Type (once/toggle/add-only/remove-only)")
    async def rolemenu_filter(self, ctx: commands.Context, message_id: str, filter_type: str):
        valid = {"once", "toggle", "add-only", "remove-only"}
        if filter_type not in valid:
            return await ctx.send(embed=EmbedBuilder.error(f"Invalid filter. Use: {', '.join(valid)}"))
        menu = await self.bot.db.get_rolemenu_by_message(int(message_id))
        if not menu or menu["guild_id"] != ctx.guild.id:
            return await ctx.send(embed=EmbedBuilder.error("Role menu not found."), ephemeral=True)
        await self.bot.db.update_rolemenu(menu["id"], filter_type=filter_type)
        roles = json.loads(menu["roles"])
        await self._refresh_menu(ctx.guild, menu, roles, filter_type=filter_type)
        await ctx.send(embed=EmbedBuilder.success(f"Menu filter set to `{filter_type}`."))

    async def _refresh_menu(self, guild: discord.Guild, menu, roles: list, mode: str = None, filter_type: str = None):
        channel = guild.get_channel(menu["channel_id"])
        if not channel or not menu["message_id"]:
            return
        try:
            msg = await channel.fetch_message(menu["message_id"])
        except Exception:
            return
        mode = mode or menu["mode"]
        filter_type = filter_type or menu["filter_type"]
        if mode == "select":
            view = RoleSelectView(menu["id"], roles, filter_type)
        elif mode == "buttons":
            view = RoleButtonView(menu["id"], roles, filter_type)
        else:
            view = None
        try:
            await msg.edit(view=view)
        except Exception:
            pass


async def setup(bot):
    await bot.add_cog(RoleMenu(bot))
