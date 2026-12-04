from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core import i18n, layouts
from core.bot import TicketBot
from core.database import now
from core.service import PO, BOT_PERMS, TicketError
from core.utils import human_duration, is_any_staff, is_staff, ts

PRIORITY_CHOICES = [app_commands.Choice(name=f"{e} {n}", value=k) for k, (e, n) in layouts.PRIORITIES.items()]


class Tickets(commands.Cog):
    def __init__(self, bot: TicketBot):
        self.bot = bot
        self.s = bot.tickets

    # ------------------------------------------------------------ top level commands

    @app_commands.command(name="claim", description="Prendre en charge ce ticket")
    @app_commands.guild_only()
    async def claim(self, interaction: discord.Interaction):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.claim(interaction.guild, loaded[0], interaction.user)
            await self.s.reply(interaction, layouts.ok("Tu as pris en charge ce ticket."))

    @app_commands.command(name="unclaim", description="Ne plus prendre en charge ce ticket")
    @app_commands.guild_only()
    async def unclaim(self, interaction: discord.Interaction):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.unclaim(interaction.guild, loaded[0], interaction.user)
            await self.s.reply(interaction, layouts.ok("Ticket libéré."))

    @app_commands.command(name="close", description="Fermer et archiver ce ticket (staff)")
    @app_commands.describe(raison="Raison de la fermeture (envoyée au membre)")
    @app_commands.guild_only()
    async def close(self, interaction: discord.Interaction, raison: Optional[str] = None):
        loaded = await self.s.load_by_channel(interaction, None)
        if not loaded:
            return
        ticket, settings, ttype = loaded
        if not is_staff(interaction.user, settings, ttype, self.s.owners()):
            return await self.s.reply(interaction, layouts.error(
                "Les membres ne peuvent pas fermer un ticket. Utilise `/closerequest` pour demander sa fermeture."))
        if settings.get("close_reason_required") and not raison:
            return await self.s.reply(interaction, layouts.error("Une raison est obligatoire pour fermer un ticket."))
        await interaction.response.defer(ephemeral=True, thinking=True)
        await self.s.run_close(interaction, ticket, raison)

    @app_commands.command(name="closerequest", description="Proposer au membre de fermer ce ticket (staff)")
    @app_commands.describe(raison="Raison affichée au membre, qui accepte ou refuse")
    @app_commands.guild_only()
    async def closerequest(self, interaction: discord.Interaction, raison: Optional[str] = None):
        loaded = await self.s.load_by_channel(interaction, None)
        if loaded:
            await self.s.ask_close_request(interaction, *loaded, reason=raison, skip_modal=True)

    @app_commands.command(name="reopen", description="Réouvrir ce ticket archivé (admin)")
    @app_commands.guild_only()
    async def reopen(self, interaction: discord.Interaction):
        loaded = await self.s.load_by_channel(interaction, "admin", status="closed")
        if loaded:
            await interaction.response.defer(ephemeral=True, thinking=True)
            await self.s.reopen(interaction.guild, loaded[0], interaction.user)
            await self.s.reply(interaction, layouts.ok("Ticket réouvert."))

    # ------------------------------------------------------------ /ticket group

    ticket = app_commands.Group(name="ticket", description="Gestion du ticket courant", guild_only=True)

    @ticket.command(name="add", description="Ajouter un membre au ticket")
    async def add(self, interaction: discord.Interaction, membre: discord.Member):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.set_participant(interaction.guild, loaded[0], membre, True, interaction.user)
            await self.s.reply(interaction, layouts.ok(f"{membre.mention} ajouté."))

    @ticket.command(name="remove", description="Retirer un membre du ticket")
    async def remove(self, interaction: discord.Interaction, membre: discord.Member):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.set_participant(interaction.guild, loaded[0], membre, False, interaction.user)
            await self.s.reply(interaction, layouts.ok(f"{membre.mention} retiré."))

    @ticket.command(name="rename", description="Renommer le salon du ticket")
    async def rename(self, interaction: discord.Interaction, nom: app_commands.Range[str, 1, 90]):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            # Discord limits renames to 2 per 10 min: defer so the interaction never expires while waiting
            await interaction.response.defer(ephemeral=True)
            await interaction.channel.edit(name=nom, reason=f"Renommé par {interaction.user}")
            await self.s.reply(interaction, layouts.ok(f"Salon renommé en `{interaction.channel.name}`."))

    @ticket.command(name="transfer", description="Transférer la prise en charge à un autre membre du staff")
    async def transfer(self, interaction: discord.Interaction, staff: discord.Member):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.transfer(interaction.guild, loaded[0], interaction.user, staff)
            await self.s.reply(interaction, layouts.ok(f"Ticket transféré à {staff.mention}."))

    @ticket.command(name="priority", description="Changer la priorité du ticket")
    @app_commands.choices(niveau=PRIORITY_CHOICES)
    async def priority(self, interaction: discord.Interaction, niveau: app_commands.Choice[str]):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            ticket = {**loaded[0], "priority": niveau.value}
            await self.bot.db.update_ticket(ticket["id"], priority=niveau.value)
            await self.s.refresh_control(interaction.guild, ticket)
            await interaction.response.defer(ephemeral=True)   # the command stays invisible to the member
            await self.s.rename_for_ticket(interaction.channel, interaction.guild, ticket, loaded[1])
            text = self.s.tr(loaded[1], ticket, "priority_set",
                             priority=f"{layouts.PRIORITIES[niveau.value][0]} "
                                      f"{self.s.tr(loaded[1], ticket, 'prio_' + niveau.value)}")
            await self.s.reply(interaction, layouts.ok(text))

    @ticket.command(name="move", description="Déplacer le ticket vers un autre type/catégorie")
    @app_commands.describe(type="Nouveau type de ticket")
    async def move(self, interaction: discord.Interaction, type: int):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if not loaded:
            return
        ticket, settings, _ = loaded
        new_type = await self.bot.db.get_type(type)
        if not new_type or new_type["guild_id"] != interaction.guild_id:
            raise TicketError("Type introuvable.")
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        base = {guild.default_role: PO(view_channel=False), guild.me: PO(**BOT_PERMS)}
        category, new_ids = await self.s._pick_category(guild, new_type["discord_category_ids"],
                                                         f"🎫 {new_type['name']}", base)
        if new_ids is not None:
            await self.bot.db.update_type(new_type["id"], discord_category_ids=new_ids)
        ticket = {**ticket, "type_id": new_type["id"]}
        await self.bot.db.update_ticket(ticket["id"], type_id=new_type["id"])
        template = new_type.get("channel_name_template") or settings["channel_name_template"]
        name = self.s._channel_name(template, ticket, new_type, guild.get_member(ticket["owner_id"]))   # new type in the name
        await self.s._with_safe_name(interaction.channel.edit, name, category=category,
                                     overwrites=self.s.build_overwrites(guild, ticket, new_type, settings))
        await self.s.refresh_control(guild, ticket)
        shown = i18n.localize_type(new_type, ticket.get("language"))
        await interaction.channel.send(view=layouts.notice(self.s.tr(
            settings, ticket, "ticket_moved", type=shown["name"], staff=interaction.user.mention)))
        await self.bot.db.log(guild.id, "move", interaction.user.id, ticket["id"], new_type["name"])
        await self.s.reply(interaction, layouts.ok("Ticket déplacé."))

    @move.autocomplete("type")
    async def move_autocomplete(self, interaction: discord.Interaction, current: str):
        types = await self.bot.db.get_types(interaction.guild_id, enabled_only=True)
        return [app_commands.Choice(name=t["name"][:100], value=t["id"])
                for t in types if current.lower() in t["name"].lower()][:25]

    @ticket.command(name="language", description="Changer la langue du ticket")
    @app_commands.describe(langue="Langue utilisée par le bot dans ce ticket")
    async def language(self, interaction: discord.Interaction, langue: str):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if loaded:
            await interaction.response.defer(ephemeral=True)
            await self.s.set_language(interaction.guild, loaded[0], langue, interaction.user)
            await self.s.reply(interaction, layouts.ok(f"Langue du ticket : {i18n.label(langue)}"))

    @language.autocomplete("langue")
    async def language_autocomplete(self, interaction: discord.Interaction, current: str):
        settings = await self.bot.db.get_settings(interaction.guild_id)
        return [app_commands.Choice(name=i18n.label(c), value=c) for c in settings["languages"]
                if current.lower() in i18n.label(c).lower()][:25]

    @ticket.command(name="autoclose", description="Changer le temps restant avant la fermeture automatique de ce ticket")
    @app_commands.describe(heures="Fermer dans N heures à partir de maintenant (0 = ne jamais fermer automatiquement)",
                           reset="Revenir à la règle par défaut du serveur (Paramètres › Inactivité)")
    async def autoclose(self, interaction: discord.Interaction, heures: Optional[app_commands.Range[float, 0, 8760]] = None,
                        reset: bool = False):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if not loaded:
            return
        ticket, settings, _ = loaded
        db = self.bot.db
        if reset:
            await db.update_ticket(ticket["id"], autoclose_at=None, autoclose_off=0, inactivity_warned=0)
            return await self.s.reply(interaction, layouts.ok("Ce ticket suit de nouveau la règle d'inactivité du serveur."))
        if heures is None:
            raise TicketError("Indique `heures` (0 = jamais) ou `reset: True`.")
        if heures == 0:
            await db.update_ticket(ticket["id"], autoclose_at=None, autoclose_off=1, inactivity_warned=0)
            await db.log(interaction.guild_id, "autoclose_off", interaction.user.id, ticket["id"])
            return await self.s.reply(interaction, layouts.ok("Ce ticket ne sera **pas** fermé automatiquement."))
        when_ts = now() + int(heures * 3600)
        await db.update_ticket(ticket["id"], autoclose_at=when_ts, autoclose_off=0, inactivity_warned=1)
        await db.log(interaction.guild_id, "autoclose_set", interaction.user.id, ticket["id"], f"{heures} h")
        await interaction.response.defer(ephemeral=True)
        await interaction.channel.send(
            view=layouts.notice(i18n.t(settings, ticket.get("language"), "inactivity_warning",
                                       user=f"<@{ticket['owner_id']}>", when=ts(when_ts, "R")), layouts.COLOR_WARN),
            allowed_mentions=discord.AllowedMentions(users=True))
        await self.s.reply(interaction, layouts.ok(f"Fermeture automatique dans {human_duration(int(heures * 3600))} ({ts(when_ts, 'f')})."))

    @ticket.command(name="translate", description="Activer / désactiver la traduction automatique dans ce ticket")
    @app_commands.describe(actif="Traduire automatiquement les messages de ce ticket")
    async def translate(self, interaction: discord.Interaction, actif: bool):
        loaded = await self.s.load_by_channel(interaction, "staff")
        if not loaded:
            return
        ticket, settings, _ = loaded
        if not self.bot.translations.available or not settings.get("translation_enabled"):
            raise TicketError("La traduction automatique n'est pas activée (dashboard › Paramètres › Traduction).")
        await self.bot.db.update_ticket(ticket["id"], translate=int(actif))
        await self.bot.db.log(interaction.guild_id, "translate_on" if actif else "translate_off",
                              interaction.user.id, ticket["id"])
        await self.s.reply(interaction, layouts.ok(
            f"🌐 Traduction automatique {'activée' if actif else 'désactivée'} pour ce ticket."))

    @ticket.command(name="info", description="Informations sur ce ticket")
    async def info(self, interaction: discord.Interaction):
        loaded = await self.s.load_by_channel(interaction, "staff", status=None)
        if not loaded:
            return
        t, _, ttype = loaded
        first = human_duration(t["first_response_at"] - t["created_at"]) if t["first_response_at"] else "—"
        await self.s.reply(interaction, layouts.card(f"🎫 Ticket #{t['number']:04d}", [
            f"**Type** {(ttype or {}).get('name', '—')}", f"**Statut** {t['status']}",
            f"**Langue** {i18n.label(t.get('language') or loaded[1]['default_language'])}",
            f"**Propriétaire** <@{t['owner_id']}>",
            "**Claim** " + (f"<@{t['claimed_by']}>" if t["claimed_by"] else "—"),
            "**Participants** " + (", ".join(f"<@{u}>" for u in t["participants"]) or "—"),
            f"**Ouvert** {ts(t['created_at'], 'F')}", f"**Première réponse staff** {first}",
            f"**Dernière activité** {ts(t['last_activity'], 'R')}", f"**Réouvertures** {t['reopen_count']}",
        ]))

    @ticket.command(name="delete", description="Supprimer définitivement ce ticket (admin)")
    async def delete(self, interaction: discord.Interaction):
        loaded = await self.s.load_by_channel(interaction, "admin", status=None)
        if loaded:
            await interaction.response.send_message(view=layouts.delete_confirm_view(loaded[0]), ephemeral=True)

    @ticket.command(name="transcript", description="Recevoir la transcription de ce ticket (admin)")
    async def transcript(self, interaction: discord.Interaction):
        ticket = await self.bot.db.get_ticket_by_channel(interaction.channel_id)
        if ticket:
            await self.s.button_transcript(interaction, ticket["id"])
        else:
            await self.s.reply(interaction, layouts.error("Ce salon n'est pas un ticket."))

    @app_commands.command(name="roblox", description="Vérifier si un pseudo Roblox est dans le groupe du serveur")
    @app_commands.describe(pseudo="Nom d'utilisateur Roblox (pas le nom affiché)")
    @app_commands.guild_only()
    async def roblox(self, interaction: discord.Interaction, pseudo: app_commands.Range[str, 3, 20]):
        settings = await self.bot.db.get_settings(interaction.guild_id)
        types = await self.bot.db.get_types(interaction.guild_id)
        if not is_any_staff(interaction.user, settings, types, self.s.owners()):
            raise TicketError("Réservé au staff.")
        group_id = settings.get("roblox_group_id")
        if not group_id:
            raise TicketError("Aucun groupe Roblox n'est configuré (dashboard › Paramètres › Groupe Roblox).")
        await interaction.response.defer(ephemeral=True)
        result = await self.bot.roblox.check(pseudo, int(group_id))
        color = {"member": layouts.COLOR_OK, "not_member": layouts.COLOR_ERR}.get(result["status"], layouts.COLOR_WARN)
        await self.s.reply(interaction, layouts.card(
            "🧱 Roblox", [layouts.roblox_line(result, settings, settings["staff_language"])], color))


async def setup(bot: TicketBot):
    await bot.add_cog(Tickets(bot))
