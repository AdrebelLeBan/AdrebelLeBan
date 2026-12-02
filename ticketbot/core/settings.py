"""Default guild settings.

Every value here can be overridden per guild from the web dashboard.
Settings are stored as a JSON blob and merged with these defaults on read,
so adding a new option never requires a migration.
Texts live in core/i18n.py; per-guild overrides are stored in `messages_i18n[lang][key]`.
"""
from __future__ import annotations

import copy

from .i18n import ALL_KEYS, LANGUAGES

DEFAULT_SETTINGS: dict = {
    # Roles
    "staff_role_ids": [],          # global staff (can see/handle every ticket type)
    "admin_role_ids": [],          # admins: archives, reopen, delete (+ anyone with Administrator)
    # Channels
    "archive_category_ids": [],    # closed tickets are moved here (several = overflow when 50 channels)
    "log_channel_id": None,        # every ticket/blacklist action
    "transcript_channel_id": None,  # copy of each transcript
    # Languages
    "languages": ["fr"],           # languages offered to members
    "default_language": "fr",      # panel, logs, archives and fallback language
    "auto_detect_language": True,  # use the member's Discord language when it is enabled
    "language_selector": True,     # 🌐 select menu on panels (when 2+ languages)
    "language_role_ids": {},       # {"en": [role ids]} staff added + pinged for tickets in that language
    # Automatic translation (engine configured in .env by the bot owner)
    "translation_enabled": False,
    "staff_language": "fr",                # language the staff reads and writes
    "translate_member_to_staff": True,     # member messages -> staff language
    "translate_staff_to_member": True,     # staff messages -> ticket language
    "translation_only_if_different": True,  # skip tickets already in the staff language
    "translation_ignore_prefix": "!nt",    # messages starting with this are never translated
    "translation_min_chars": 3,            # minimum number of letters
    "translation_daily_char_limit": 0,     # 0 = unlimited (protects your API bill)
    # Roblox group: tickets whose form asks for a « … Roblox … » username show whether the member is in it
    "roblox_group_id": None,
    # Behaviour
    "max_open_tickets": 1,
    "channel_name_template": "{type}-{number}",
    "closed_name_template": "ferme-{number}",
    "voice_stay": True,            # the bot stays in a voice channel
    "voice_channel_id": None,      # None = the voice channel at the very top of the server
    "accent_color": "#5865F2",
    "close_reason_required": False,
    "dm_transcript": True,
    "dm_on_blacklist": True,
    "claim_lock": False,           # after a claim, other staff can read but not write
    "closerequest_enabled": True,     # /closerequest: the staff proposes, the member who opened the ticket answers
    "ping_staff_on_open": True,
    "rating_enabled": True,
    "inactivity_hours": 0,         # 0 = disabled. Warning after N hours without message
    "inactivity_grace_hours": 12,  # auto-close N hours after the warning
    "delete_archived_after_days": 0,  # 0 = keep archived channels forever
    "messages_i18n": {},           # {"en": {"welcome": "..."}} custom texts
}


def merge_settings(stored: dict | None) -> dict:
    """Return defaults overlaid with the stored values, sanitised."""
    result = copy.deepcopy(DEFAULT_SETTINGS)
    if not stored:
        return result
    stored = dict(stored)
    if "allow_member_closerequest" in stored:   # renamed when the flow was reversed (staff proposes, member answers)
        stored.setdefault("closerequest_enabled", stored["allow_member_closerequest"])
    # v1 -> v2: the old single-language "messages" were French
    legacy = stored.pop("messages", None)
    if isinstance(legacy, dict) and "messages_i18n" not in stored:
        stored["messages_i18n"] = {"fr": legacy}
    for key, value in stored.items():
        if key in DEFAULT_SETTINGS:
            result[key] = value

    langs = [code for code in result["languages"] if code in LANGUAGES] or ["fr"]
    if result["default_language"] not in LANGUAGES:
        result["default_language"] = langs[0]
    if result["staff_language"] not in LANGUAGES:
        result["staff_language"] = result["default_language"]
    if result["default_language"] not in langs:
        langs.insert(0, result["default_language"])
    result["languages"] = langs
    try:   # group id: a positive integer or nothing
        result["roblox_group_id"] = int(result["roblox_group_id"]) or None if result["roblox_group_id"] else None
    except (TypeError, ValueError):
        result["roblox_group_id"] = None
    result["language_role_ids"] = {
        code: [int(r) for r in ids] for code, ids in (result.get("language_role_ids") or {}).items()
        if code in LANGUAGES and isinstance(ids, list)
    }
    result["messages_i18n"] = {
        code: {k: v for k, v in texts.items() if k in ALL_KEYS and isinstance(v, str) and v.strip()}
        for code, texts in (result.get("messages_i18n") or {}).items()
        if code in LANGUAGES and isinstance(texts, dict)
    }
    return result
