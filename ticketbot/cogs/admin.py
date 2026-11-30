from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core import layouts
from core.bot import TicketBot
from core.config import config
from core.service import TicketError
from core.utils import human_duration, is_admin


class Admin(commands.Cog):
    def __init__(self, bot: TicketBot):
        self.bot = bot
        self.s = bot.tickets

    async def _admin(self, interaction: discord.Interaction) -> dict:
        settings = await self.bot.db.get_settings(interaction.guild_id)
        if not is_admin(interaction.user, settings, config.OWNER_IDS):
            raise TicketError("Réservé aux administrateurs.")
        return settings

    @app_commands.command(name="dashboard", description="Lien vers l'interface web de configuration")
    @app_commands.guild_only()
    async def dashboard(self, interaction: discord.Interaction):
        url = f"{config.PUBLIC_URL}/g/{interaction.guild_id}"
        await interaction.response.send_message(view=layouts.card(
            "⚙️ Dashboard", [f"Toute la configuration du bot se fait ici :\n{url}"]), ephemeral=True)

    @app_commands.command(name="setup", description="Configuration express : crée un type « Support » et un panel ici")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def setup(self, interaction: discord.Interaction):
        await self._admin(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        db, gid = self.bot.db, interaction.guild_id
        types = await db.get_types(gid)
        if not types:
            await db.create_type(gid, name="Support", emoji="🛠️", description="Une question, un problème ?")
            await db.create_type(gid, name="Signalement", emoji="🚨", description="Signaler un membre",
                                 button_style="danger", questions=[
                                     {"label": "Membre signalé (pseudo / ID)", "style": "short", "required": True},
                                     {"label": "Que s'est-il passé ?", "style": "paragraph", "required": True},
                                 ])
            await db.create_type(gid, name="Partenariat", emoji="🤝", description="Proposer un partenariat",
                                 button_style="success")
            types = await db.get_types(gid)
        panel_id = await db.create_panel(gid, channel_id=interaction.channel_id, type_ids=[t["id"] for t in types],
                                         title="🎫 Centre d'aide",
                                         description="Besoin d'aide ? Choisis la catégorie qui correspond à ta demande.")
        await self.s.publish_panel(panel_id, interaction.channel_id)
        await self.s.reply(interaction, layouts.ok(
            f"Panel publié ! Termine la configuration (rôles staff, catégories, logs…) sur le dashboard :\n"
            f"{config.PUBLIC_URL}/g/{gid}"))

    panel = app_commands.Group(name="panel", description="Panels de tickets", guild_only=True,
                               default_permissions=discord.Permissions(manage_guild=True))

    @panel.command(name="send", description="Publier (ou mettre à jour) un panel")
    async def panel_send(self, interaction: discord.Interaction, panel: int,
                         salon: Optional[discord.TextChannel] = None):
        await self._admin(interaction)
        data = await self.bot.db.get_panel(panel)
        if not data or data["guild_id"] != interaction.guild_id:
            raise TicketError("Panel introuvable.")
        await interaction.response.defer(ephemeral=True)
        msg = await self.s.publish_panel(panel, (salon or interaction.channel).id)
        await self.s.reply(interaction, layouts.ok(f"Panel publié : {msg.jump_url}"))

    @panel_send.autocomplete("panel")
    async def panel_autocomplete(self, interaction: discord.Interaction, current: str):
        panels = await self.bot.db.get_panels(interaction.guild_id)
        return [app_commands.Choice(name=f"#{p['id']} — {p['title']}"[:100], value=p["id"])
                for p in panels if current.lower() in p["title"].lower()][:25]

    @app_commands.command(name="stats", description="Statistiques du support")
    @app_commands.guild_only()
    async def stats(self, interaction: discord.Interaction):
        settings = await self.bot.db.get_settings(interaction.guild_id)
        types = await self.bot.db.get_types(interaction.guild_id)
        from core.utils import is_any_staff
        if not is_any_staff(interaction.user, settings, types, config.OWNER_IDS):
            raise TicketError("Réservé au staff.")
        st = await self.bot.db.stats(interaction.guild_id)
        lines = [
            f"**Ouverts** {st['open'] or 0} • **Fermés** {st['closed'] or 0} • **Total** {st['total'] or 0}",
            f"**1re réponse moyenne** {human_duration(st['avg_first_response'])}",
            f"**Résolution moyenne** {human_duration(st['avg_resolution'])}",
            "**Satisfaction** " + (f"{st['avg_rating']:.2f}/5 ({st['ratings']} avis)" if st["avg_rating"] else "—"),
            f"**Blacklistés** {st['blacklisted']}",
            "\n**🏆 Top staff**",
        ]
        lines += [f"{i}. <@{r['user_id']}> — {r['handled']} tickets"
                  + (f" • ⭐ {r['avg_rating']:.1f}" if r["avg_rating"] else "")
                  for i, r in enumerate(st["staff"], 1)] or ["—"]
        await self.s.reply(interaction, layouts.card("📊 Statistiques du support", lines))


async def setup(bot: TicketBot):
    await bot.add_cog(Admin(bot))
