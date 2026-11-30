"""Default guild settings and message templates.

Every value here can be overridden per guild from the web dashboard.
Settings are stored as a JSON blob and merged with these defaults on read,
so adding a new option never requires a migration.
"""
from __future__ import annotations

import copy

DEFAULT_MESSAGES: dict[str, str] = {
    "welcome": (
        "Bonjour {user} 👋\n"
        "Merci d'avoir ouvert un ticket **{type}**. Un membre de l'équipe va te répondre au plus vite.\n"
        "Explique ta demande le plus précisément possible (captures d'écran bienvenues)."
    ),
    "claimed": "🙋 Ce ticket est désormais pris en charge par {staff}.",
    "unclaimed": "↩️ {staff} ne prend plus en charge ce ticket. Il est de nouveau disponible.",
    "close_request": (
        "📨 {user} souhaite fermer ce ticket.\n**Raison :** {reason}\n"
        "Un membre du staff doit valider la fermeture."
    ),
    "close_request_denied": "❌ La demande de fermeture a été refusée par {staff}.",
    "blacklisted": (
        "⛔ Tu ne peux pas ouvrir de ticket : tu es blacklisté du support.\n"
        "**Raison :** {reason}\n**Expiration :** {expires}"
    ),
    "limit_reached": "⚠️ Tu as atteint la limite de **{max}** ticket(s) ouvert(s) : {channels}",
    "missing_role": "🔒 Tu n'as pas le rôle requis pour ouvrir ce type de ticket.",
    "opened_ephemeral": "✅ Ton ticket a été créé : {channel}",
    "dm_close": (
        "Ton ticket **#{number}** ({type}) sur **{guild}** a été fermé par {staff}.\n"
        "**Raison :** {reason}\n"
        "La transcription complète de la conversation est jointe à ce message."
    ),
    "dm_blacklist": (
        "⛔ Tu as été blacklisté du système de tickets de **{guild}**.\n"
        "**Raison :** {reason}\n**Expiration :** {expires}"
    ),
    "dm_unblacklist": "✅ Tu n'es plus blacklisté du système de tickets de **{guild}**.",
    "inactivity_warning": (
        "⏰ {user}, ce ticket est inactif depuis un moment. "
        "Sans réponse de ta part, il sera fermé automatiquement {when}."
    ),
    "rating_prompt": "Comment évalues-tu l'aide reçue pour le ticket **#{number}** ?",
    "rating_thanks": "Merci pour ton retour ! ⭐ {rating}/5",
}

DEFAULT_SETTINGS: dict = {
    # Roles
    "staff_role_ids": [],          # global staff (can see/handle every ticket type)
    "admin_role_ids": [],          # admins: archives, reopen, delete (+ anyone with Administrator)
    # Channels
    "archive_category_ids": [],    # closed tickets are moved here (several = overflow when 50 channels)
    "log_channel_id": None,        # every ticket/blacklist action
    "transcript_channel_id": None,  # copy of each transcript
    # Behaviour
    "max_open_tickets": 1,
    "channel_name_template": "{type}-{number}",
    "closed_name_template": "ferme-{number}",
    "accent_color": "#5865F2",
    "close_reason_required": False,
    "dm_transcript": True,
    "dm_on_blacklist": True,
    "claim_lock": False,           # after a claim, other staff can read but not write
    "allow_member_closerequest": True,
    "ping_staff_on_open": True,
    "rating_enabled": True,
    "inactivity_hours": 0,         # 0 = disabled. Warning after N hours without message
    "inactivity_grace_hours": 12,  # auto-close N hours after the warning
    "delete_archived_after_days": 0,  # 0 = keep archived channels forever
    "messages": copy.deepcopy(DEFAULT_MESSAGES),
}


def merge_settings(stored: dict | None) -> dict:
    """Return defaults overlaid with the stored values (deep for `messages`)."""
    result = copy.deepcopy(DEFAULT_SETTINGS)
    if not stored:
        return result
    for key, value in stored.items():
        if key == "messages" and isinstance(value, dict):
            result["messages"].update({k: v for k, v in value.items() if k in DEFAULT_MESSAGES and v})
        elif key in DEFAULT_SETTINGS:
            result[key] = value
    return result


MESSAGE_LABELS: dict[str, tuple[str, str]] = {
    "welcome": ("Message d'accueil", "{user} {type} {number} {guild}"),
    "claimed": ("Ticket claim", "{staff} {user} {number}"),
    "unclaimed": ("Ticket unclaim", "{staff} {user} {number}"),
    "close_request": ("Demande de fermeture (/closerequest)", "{user} {reason}"),
    "close_request_denied": ("Demande de fermeture refusée", "{staff}"),
    "blacklisted": ("Membre blacklisté qui tente d'ouvrir", "{reason} {expires}"),
    "limit_reached": ("Limite de tickets atteinte", "{max} {channels}"),
    "missing_role": ("Rôle requis manquant", ""),
    "opened_ephemeral": ("Confirmation d'ouverture", "{channel}"),
    "dm_close": ("MP de fermeture (avec transcription)", "{number} {type} {guild} {staff} {reason}"),
    "dm_blacklist": ("MP de blacklist", "{guild} {reason} {expires}"),
    "dm_unblacklist": ("MP de fin de blacklist", "{guild}"),
    "inactivity_warning": ("Avertissement d'inactivité", "{user} {when}"),
    "rating_prompt": ("Demande d'avis", "{number}"),
    "rating_thanks": ("Remerciement avis", "{rating}"),
}
