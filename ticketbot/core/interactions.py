"""Persistent component handlers (survive bot restarts thanks to DynamicItem)."""
from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

import discord
from discord import ui

from . import i18n, layouts

if TYPE_CHECKING:
    from .bot import TicketBot


class TicketButton(ui.DynamicItem[ui.Button], template=r"tkb:(?P<action>[a-z]+):(?P<target>\d+)(?::(?P<arg>\d+))?"):
    """Every ticket button: tkb:<action>:<target id>[:<arg>]."""

    def __init__(self, action: str, target: int, arg: int | None = None):
        custom_id = f"tkb:{action}:{target}" + (f":{arg}" if arg is not None else "")
        super().__init__(ui.Button(custom_id=custom_id, label=action))
        self.action, self.target, self.arg = action, target, arg

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Button, match: re.Match[str]):
        arg = match["arg"]
        return cls(match["action"], int(match["target"]), int(arg) if arg else None)

    async def callback(self, interaction: discord.Interaction["TicketBot"]) -> None:
        service = interaction.client.tickets
        handler = {
            "open": service.handle_open_request,
            "claim": service.button_claim,
            "unclaim": service.button_unclaim,
            "close": service.button_close,
            "creq": service.button_close_request,
            "creqok": service.button_close_request_accept,
            "creqno": service.button_close_request_deny,
            "reopen": service.button_reopen,
            "delete": service.button_delete,
            "delok": service.button_delete_confirm,
            "transcript": service.button_transcript,
            "rate": service.button_rate,
            "rblx": service.button_roblox,
        }.get(self.action)
        if handler is None:
            await interaction.response.send_message(view=layouts.error("Action inconnue."), ephemeral=True)
            return
        if self.action == "rate":
            await handler(interaction, self.target, self.arg or 0)
        elif self.action in ("creqok", "creqno"):
            await handler(interaction, self.target, self.arg)   # arg = the staff member who proposed
        elif self.action == "open":
            # arg = index of the language chosen on a translated panel (None = public panel)
            await handler(interaction, self.target, i18n.code_of(self.arg))
        else:
            await handler(interaction, self.target)


class PanelSelect(ui.DynamicItem[ui.Select], template=r"tks:(?P<kind>open|lang):(?P<panel>\d+)(?::(?P<lang>\d+))?"):
    """tks:open:<panel>[:<lang>] = ticket type menu, tks:lang:<panel> = 🌐 language switcher."""

    def __init__(self, kind: str, panel_id: int, lang: int | None = None):
        custom_id = f"tks:{kind}:{panel_id}" + (f":{lang}" if lang is not None else "")
        super().__init__(ui.Select(custom_id=custom_id, options=[discord.SelectOption(label="-")]))
        self.kind, self.panel_id, self.lang = kind, panel_id, lang

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Select, match: re.Match[str]):
        return cls(match["kind"], int(match["panel"]), int(match["lang"]) if match["lang"] else None)

    async def callback(self, interaction: discord.Interaction["TicketBot"]) -> None:
        bot = interaction.client
        values = interaction.data.get("values") or []
        if not values:
            return await interaction.response.defer()
        panel = await bot.db.get_panel(self.panel_id)
        if not panel or panel["guild_id"] != interaction.guild_id:
            return await interaction.response.send_message(view=layouts.error("Panel introuvable."), ephemeral=True)
        settings = await bot.db.get_settings(panel["guild_id"])
        types = [t for t in await bot.db.get_types(panel["guild_id"]) if t["id"] in panel["type_ids"]]

        if self.kind == "lang":
            # Ephemeral copy of the panel, entirely in the chosen language
            lang = i18n.resolve(settings, values[0])
            await interaction.response.send_message(view=layouts.panel_view(panel, types, settings, lang),
                                                    ephemeral=True)
        else:
            await bot.tickets.handle_open_request(interaction, int(values[0]), i18n.code_of(self.lang))

        # Reset the public select so the same option can be picked again (ephemeral copies are left alone)
        if self.lang is None and interaction.message and not interaction.message.flags.ephemeral:
            try:
                await interaction.message.edit(view=layouts.panel_view(panel, types, settings))
            except discord.HTTPException:
                pass


# ------------------------------------------------------------------ modals

class QuestionsModal(ui.Modal):
    """Questions asked before the ticket channel is created (configured per ticket type, translated).

    A question is a short answer, a paragraph or a dropdown (Components V2 select inside a Label). The choices a
    member sees are in his language; the answer that is stored is the original (default language) choice, so the
    staff always reads the same wording."""

    def __init__(self, ttype: dict, settings: dict, lang: str):
        shown = i18n.localize_type(ttype, lang)
        title = i18n.t(settings, lang, "modal_ticket_title", type=shown["name"])
        super().__init__(title=title[:45], timeout=900)
        self.ttype, self.lang = ttype, lang
        self.fields: list[tuple[str, dict, ui.Item]] = []   # (label shown, original question, input)
        # discord.py keeps a dropdown's selected values in a variable shared by every modal, indexed by custom_id:
        # unique ids per modal instance keep two members who submit at the same time from seeing each other's choices
        token = os.urandom(4).hex()
        for i, (q, original) in enumerate(zip(shown["questions"][:5], ttype["questions"][:5])):
            required = bool(q.get("required", True))
            choices = [str(o)[:100] for o in (q.get("options") or [])][:25]
            if q.get("style") == "select" and choices:
                multiple = bool(q.get("multiple")) and len(choices) > 1
                component = ui.Select(
                    custom_id=f"q{i}-{token}", placeholder=(q.get("placeholder") or None) and q["placeholder"][:150],
                    options=[discord.SelectOption(label=c, value=str(k)) for k, c in enumerate(choices)],
                    min_values=1 if required else 0, max_values=len(choices) if multiple else 1, required=required)
            else:
                component = ui.TextInput(
                    custom_id=f"q{i}-{token}",
                    style=discord.TextStyle.paragraph if q.get("style") == "paragraph" else discord.TextStyle.short,
                    placeholder=(q.get("placeholder") or None) and q["placeholder"][:100],
                    required=required, max_length=min(int(q.get("max_length") or 1000), 4000))
            self.add_item(ui.Label(text=q["label"][:45], component=component))
            self.fields.append((q["label"], original, component))

    def answers(self) -> list[dict]:
        out = []
        for label, original, field in self.fields:
            if isinstance(field, ui.Select):
                canonical = original.get("options") or []
                picked = [canonical[int(v)] for v in field.values if str(v).isdigit() and int(v) < len(canonical)]
                out.append({"question": label, "answer": ", ".join(picked)})
            else:
                out.append({"question": label, "answer": field.value.strip()})
        return out

    async def on_submit(self, interaction: discord.Interaction["TicketBot"]) -> None:
        await interaction.client.tickets.create_ticket(interaction, self.ttype, self.answers(), self.lang)


class ReasonModal(ui.Modal):
    """Generic 'reason' modal: close, close request…"""

    def __init__(self, title: str, label: str, required: bool, callback, placeholder: str | None = None):
        super().__init__(title=title[:45], timeout=600)
        self._cb = callback
        self.reason = ui.TextInput(style=discord.TextStyle.paragraph, required=required, max_length=500,
                                   placeholder=placeholder)
        self.add_item(ui.Label(text=label[:45], component=self.reason))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._cb(interaction, self.reason.value.strip() or None)


class BlacklistModal(ui.Modal):
    """Used by the 'Blacklist tickets' user context menu."""

    def __init__(self, target: discord.Member | discord.User):
        super().__init__(title="Blacklist du système de tickets", timeout=600)
        self.target = target
        self.duration = ui.TextInput(placeholder="30m, 12h, 7j, 2w, 1mo… ou perm", max_length=20)
        self.reason = ui.TextInput(style=discord.TextStyle.paragraph, max_length=500, min_length=3,
                                   placeholder="Raison obligatoire (visible dans les logs)")
        self.add_item(ui.TextDisplay(f"Membre ciblé : {target.mention}"))
        self.add_item(ui.Label(text="Durée", description="« perm » pour une sanction définitive",
                               component=self.duration))
        self.add_item(ui.Label(text="Raison", component=self.reason))

    async def on_submit(self, interaction: discord.Interaction["TicketBot"]) -> None:
        await interaction.client.tickets.blacklist_from_interaction(
            interaction, self.target, self.duration.value, self.reason.value
        )
