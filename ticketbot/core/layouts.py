"""Components V2 message builders (Container / Section / TextDisplay / …).

No classic embeds are used anywhere in the bot: every message is a LayoutView.
"""
from __future__ import annotations

from typing import Iterable, Optional

import discord
from discord import ui

from .utils import expires_text, parse_color, ts

COLOR_OK = 0x57F287
COLOR_WARN = 0xFEE75C
COLOR_ERR = 0xED4245
COLOR_INFO = 0x5865F2
COLOR_MUTED = 0x4F545C

PRIORITIES = {
    "low": ("🟢", "Basse"),
    "normal": ("🔵", "Normale"),
    "high": ("🟠", "Haute"),
    "urgent": ("🔴", "Urgente"),
}

BUTTON_STYLES = {
    "primary": discord.ButtonStyle.primary,
    "secondary": discord.ButtonStyle.secondary,
    "success": discord.ButtonStyle.success,
    "danger": discord.ButtonStyle.danger,
}


def _button(action: str, target: int, label: str, style: discord.ButtonStyle,
            emoji: str | None = None, arg: int | None = None, disabled: bool = False) -> ui.Button:
    custom_id = f"tkb:{action}:{target}" + (f":{arg}" if arg is not None else "")
    return ui.Button(label=label, style=style, emoji=emoji or None, custom_id=custom_id, disabled=disabled)


def _view(*items: ui.Item) -> ui.LayoutView:
    view = ui.LayoutView(timeout=None)
    for item in items:
        view.add_item(item)
    return view


def notice(text: str, color: int = COLOR_INFO, title: str | None = None) -> ui.LayoutView:
    """Simple one-container message (errors, confirmations…)."""
    body = f"### {title}\n{text}" if title else text
    return _view(ui.Container(ui.TextDisplay(body[:3900]), accent_colour=color))


def ok(text: str, title: str | None = None) -> ui.LayoutView:
    return notice(text, COLOR_OK, title)


def error(text: str, title: str | None = None) -> ui.LayoutView:
    return notice(text, COLOR_ERR, title)


def card(title: str, lines: Iterable[str], color: int = COLOR_INFO, footer: str | None = None,
         thumbnail: str | None = None, file_name: str | None = None) -> ui.LayoutView:
    """Generic card used for logs and informational messages."""
    body = "\n".join(line for line in lines if line)
    container = ui.Container(accent_colour=color)
    header = f"### {title}"
    if thumbnail:
        container.add_item(ui.Section(ui.TextDisplay(header), ui.TextDisplay(body or "​"),
                                      accessory=ui.Thumbnail(thumbnail)))
    else:
        container.add_item(ui.TextDisplay(f"{header}\n{body}"))
    if file_name:
        container.add_item(ui.File(f"attachment://{file_name}"))
    if footer:
        container.add_item(ui.Separator(visible=False, spacing=discord.SeparatorSpacing.small))
        container.add_item(ui.TextDisplay(f"-# {footer}"))
    return _view(container)


# ---------------------------------------------------------------- panel

def panel_view(panel: dict, types: list[dict], settings: dict) -> ui.LayoutView:
    color = parse_color(panel.get("color") or settings["accent_color"])
    container = ui.Container(accent_colour=color)
    text = f"# {panel['title']}\n{panel['description']}"[:2200]
    if panel.get("thumbnail_url"):
        container.add_item(ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(panel["thumbnail_url"])))
    else:
        container.add_item(ui.TextDisplay(text))

    if panel.get("image_url"):
        container.add_item(ui.MediaGallery(discord.MediaGalleryItem(panel["image_url"])))

    types = [t for t in types if t["enabled"]]
    if types:
        container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        if panel.get("mode") == "select":
            options = [
                discord.SelectOption(label=t["name"][:100], value=str(t["id"]),
                                     description=(t.get("description") or None) and t["description"][:100],
                                     emoji=t.get("emoji") or None)
                for t in types[:25]
            ]
            select = ui.Select(custom_id=f"tks:open:{panel['id']}", placeholder=panel.get("placeholder")
                               or "Choisis le type de ticket…", options=options)
            container.add_item(ui.ActionRow(select))
        else:
            # Optional per-type description list above the buttons
            described = [f"{t.get('emoji') or '•'} **{t['name']}** — {t['description']}"
                         for t in types if t.get("description")]
            if described:
                container.add_item(ui.TextDisplay("\n".join(described)[:1500]))
            for i in range(0, min(len(types), 25), 5):
                row = ui.ActionRow()
                for t in types[i:i + 5]:
                    row.add_item(_button("open", t["id"], t["name"][:80],
                                         BUTTON_STYLES.get(t.get("button_style"), discord.ButtonStyle.primary),
                                         emoji=t.get("emoji")))
                container.add_item(row)
    else:
        container.add_item(ui.TextDisplay("-# Aucun type de ticket n'est configuré pour ce panel."))

    if panel.get("footer"):
        container.add_item(ui.TextDisplay(f"-# {panel['footer']}"))
    return _view(container)


# ---------------------------------------------------------------- ticket control message

def ticket_view(ticket: dict, ttype: dict | None, owner: discord.abc.User | None, settings: dict,
                welcome: str, mentions: str | None = None) -> ui.LayoutView:
    color = parse_color((ttype or {}).get("color") or settings["accent_color"])
    emoji = (ttype or {}).get("emoji") or "🎫"
    type_name = (ttype or {}).get("name", "Ticket")
    tid = ticket["id"]

    container = ui.Container(accent_colour=color)
    header = ui.TextDisplay(f"## {emoji} Ticket #{ticket['number']:04d} — {type_name}\n{welcome}")
    if owner is not None:
        container.add_item(ui.Section(header, accessory=ui.Thumbnail(owner.display_avatar.url)))
    else:
        container.add_item(header)

    if ticket.get("answers"):
        container.add_item(ui.Separator())
        blocks = []
        for qa in ticket["answers"]:
            answer = "\n".join(f"> {line}" for line in (qa.get("answer") or "—").splitlines()) or "> —"
            blocks.append(f"**{qa.get('question')}**\n{answer}")
        container.add_item(ui.TextDisplay("\n".join(blocks)[:3500]))

    container.add_item(ui.Separator())
    p_emoji, p_name = PRIORITIES.get(ticket.get("priority") or "normal", PRIORITIES["normal"])
    claimed = f"<@{ticket['claimed_by']}>" if ticket.get("claimed_by") else "*Personne pour l'instant*"
    container.add_item(ui.TextDisplay(
        f"**Ouvert par** <@{ticket['owner_id']}> • {ts(ticket['created_at'], 'R')}\n"
        f"**Pris en charge par** {claimed}\n"
        f"**Priorité** {p_emoji} {p_name}"
    ))

    row = ui.ActionRow()
    if ticket.get("claimed_by"):
        row.add_item(_button("unclaim", tid, "Libérer", discord.ButtonStyle.secondary, "↩️"))
    else:
        row.add_item(_button("claim", tid, "Prendre en charge", discord.ButtonStyle.success, "🙋"))
    row.add_item(_button("close", tid, "Fermer", discord.ButtonStyle.danger, "🔒"))
    if settings.get("allow_member_closerequest", True):
        row.add_item(_button("creq", tid, "Demander la fermeture", discord.ButtonStyle.secondary, "📨"))
    container.add_item(row)
    container.add_item(ui.TextDisplay("-# Seul le staff peut fermer un ticket. Membres : utilisez /closerequest."))

    items: list[ui.Item] = []
    if mentions:
        items.append(ui.TextDisplay(mentions))
    items.append(container)
    return _view(*items)


def close_request_view(ticket: dict, requester: discord.abc.User, text: str) -> ui.LayoutView:
    tid = ticket["id"]
    container = ui.Container(
        ui.TextDisplay(f"### 📨 Demande de fermeture\n{text}"),
        ui.ActionRow(
            _button("creqok", tid, "Valider et fermer", discord.ButtonStyle.danger, "🔒"),
            _button("creqno", tid, "Refuser", discord.ButtonStyle.secondary, "✖️"),
        ),
        ui.TextDisplay(f"-# Demandée par {requester} • seul le staff peut répondre"),
        accent_colour=COLOR_WARN,
    )
    return _view(container)


def archived_view(ticket: dict, closer_id: int | None, reason: str | None) -> ui.LayoutView:
    tid = ticket["id"]
    container = ui.Container(
        ui.TextDisplay(
            f"### 🔒 Ticket #{ticket['number']:04d} fermé et archivé\n"
            f"**Fermé par** {f'<@{closer_id}>' if closer_id else 'Système'} • {ts(ticket.get('closed_at'), 'R')}\n"
            f"**Raison** {reason or '*Aucune*'}\n"
            f"**Propriétaire** <@{ticket['owner_id']}>"
        ),
        ui.Separator(),
        ui.ActionRow(
            _button("reopen", tid, "Réouvrir", discord.ButtonStyle.success, "🔓"),
            _button("transcript", tid, "Transcription", discord.ButtonStyle.secondary, "📄"),
            _button("delete", tid, "Supprimer", discord.ButtonStyle.danger, "🗑️"),
        ),
        ui.TextDisplay("-# Ce salon n'est visible que par les administrateurs. Seuls eux peuvent réouvrir."),
        accent_colour=COLOR_MUTED,
    )
    return _view(container)


def delete_confirm_view(ticket: dict) -> ui.LayoutView:
    return _view(ui.Container(
        ui.TextDisplay(f"### 🗑️ Supprimer définitivement le ticket #{ticket['number']:04d} ?\n"
                       "Le salon sera supprimé. La transcription reste disponible sur le dashboard."),
        ui.ActionRow(_button("delok", ticket["id"], "Confirmer la suppression", discord.ButtonStyle.danger)),
        accent_colour=COLOR_ERR,
    ))


def dm_close_view(text: str, file_name: str | None, guild: discord.Guild) -> ui.LayoutView:
    container = ui.Container(accent_colour=COLOR_INFO)
    header = ui.TextDisplay(f"### 📁 Ticket fermé — {guild.name}\n{text}")
    if guild.icon:
        container.add_item(ui.Section(header, accessory=ui.Thumbnail(guild.icon.url)))
    else:
        container.add_item(header)
    if file_name:
        container.add_item(ui.File(f"attachment://{file_name}"))
        container.add_item(ui.TextDisplay("-# Télécharge le fichier puis ouvre-le dans ton navigateur."))
    return _view(container)


def rating_view(ticket: dict, text: str) -> ui.LayoutView:
    row = ui.ActionRow(*[
        _button("rate", ticket["id"], "⭐" * n, discord.ButtonStyle.secondary, arg=n) for n in range(1, 6)
    ])
    return _view(ui.Container(ui.TextDisplay(f"### ⭐ Ton avis compte\n{text}"), row, accent_colour=COLOR_WARN))


def blacklist_card(entry: dict, user: discord.abc.User | None, title: str, color: int = COLOR_ERR,
                   history_count: Optional[int] = None) -> ui.LayoutView:
    lines = [
        f"**Membre** <@{entry['user_id']}> (`{entry['user_id']}`)",
        f"**Modérateur** <@{entry['moderator_id']}>",
        f"**Raison** {entry['reason']}",
        f"**Date** {ts(entry['created_at'], 'F')}",
        f"**Expiration** {expires_text(entry['expires_at'])}",
    ]
    if history_count is not None:
        lines.append(f"**Sanctions au total** {history_count}")
    return card(title, lines, color, thumbnail=user.display_avatar.url if user else None)
