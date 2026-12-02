"""Bundled configuration presets: ticket types, panel and settings filled in one go.

A preset is a JSON file in `presets/`. Applying one is conservative by design:
  - nothing is ever deleted;
  - the choices that depend on the server itself (staff / admin roles, log and transcript channels, archive
    categories, language roles) are never overwritten;
  - a ticket type with the same name as one of the preset is updated (not duplicated), and the existing panel
    is updated instead of creating a second one.
It can be applied from the dashboard (Préréglages) or once at startup by dropping `data/apply_preset.txt`
(content: the preset name, optionally followed by a guild id, parts: settings messages types panel,
and/or fill="<type name>" to complete a hand-made type from the preset's `fill_types`).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shlex
import unicodedata
from typing import TYPE_CHECKING, Optional

import discord

from .settings import DEFAULT_SETTINGS

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.preset")

PRESET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "presets")
NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
PROTECTED_SETTINGS = {
    "staff_role_ids", "admin_role_ids", "archive_category_ids", "log_channel_id",
    "transcript_channel_id", "language_role_ids",
}
TYPE_FIELDS = ("name", "emoji", "description", "button_style", "color", "welcome_message", "questions", "translations")
PANEL_FIELDS = ("title", "description", "mode", "placeholder", "footer", "translations")


def load_preset(name: str) -> Optional[dict]:
    if not NAME_RE.match(name or ""):
        return None
    path = os.path.join(PRESET_DIR, f"{name}.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        log.error("Préréglage %s illisible : %s", name, exc)
        return None
    data.setdefault("meta", {})["name"] = name
    return data


def list_presets() -> list[dict]:
    out = []
    try:
        names = sorted(f[:-5] for f in os.listdir(PRESET_DIR) if f.endswith(".json"))
    except OSError:
        return out
    for name in names:
        preset = load_preset(name)
        if preset:
            meta = preset["meta"]
            out.append({"name": name, "title": meta.get("title", name), "description": meta.get("description", ""),
                        "types": [t["name"] for t in preset.get("types", [])],
                        "languages": (preset.get("settings") or {}).get("languages", [])})
    return out


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()


def _words(text: str) -> str:
    """'🎫 Ticket・Travaux' -> 'ticket travaux' (emojis and punctuation dropped)."""
    return re.sub(r"[^a-z0-9]+", " ", _norm(text)).strip()


def category_named(guild: discord.Guild, wanted: str) -> Optional[discord.CategoryChannel]:
    """The server's category whose name is exactly `wanted` (ignoring case, emojis, accents). Unique matches only."""
    found = [c for c in guild.categories if _words(c.name) == _words(wanted)]
    return found[0] if len(found) == 1 else None


def detect_categories(guild: discord.Guild) -> tuple[Optional[discord.CategoryChannel],
                                                   Optional[discord.CategoryChannel], list[str]]:
    """Find the server's own ticket / archive categories by name. Only an unambiguous match is used."""
    notes: list[str] = []
    archive = [c for c in guild.categories if any(w in _norm(c.name) for w in ("archiv", "ferme", "clos"))]
    tickets = [c for c in guild.categories if "ticket" in _norm(c.name) and c not in archive
               and not any(w in _norm(c.name) for w in ("log", "transcript"))]

    def pick(found, label):
        if len(found) == 1:
            return found[0]
        notes.append(f"catégorie {label} : " + ("aucune trouvée" if not found else
                                               f"plusieurs possibles ({', '.join(c.name for c in found)})"))
        return None
    return pick(tickets, "de tickets"), pick(archive, "d'archives"), notes


ALL_PARTS = ("settings", "messages", "roblox", "types", "panel")


async def apply_preset(bot: "TicketBot", guild: discord.Guild, preset: dict,
                       parts: Optional[set[str] | list[str]] = None) -> list[str]:
    """Apply `preset` (or only some `parts` of it: settings, messages, types, panel) to `guild`.
    Returns a human readable report (French)."""
    parts = (set(parts) & set(ALL_PARTS)) if parts else set(ALL_PARTS)
    db = bot.db
    report: list[str] = []
    name = preset.get("meta", {}).get("name", "?")
    ticket_cat, archive_cat, notes = detect_categories(guild)

    # ---- settings + messages (never the server-specific choices)
    settings = dict(await db.get_settings(guild.id))
    applied: list[str] = []
    if "settings" in parts:
        applied = [k for k in preset.get("settings", {}) if k in DEFAULT_SETTINGS and k not in PROTECTED_SETTINGS]
        for key in applied:
            settings[key] = preset["settings"][key]
        if archive_cat and not settings.get("archive_category_ids"):
            settings["archive_category_ids"] = [archive_cat.id]
            report.append(f"Catégorie d'archives : « {archive_cat.name} » (détectée)")
    if "roblox" in parts and (preset.get("roblox") or {}).get("group_id"):
        group_id = int(preset["roblox"]["group_id"])
        info = await bot.roblox.group_info(group_id)   # only stored when Roblox confirms the group exists
        if info:
            settings["roblox_group_id"] = group_id
            members = f", {info['memberCount']} membres" if info.get("memberCount") is not None else ""
            report.append(f"Groupe Roblox : « {info['name']} » (ID {group_id}{members}) — vérification des pseudos activée")
        else:
            report.append(f"Groupe Roblox {group_id} : introuvable chez Roblox (ID incorrect ou Roblox injoignable) — non appliqué")
    if "messages" in parts and preset.get("messages"):
        count = 0
        for lang, texts in preset["messages"].items():
            merged = dict(settings.get("messages_i18n", {}).get(lang, {}))
            merged.update(texts)
            settings.setdefault("messages_i18n", {})[lang] = merged
            count += len(texts)
        report.append(f"Messages : {count} textes remplis ({', '.join(l.upper() for l in preset['messages'])})")
    if parts & {"settings", "messages", "roblox"}:
        await db.save_settings(guild.id, settings)
    settings = await db.get_settings(guild.id)
    if "settings" in parts:
        report.append(f"Réglages : {len(applied)} appliqués — langues {', '.join(settings['languages'])}, "
                      f"traduction automatique {'activée' if settings['translation_enabled'] else 'désactivée'}")

    # ---- ticket types (matched by name)
    existing = {t["name"].casefold(): t for t in await db.get_types(guild.id)}
    type_ids: list[int] = []
    if "types" in parts:
        created, updated, mapping = [], [], []
        for position, spec in enumerate(preset.get("types", [])):
            values = {k: spec[k] for k in TYPE_FIELDS if k in spec}
            values.update(position=position, enabled=1)
            # the server's own category for this type: by the exact name the preset expects, else the only « ticket » one
            category = category_named(guild, spec["category"]) if spec.get("category") else None
            category = category or ticket_cat
            current = existing.get(spec["name"].casefold())
            if current:
                if category and not current["discord_category_ids"]:
                    values["discord_category_ids"] = [category.id]
                    mapping.append(f"{spec['name']} → {category.name}")
                await db.update_type(current["id"], **values)
                type_ids.append(current["id"])
                updated.append(spec["name"])
            else:
                if category:
                    values["discord_category_ids"] = [category.id]
                    mapping.append(f"{spec['name']} → {category.name}")
                type_ids.append(await db.create_type(guild.id, **values))
                created.append(spec["name"])
        if created:
            report.append("Types créés : " + ", ".join(created))
        if updated:
            report.append("Types mis à jour : " + ", ".join(updated))
        if mapping:
            report.append("Catégories Discord reprises : " + " ; ".join(mapping))
    else:   # the panel can still list the types that already exist
        type_ids = [existing[t["name"].casefold()]["id"] for t in preset.get("types", []) if t["name"].casefold() in existing]

    # ---- panel (the existing one is updated, never duplicated)
    spec = preset.get("panel")
    if spec and "panel" in parts:
        values = {k: spec[k] for k in PANEL_FIELDS if k in spec}
        panels = await db.get_panels(guild.id)
        if panels:
            panel = panels[0]
            ids = type_ids + [i for i in panel["type_ids"] if i not in type_ids]
            await db.update_panel(panel["id"], type_ids=ids, **values)
            report.append(f"Panel #{panel['id']} mis à jour" + (" (publié : le message Discord est actualisé)"
                                                                  if panel["message_id"] else " (pas encore publié)"))
        else:
            pid = await db.create_panel(guild.id, type_ids=type_ids, **values)
            report.append(f"Panel #{pid} créé (à publier depuis le dashboard : Panels)")

    if parts & {"settings", "types", "panel"}:
        try:
            await bot.tickets.refresh_panels(guild.id)
        except Exception:  # noqa: BLE001 - the data is saved; the panel can be republished by hand
            log.exception("Actualisation des panels impossible")

    await db.log(guild.id, "preset", None, None, f"{name}: {','.join(sorted(parts))}")

    # ---- what is left to the owner
    if "settings" in parts or "types" in parts:
        todo = []
        if not settings["staff_role_ids"]:
            todo.append("rôles staff")
        if not settings["admin_role_ids"]:
            todo.append("rôles admin")
        if not settings["log_channel_id"]:
            todo.append("salon de logs")
        if not settings["archive_category_ids"]:
            todo.append("catégorie d'archives")
        nocat = [t["name"] for t in await db.get_types(guild.id) if not t["discord_category_ids"]]
        if nocat:   # the bot then creates a category by itself at the first ticket
            report.extend(notes)
            report.append("Types sans catégorie Discord (le bot en créera une au premier ticket) : " + ", ".join(nocat))
        elif notes:
            report.extend(n for n in notes if "archives" in n)
        if todo:
            report.append("À régler dans Paramètres : " + ", ".join(todo))
    return report


async def fill_missing_type(bot: "TicketBot", guild: discord.Guild, spec: dict) -> list[str]:
    """Complete a ticket type created by hand, filling ONLY what is still empty (welcome message, description,
    emoji, form, translations). Name, categories, roles, colour, button style and position are never touched."""
    db = bot.db
    current = next((t for t in await db.get_types(guild.id) if t["name"].casefold() == spec["name"].casefold()), None)
    if current is None:
        return [f"Type « {spec['name']} » introuvable : crée-le d'abord dans le dashboard (Types de tickets)."]
    values: dict = {}
    done: list[str] = []
    for key, label in (("emoji", "emoji"), ("description", "description"), ("welcome_message", "message d'accueil")):
        if spec.get(key) and not (current.get(key) or "").strip():
            values[key] = spec[key]
            done.append(label)
    filled_questions = bool(spec.get("questions")) and not current.get("questions")
    if filled_questions:
        values["questions"] = spec["questions"]
        done.append(f"formulaire ({len(spec['questions'])} questions)")
    translations = {code: dict(tr) for code, tr in (current.get("translations") or {}).items()}
    for code, tr in (spec.get("translations") or {}).items():
        mine, added = dict(translations.get(code, {})), []
        for key in ("name", "description", "welcome_message"):
            if tr.get(key) and not (mine.get(key) or "").strip():
                mine[key] = tr[key]
                added.append(key)
        # translated questions only make sense next to the questions they translate: only when we wrote those too
        if filled_questions and tr.get("questions") and not mine.get("questions"):
            mine["questions"] = tr["questions"]
            added.append("questions")
        if added:
            translations[code] = mine
            done.append(f"traduction {code.upper()} ({', '.join(added)})")
    if translations != (current.get("translations") or {}):
        values["translations"] = translations
    report: list[str] = []
    if values:
        await db.update_type(current["id"], **values)
        await db.log(guild.id, "type_filled", None, None, f"{current['name']}: {', '.join(values)}")
        report.append(f"Type « {current['name']} » complété : " + ", ".join(done))
        try:
            await bot.tickets.refresh_panels(guild.id)
        except Exception:  # noqa: BLE001
            log.exception("Actualisation des panels impossible")
    else:
        report.append(f"Type « {current['name']} » : rien à compléter (tout est déjà rempli)")
    if not any(current["id"] in p["type_ids"] for p in await db.get_panels(guild.id)):
        report.append(f"Attention : « {current['name']} » n'est dans aucun panel, personne ne peut l'ouvrir "
                      f"(dashboard › Panels › coche-le).")
    return report


async def apply_pending(bot: "TicketBot") -> None:
    """One-shot startup hook: data/apply_preset.txt = « <preset> [guild id] ». The file is consumed."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "apply_preset.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            parts = shlex.split(f.read())   # quotes allowed: fill="Support Bosseur"
        name = parts[0] if parts else ""
        guild_id = next((int(x) for x in parts[1:] if x.isdigit()), None)
        only = {x for x in parts[1:] if x in ALL_PARTS} or None
        fills = [x.split("=", 1)[1] for x in parts[1:] if x.startswith("fill=")]
        preset = load_preset(name)
        guilds = [bot.get_guild(guild_id)] if guild_id else list(bot.guilds)
        if not preset:
            raise ValueError(f"préréglage « {name} » introuvable")
        if len(guilds) != 1 or guilds[0] is None:
            raise ValueError("le bot doit être sur un seul serveur, ou l'ID du serveur doit figurer dans le fichier")
        log.info("Application du préréglage « %s » sur %s…", name, guilds[0].name)
        if only or not fills:   # « fill=… » alone completes those types and applies nothing else
            for line in await apply_preset(bot, guilds[0], preset, only):
                log.info("[préréglage] %s", line)
        for wanted in fills:
            spec = next((t for t in preset.get("fill_types", []) if t["name"].casefold() == wanted.casefold()), None)
            lines = await fill_missing_type(bot, guilds[0], spec) if spec else [
                f"« {wanted} » : aucun modèle dans le préréglage (modèles : {', '.join(t['name'] for t in preset.get('fill_types', [])) or 'aucun'})"]
            for line in lines:
                log.info("[préréglage] %s", line)
        os.replace(path, path + ".done")
        log.info("Préréglage « %s » appliqué.", name)
    except Exception as exc:  # noqa: BLE001 - never block the bot start
        log.error("Préréglage non appliqué : %s", exc)
        try:
            os.replace(path, path + ".failed")
        except OSError:
            pass


async def add_extra_panels(bot: "TicketBot", guild: discord.Guild, preset: dict, channel_id: int | None = None) -> list[str]:
    """`extra_panels` of a preset: each one = a ticket type + a panel that lists ONLY that type (e.g. the panel of a game).
    Created when missing, never overwritten. With `channel_id` the panel is published there (if it is not already)."""
    db, report = bot.db, []
    for spec in preset.get("extra_panels", []):
        tspec, pspec = spec["type"], spec["panel"]
        types = {t["name"].casefold(): t for t in await db.get_types(guild.id)}
        current = types.get(tspec["name"].casefold())
        if current:
            type_id = current["id"]
            report.append(f"Type « {tspec['name']} » : déjà présent (inchangé)")
        else:
            values = {k: tspec[k] for k in TYPE_FIELDS if k in tspec}
            values.update(position=len(types), enabled=1)
            type_id = await db.create_type(guild.id, **values)
            report.append(f"Type « {tspec['name']} » créé (sa catégorie Discord sera créée à l'ouverture du premier ticket)")
        panels = await db.get_panels(guild.id)
        panel = next((p for p in panels if p["title"] == pspec["title"]), None)
        if panel is None:
            values = {k: pspec[k] for k in PANEL_FIELDS if k in pspec}
            pid = await db.create_panel(guild.id, type_ids=[type_id], **values)
            report.append(f"Panel « {pspec['title']} » créé (#{pid}) — il ne contient que ce type")
        else:
            pid = panel["id"]
            report.append(f"Panel « {pspec['title']} » : déjà présent (#{pid}, inchangé)")
        panel = await db.get_panel(pid)
        if channel_id and not panel["message_id"]:
            await bot.tickets.publish_panel(pid, channel_id)
            report.append(f"Panel #{pid} publié dans <#{channel_id}>")
        elif not panel["message_id"]:
            report.append(f"Panel #{pid} pas encore publié : choisis son salon (dashboard › Panels) ou donne-moi le salon")
    return report


async def run_add_panel(bot: "TicketBot") -> None:
    """`data/add_panel.txt`: `malheur` or `malheur channel=<id du salon>`."""
    path = os.path.join(os.path.dirname(os.path.abspath(bot.db.path)), "add_panel.txt")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            tokens = shlex.split(f.read())
        os.replace(path, path + ".done")
        preset = load_preset(tokens[0] if tokens else "")
        if not preset:
            raise ValueError("préréglage introuvable")
        if len(bot.guilds) != 1:
            raise ValueError("le bot doit être sur un seul serveur")
        opt = {t.split("=", 1)[0]: t.split("=", 1)[1] for t in tokens[1:] if "=" in t}
        channel = int(opt["channel"]) if opt.get("channel", "").isdigit() else None
        for line in await add_extra_panels(bot, bot.guilds[0], preset, channel):
            log.info("[panel] %s", line)
    except Exception as exc:  # noqa: BLE001
        log.error("Ajout du panel impossible : %s", exc)
