"""Components V2 message builders (Container / Section / TextDisplay / …).

No classic embeds are used anywhere in the bot: every message is a LayoutView.
"""
from __future__ import annotations

from typing import Iterable, Optional

import discord
from discord import ui

from . import emojis, i18n
from .i18n import LANGUAGES
from .roblox import group_url, user_url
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
    return ui.Button(label=label, style=style, emoji=emojis.button_emoji(emoji), custom_id=custom_id, disabled=disabled)


def _view(*items: ui.Item) -> ui.LayoutView:
    view = ui.LayoutView(timeout=None)
    for item in items:
        view.add_item(item)
    return view


def _text(content: str, **kw) -> ui.TextDisplay:
    """TextDisplay where `:fev_ticket:`-style shortcuts become the bot's custom emojis."""
    return ui.TextDisplay(emojis.render(content), **kw)


def notice(text: str, color: int = COLOR_INFO, title: str | None = None) -> ui.LayoutView:
    """Simple one-container message (errors, confirmations…)."""
    body = f"### {title}\n{text}" if title else text
    return _view(ui.Container(_text(body[:3900]), accent_colour=color))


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
        container.add_item(ui.Section(_text(header), _text(body or "​"),
                                      accessory=ui.Thumbnail(thumbnail)))
    else:
        container.add_item(_text(f"{header}\n{body}"))
    if file_name:
        container.add_item(ui.File(f"attachment://{file_name}"))
    if footer:
        container.add_item(ui.Separator(visible=False, spacing=discord.SeparatorSpacing.small))
        container.add_item(_text(f"-# {footer}"))
    return _view(container)


# ---------------------------------------------------------------- panel

def language_select(panel_id: int, settings: dict) -> ui.ActionRow:
    """🌐 Components V2 language switcher shown on public panels."""
    langs = settings["languages"]
    options = [discord.SelectOption(label=LANGUAGES[c][1], value=c, emoji=LANGUAGES[c][0],
                                    description=i18n.default(c, "choose_language")[:100]) for c in langs]
    placeholder = "🌐 " + " · ".join(i18n.default(c, "choose_language") for c in langs)
    return ui.ActionRow(ui.Select(custom_id=f"tks:lang:{panel_id}", placeholder=placeholder[:150], options=options))


def panel_view(panel: dict, types: list[dict], settings: dict, lang: Optional[str] = None) -> ui.LayoutView:
    """Public panel (lang=None, default language + 🌐 selector) or ephemeral translated copy (lang set)."""
    shown_lang = lang or settings["default_language"]
    panel = i18n.localize_panel(panel, shown_lang)
    types = [i18n.localize_type(t, shown_lang) for t in types if t["enabled"]]
    lang_arg = i18n.index_of(lang) if lang else None
    selector = (lang is None and settings.get("language_selector", True) and len(settings["languages"]) > 1
                and panel.get("id"))

    color = parse_color(panel.get("color") or settings["accent_color"])
    container = ui.Container(accent_colour=color)
    text = f"# {panel['title']}\n{panel['description']}"[:2200]
    if panel.get("thumbnail_url"):
        container.add_item(ui.Section(_text(text), accessory=ui.Thumbnail(panel["thumbnail_url"])))
    else:
        container.add_item(_text(text))

    if panel.get("image_url"):
        container.add_item(ui.MediaGallery(discord.MediaGalleryItem(panel["image_url"])))

    max_buttons = 20 if selector else 25  # Components V2: 40 components max per message
    if types:
        container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        if panel.get("mode") == "select":
            options = [
                discord.SelectOption(label=t["name"][:100], value=str(t["id"]),
                                     description=(t.get("description") or None) and t["description"][:100],
                                     emoji=emojis.button_emoji(t.get("emoji")))
                for t in types[:25]
            ]
            custom_id = f"tks:open:{panel['id']}" + (f":{lang_arg}" if lang_arg is not None else "")
            container.add_item(ui.ActionRow(ui.Select(custom_id=custom_id, placeholder=panel.get("placeholder")
                                                      or "…", options=options)))
        else:
            described = [f"{t.get('emoji') or '•'} **{t['name']}** — {t['description']}"
                         for t in types if t.get("description")]
            if described:
                container.add_item(_text("\n".join(described)[:1500]))
            for i in range(0, min(len(types), max_buttons), 5):
                row = ui.ActionRow()
                for t in types[i:i + 5]:
                    row.add_item(_button("open", t["id"], t["name"][:80],
                                         BUTTON_STYLES.get(t.get("button_style"), discord.ButtonStyle.primary),
                                         emoji=t.get("emoji"), arg=lang_arg))
                container.add_item(row)
    else:
        container.add_item(_text("-# Aucun type de ticket n'est configuré pour ce panel."))

    if panel.get("footer"):
        container.add_item(_text(f"-# {panel['footer']}"))
    if selector:
        container.add_item(ui.Separator(visible=False))
        container.add_item(language_select(panel["id"], settings))
    return _view(container)


# ---------------------------------------------------------------- ticket control message

def ticket_view(ticket: dict, ttype: dict | None, owner: discord.abc.User | None, settings: dict,
                welcome: str, mentions: str | None = None) -> ui.LayoutView:
    lang = ticket.get("language") or settings["default_language"]

    def tr(key: str, **kw) -> str:
        return i18n.t(settings, lang, key, **kw)

    ltype = i18n.localize_type(ttype, lang) or {}
    color = parse_color(ltype.get("color") or settings["accent_color"])
    emoji = ltype.get("emoji") or ":fev_ticket:"
    type_name = ltype.get("name", "Ticket")
    tid = ticket["id"]

    container = ui.Container(accent_colour=color)
    header = _text(f"## {emoji} Ticket #{ticket['number']:04d} — {type_name}\n{welcome}")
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
        container.add_item(_text("\n".join(blocks)[:3000]))

    container.add_item(ui.Separator())
    prio = ticket.get("priority") or "normal"
    p_emoji = PRIORITIES.get(prio, PRIORITIES["normal"])[0]
    claimed = f"<@{ticket['claimed_by']}>" if ticket.get("claimed_by") else tr("nobody")
    status = (f"**{tr('opened_by')}** <@{ticket['owner_id']}> • {ts(ticket['created_at'], 'R')}\n"
              f"**{tr('claimed_by')}** {claimed}\n"
              f"**{tr('priority')}** {p_emoji} {tr('prio_' + prio)}")
    if len(settings["languages"]) > 1:
        status += f"\n**{tr('language')}** {i18n.label(lang)}"
    roblox = ticket.get("roblox") or {}
    if roblox.get("status"):
        status += "\n" + roblox_line(roblox, settings, lang)
    container.add_item(_text(status))

    row = ui.ActionRow()
    if ticket.get("claimed_by"):
        row.add_item(_button("unclaim", tid, tr("btn_unclaim"), discord.ButtonStyle.secondary, "↩️"))
    else:
        row.add_item(_button("claim", tid, tr("btn_claim"), discord.ButtonStyle.success, "🙋"))
    row.add_item(_button("close", tid, tr("btn_close"), discord.ButtonStyle.danger, "🔒"))
    if settings.get("closerequest_enabled", True):
        row.add_item(_button("creq", tid, tr("btn_close_request"), discord.ButtonStyle.secondary, "📨"))
    if roblox.get("status"):
        row.add_item(_button("rblx", tid, tr("btn_roblox"), discord.ButtonStyle.secondary, "🔄"))
    container.add_item(row)
    container.add_item(_text(f"-# {tr('ticket_footer')}"))

    items: list[ui.Item] = []
    if mentions:
        items.append(_text(mentions))
    items.append(container)
    return _view(*items)


def close_request_view(ticket: dict, requester: discord.abc.User, text: str, settings: dict) -> ui.LayoutView:
    """The staff member `requester` proposes to close; the buttons carry its id (they survive a restart)."""
    lang = ticket.get("language")
    tid = ticket["id"]
    container = ui.Container(
        _text(f"### :fev_bell: {i18n.t(settings, lang, 'close_request_title')}\n{text}"),
        ui.ActionRow(
            _button("creqok", tid, i18n.t(settings, lang, "btn_accept_close"), discord.ButtonStyle.danger, "🔒",
                    arg=requester.id),
            _button("creqno", tid, i18n.t(settings, lang, "btn_deny_close"), discord.ButtonStyle.secondary, "✖️",
                    arg=requester.id),
        ),
        _text(f"-# {i18n.t(settings, lang, 'close_request_footer', staff=str(requester))}"),
        accent_colour=COLOR_WARN,
    )
    return _view(container)


def roblox_line(result: dict, settings: dict, lang: Optional[str]) -> str:
    """One line describing a Roblox group check (see core/roblox.py), in `lang`."""
    status = result.get("status")
    typed = discord.utils.escape_markdown(discord.utils.escape_mentions(str(result.get("name") or "?")))
    name = f"[{typed}]({user_url(result['user_id'])})" if result.get("user_id") else typed
    group = result.get("group_name") or "Roblox"
    if result.get("group_id"):
        group = f"[{discord.utils.escape_markdown(group)}]({group_url(result['group_id'])})"
    key = {"member": "roblox_member", "not_member": "roblox_not_member", "not_found": "roblox_not_found"}.get(
        status, "roblox_error")
    return i18n.t(settings, lang, key, name=name, group=group, role=result.get("role") or "—")


def archived_view(ticket: dict, closer_id: int | None, reason: str | None) -> ui.LayoutView:
    tid = ticket["id"]
    container = ui.Container(
        _text(
            f"### :fev_shield: Ticket #{ticket['number']:04d} fermé et archivé\n"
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
        _text("-# Ce salon n'est visible que par les administrateurs. Seuls eux peuvent réouvrir."),
        accent_colour=COLOR_MUTED,
    )
    return _view(container)


def delete_confirm_view(ticket: dict) -> ui.LayoutView:
    return _view(ui.Container(
        _text(f"### :fev_delete: Supprimer définitivement le ticket #{ticket['number']:04d} ?\n"
                       "Le salon sera supprimé. La transcription reste disponible sur le dashboard."),
        ui.ActionRow(_button("delok", ticket["id"], "Confirmer la suppression", discord.ButtonStyle.danger)),
        accent_colour=COLOR_ERR,
    ))


def dm_close_view(text: str, file_name: str | None, guild: discord.Guild, settings: dict,
                  lang: Optional[str]) -> ui.LayoutView:
    container = ui.Container(accent_colour=COLOR_INFO)
    header = _text(f"### {i18n.t(settings, lang, 'dm_title', guild=guild.name)}\n{text}")
    if guild.icon:
        container.add_item(ui.Section(header, accessory=ui.Thumbnail(guild.icon.url)))
    else:
        container.add_item(header)
    if file_name:
        container.add_item(ui.File(f"attachment://{file_name}"))
        container.add_item(_text(f"-# {i18n.t(settings, lang, 'dm_download')}"))
    return _view(container)


def rating_view(ticket: dict, text: str, settings: dict) -> ui.LayoutView:
    row = ui.ActionRow(*[
        _button("rate", ticket["id"], "⭐" * n, discord.ButtonStyle.secondary, arg=n) for n in range(1, 6)
    ])
    title = i18n.t(settings, ticket.get("language"), "rating_title")
    return _view(ui.Container(_text(f"### {title}\n{text}"), row, accent_colour=COLOR_WARN))


def translation_view(text: str, source: Optional[str], target: str, settings: dict) -> ui.LayoutView:
    """Compact Components V2 card posted as a reply under the translated message."""
    src = LANGUAGES.get(source or "", ("🏳️", (source or "?").upper()))[0]
    dst = LANGUAGES.get(target, ("🏳️", target))[0]
    header = f"-# 🌐 {src} → {dst} · {i18n.t(settings, target, 'auto_translation')}"
    return _view(ui.Container(_text(f"{header}\n{text}"[:3900]), accent_colour=COLOR_MUTED))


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
