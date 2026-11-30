from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from core import layouts
from core.bot import TicketBot
from core.interactions import BlacklistModal
from core.service import TicketError
from core.utils import expires_text, is_any_staff, ts


class Blacklist(commands.Cog):
    """Ticket blacklist — stored in database, no role involved."""

    group = app_commands.Group(name="blacklist", description="Sanctionner les abus de tickets", guild_only=True)

    def __init__(self, bot: TicketBot):
        self.bot = bot
        self.s = bot.tickets
        self.ctx_menu = app_commands.ContextMenu(name="Blacklist tickets", callback=self.context_blacklist)
        self.ctx_menu.guild_only = True
        bot.tree.add_command(self.ctx_menu)

    async def cog_unload(self):
        self.bot.tree.remove_command(self.ctx_menu.name, type=self.ctx_menu.type)

    async def _check(self, interaction: discord.Interaction) -> None:
        settings = await self.bot.db.get_settings(interaction.guild_id)
        types = await self.bot.db.get_types(interaction.guild_id)
        if not is_any_staff(interaction.user, settings, types, self.s.owners()):
            raise TicketError("Seuls les modérateurs (staff tickets) peuvent gérer la blacklist.")

    async def context_blacklist(self, interaction: discord.Interaction, membre: discord.Member):
        await self._check(interaction)
        await interaction.response.send_modal(BlacklistModal(membre))

    @group.command(name="add", description="Blacklister un membre du système de tickets")
    @app_commands.describe(membre="Membre à sanctionner",
                           duree="Durée : 30m, 12h, 7j, 2w, 1mo… ou « perm » pour définitif",
                           raison="Raison obligatoire")
    async def add(self, interaction: discord.Interaction, membre: discord.User,
                  duree: app_commands.Range[str, 1, 20], raison: app_commands.Range[str, 3, 500]):
        await self._check(interaction)
        await interaction.response.defer(ephemeral=True)
        entry = await self.s.blacklist(interaction.guild, membre, interaction.user, raison, duree)
        await self.s.reply(interaction, layouts.blacklist_card(entry, membre, "⛔ Membre blacklisté",
                                                               history_count=entry["_history"]))

    @add.autocomplete("duree")
    async def duration_autocomplete(self, interaction: discord.Interaction, current: str):
        presets = [("1 heure", "1h"), ("12 heures", "12h"), ("1 jour", "1j"), ("3 jours", "3j"),
                   ("1 semaine", "1w"), ("2 semaines", "2w"), ("1 mois", "1mo"), ("Définitif", "perm")]
        choices = [app_commands.Choice(name=n, value=v) for n, v in presets]
        if current and current not in {v for _, v in presets}:
            choices.insert(0, app_commands.Choice(name=f"Personnalisé : {current}", value=current[:20]))
        return choices[:25]

    @group.command(name="remove", description="Lever la blacklist d'un membre")
    @app_commands.describe(raison="Raison obligatoire")
    async def remove(self, interaction: discord.Interaction, membre: discord.User,
                     raison: app_commands.Range[str, 3, 500]):
        await self._check(interaction)
        await interaction.response.defer(ephemeral=True)
        await self.s.unblacklist(interaction.guild, membre.id, interaction.user, raison)
        await self.s.reply(interaction, layouts.ok(f"{membre.mention} n'est plus blacklisté."))

    @group.command(name="info", description="Statut et historique de sanctions d'un membre")
    async def info(self, interaction: discord.Interaction, membre: discord.User):
        await self._check(interaction)
        history = await self.bot.db.blacklist_history(interaction.guild_id, membre.id)
        active = await self.bot.db.get_active_blacklist(interaction.guild_id, membre.id)
        lines = [f"**Statut** {'⛔ Blacklisté' if active else '✅ Autorisé'}"]
        if active:
            lines += [f"**Raison** {active['reason']}", f"**Expiration** {expires_text(active['expires_at'])}"]
        lines.append(f"\n**Historique ({len(history)})**")
        for e in history[:10]:
            state = "🟥 active" if e["id"] == (active or {}).get("id") else "⬜ terminée"
            dur = "définitive" if e["expires_at"] is None else f"jusqu'au {ts(e['expires_at'], 'd')}"
            lines.append(f"{state} • {ts(e['created_at'], 'd')} par <@{e['moderator_id']}> — {dur}\n> {e['reason'][:150]}")
        await self.s.reply(interaction, layouts.card(f"Blacklist — {membre}", lines,
                                                     layouts.COLOR_ERR if active else layouts.COLOR_OK,
                                                     thumbnail=membre.display_avatar.url))

    @group.command(name="list", description="Membres actuellement blacklistés")
    async def list(self, interaction: discord.Interaction):
        await self._check(interaction)
        entries = await self.bot.db.list_blacklist(interaction.guild_id)
        lines = [f"<@{e['user_id']}> — {e['reason'][:80]} • {expires_text(e['expires_at'])}" for e in entries[:25]]
        if len(entries) > 25:
            lines.append(f"-# … et {len(entries) - 25} autres (voir le dashboard)")
        await self.s.reply(interaction, layouts.card(f"⛔ Blacklist ({len(entries)})", lines or ["Personne 🎉"],
                                                     layouts.COLOR_ERR))


async def setup(bot: TicketBot):
    await bot.add_cog(Blacklist(bot))
