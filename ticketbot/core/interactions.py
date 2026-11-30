"""Persistent component handlers (survive bot restarts thanks to DynamicItem)."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord
from discord import ui

from . import layouts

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
        }.get(self.action)
        if handler is None:
            await interaction.response.send_message(view=layouts.error("Action inconnue."), ephemeral=True)
            return
        if self.action == "rate":
            await handler(interaction, self.target, self.arg or 0)
        else:
            await handler(interaction, self.target)


class PanelSelect(ui.DynamicItem[ui.Select], template=r"tks:open:(?P<panel>\d+)"):
    def __init__(self, panel_id: int):
        super().__init__(ui.Select(custom_id=f"tks:open:{panel_id}", options=[discord.SelectOption(label="-")]))
        self.panel_id = panel_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Select, match: re.Match[str]):
        return cls(int(match["panel"]))

    async def callback(self, interaction: discord.Interaction["TicketBot"]) -> None:
        values = interaction.data.get("values") or []
        if not values:
            return await interaction.response.defer()
        await interaction.client.tickets.handle_open_request(interaction, int(values[0]))
        # Reset the select so the same option can be chosen again
        try:
            panel = await interaction.client.db.get_panel(self.panel_id)
            if panel and interaction.message:
                types = await interaction.client.db.get_types(panel["guild_id"])
                settings = await interaction.client.db.get_settings(panel["guild_id"])
                chosen = [t for t in types if t["id"] in panel["type_ids"]]
                await interaction.message.edit(view=layouts.panel_view(panel, chosen, settings))
        except discord.HTTPException:
            pass


# ------------------------------------------------------------------ modals

class QuestionsModal(ui.Modal):
    """Questions asked before the ticket channel is created (configured per ticket type)."""

    def __init__(self, ttype: dict):
        super().__init__(title=f"Ticket — {ttype['name']}"[:45], timeout=900)
        self.ttype = ttype
        self.inputs: list[tuple[str, ui.TextInput]] = []
        for i, q in enumerate(ttype["questions"][:5]):
            text_input = ui.TextInput(
                custom_id=f"q{i}",
                style=discord.TextStyle.paragraph if q.get("style") == "paragraph" else discord.TextStyle.short,
                placeholder=(q.get("placeholder") or None) and q["placeholder"][:100],
                required=bool(q.get("required", True)),
                max_length=min(int(q.get("max_length") or 1000), 4000),
            )
            self.add_item(ui.Label(text=q["label"][:45], component=text_input))
            self.inputs.append((q["label"], text_input))

    async def on_submit(self, interaction: discord.Interaction["TicketBot"]) -> None:
        answers = [{"question": label, "answer": field.value.strip()} for label, field in self.inputs]
        await interaction.client.tickets.create_ticket(interaction, self.ttype, answers)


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
