"""Web dashboard (aiohttp) running in the same event loop as the bot.

Auth: Discord OAuth2 (scope `identify`). Access is computed live from the bot's
member cache: admins of a guild (Administrator / Manage Server / admin roles)
get full access, staff members get the tickets & blacklist pages.
"""
from __future__ import annotations

import datetime as dt
import functools
import logging
import os
import secrets
from typing import TYPE_CHECKING
from urllib.parse import quote, urlencode

import aiohttp
import aiohttp_jinja2
import discord
import jinja2
from aiohttp import web

from core import layouts
from core.config import config
from core.layouts import PRIORITIES
from core.service import TicketError
from core import i18n, presence as presence_mod, presets as presets_mod
from core.i18n import LANGUAGES, MESSAGE_KEYS, MESSAGE_LABELS, UI_KEYS
from core.settings import DEFAULT_SETTINGS
from core.utils import human_duration, is_admin, is_any_staff

if TYPE_CHECKING:
    from core.bot import TicketBot

log = logging.getLogger("tickets.web")
HERE = os.path.dirname(os.path.abspath(__file__))
SESSION_COOKIE = "tb_session"
SESSION_TTL = 7 * 86400
DISCORD_API = "https://discord.com/api/v10"
BOT_PERMISSIONS = (16 | 64 | 1024 | 2048 | 8192 | 16384 | 32768 | 65536 | 262144 | 268435456)

routes = web.RouteTableDef()


# =================================================================== helpers

def bot_of(request: web.Request) -> "TicketBot":
    return request.app["bot"]


def redirect(location: str, msg: str | None = None, error: bool = False) -> web.HTTPFound:
    if msg:
        location += ("&" if "?" in location else "?") + urlencode({"error" if error else "msg": msg})
    return web.HTTPFound(location)


async def access_level(bot: "TicketBot", user_id: int, guild: discord.Guild) -> str | None:
    if user_id in config.OWNER_IDS:
        return "admin"
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.HTTPException:
            return None
    settings = await bot.db.get_settings(guild.id)
    if is_admin(member, settings) or member.guild_permissions.manage_guild:
        return "admin"
    if is_any_staff(member, settings, await bot.db.get_types(guild.id)):
        return "staff"
    return None


def login_required(handler):
    @functools.wraps(handler)
    async def wrapper(request: web.Request):
        if not request.get("user"):
            raise web.HTTPFound("/login")
        return await handler(request)
    return wrapper


def guild_page(level: str = "admin"):
    """Load guild + check the visitor's access level."""
    def deco(handler):
        @functools.wraps(handler)
        @login_required
        async def wrapper(request: web.Request):
            bot = bot_of(request)
            try:
                guild = bot.get_guild(int(request.match_info["gid"]))
            except ValueError:
                guild = None
            if guild is None:
                raise web.HTTPNotFound(text="Serveur introuvable (le bot n'y est pas ?)")
            user_level = await access_level(bot, request["user"]["user_id"], guild)
            if user_level is None or (level == "admin" and user_level != "admin"):
                return await render("error.html", request, {
                    "code": 403, "message": "Tu n'as pas accès à cette page sur ce serveur."}, status=403)
            request["guild"], request["level"] = guild, user_level
            return await handler(request, guild)
        return wrapper
    return deco


def form_ids(data, key: str) -> list[int]:
    return [int(v) for v in data.getall(key, []) if str(v).isdigit()]


def form_id(data, key: str, guild: discord.Guild | None = None) -> int | None:
    """Exact Discord snowflake from a form field (never through float / a clamp: IDs are ~1.4e18).

    With `guild`, the ID must be a channel of that guild, so a forged form cannot point to another server."""
    value = str(data.get(key) or "").strip()
    if not value.isdigit() or len(value) > 20:
        return None
    snowflake = int(value)
    if guild is not None and guild.get_channel(snowflake) is None:
        return None
    return snowflake


def form_int(data, key: str, default: int = 0, lo: int = 0, hi: int = 10 ** 9) -> int:
    try:
        return max(lo, min(hi, int(float(data.get(key, default) or default))))
    except ValueError:
        return default


def form_float(data, key: str, default: float = 0, lo: float = 0, hi: float = 10 ** 6) -> float:
    try:
        return max(lo, min(hi, float(data.get(key, default) or default)))
    except ValueError:
        return default


def form_str(data, key: str, limit: int = 1000) -> str:
    return (data.get(key) or "").strip()[:limit]


def form_color(data, key: str) -> str | None:
    value = form_str(data, key, 7)
    return value if value.startswith("#") and len(value) == 7 else None


def guild_lists(guild: discord.Guild) -> dict:
    roles = [r for r in reversed(guild.roles) if not r.is_default() and not r.managed]
    return {
        "roles": roles,
        "text_channels": sorted(guild.text_channels, key=lambda c: (c.category.position if c.category else -1, c.position)),
        "categories": sorted(guild.categories, key=lambda c: c.position),
    }


# =================================================================== middlewares

async def render(name: str, request: web.Request, context: dict | None = None, *, status: int = 200) -> web.Response:
    """Render a template with the shared context (user, guild, level, helpers).

    The shared context MUST be computed here, at render time: aiohttp_jinja2 context processors run in a
    middleware *before* the handler, i.e. before the guild and the visitor's access level are known.
    """
    ctx = await context_processor(request)
    ctx.update(context or {})
    return aiohttp_jinja2.render_template(name, request, ctx, status=status)


@web.middleware
async def session_middleware(request: web.Request, handler):
    request["user"] = None
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        request["user"] = await bot_of(request).db.get_session(token)
    if request.method == "POST" and request.path not in ("/callback",):
        data = await request.post()
        if not request["user"] or not secrets.compare_digest(str(data.get("csrf", "")), request["user"]["csrf"]):
            return web.Response(status=403, text="Jeton CSRF invalide. Recharge la page.")
    return await handler(request)


@web.middleware
async def security_headers(request: web.Request, handler):
    response = await handler(request)
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


async def context_processor(request: web.Request) -> dict:
    bot = bot_of(request)
    guild = request.get("guild")

    def user_name(uid):
        if not uid:
            return "—"
        member = guild.get_member(int(uid)) if guild else None
        user = member or bot.get_user(int(uid))
        return (member.display_name if member else str(user)) if user else str(uid)

    def user_avatar(uid):
        user = (guild and guild.get_member(int(uid))) or bot.get_user(int(uid))
        return user.display_avatar.url if user else "https://cdn.discordapp.com/embed/avatars/0.png"

    def channel_name(cid):
        ch = guild and cid and guild.get_channel(int(cid))
        return f"#{ch.name}" if ch else "—"

    return {
        "user": request.get("user"), "guild": guild, "level": request.get("level"),
        "csrf": (request.get("user") or {}).get("csrf", ""), "bot_user": bot.user,
        "msg": request.query.get("msg"), "error": request.query.get("error"),
        "user_name": user_name, "user_avatar": user_avatar, "channel_name": channel_name,
        "fmt_ts": lambda t: dt.datetime.fromtimestamp(int(t)).strftime("%d/%m/%Y %H:%M") if t else "—",
        "human_duration": human_duration, "expires_text": lambda e: "Définitive" if e is None else
        dt.datetime.fromtimestamp(int(e)).strftime("%d/%m/%Y %H:%M"), "priorities": PRIORITIES,
        "path": request.path, "languages": LANGUAGES, "lang_label": i18n.label,
        "is_owner": bool(request.get("user")) and request["user"]["user_id"] in config.OWNER_IDS,
    }


# =================================================================== auth

@routes.get("/")
async def index(request):
    if request["user"]:
        raise web.HTTPFound("/guilds")
    return await render("login.html", request, {})


@routes.get("/login")
async def login(request):
    state = secrets.token_urlsafe(24)
    params = urlencode({"client_id": config.CLIENT_ID, "redirect_uri": config.REDIRECT_URI,
                        "response_type": "code", "scope": "identify", "state": state, "prompt": "none"})
    response = web.HTTPFound(f"https://discord.com/oauth2/authorize?{params}")
    response.set_cookie("tb_state", state, max_age=600, httponly=True, samesite="Lax", secure=config.COOKIE_SECURE)
    raise response


@routes.get("/callback")
async def callback(request):
    code, state = request.query.get("code"), request.query.get("state")
    if not code or not state or not secrets.compare_digest(state, request.cookies.get("tb_state", "")):
        return await render("error.html", request, {
            "code": 400, "message": "Connexion invalide ou expirée, réessaie."}, status=400)
    async with aiohttp.ClientSession() as http:
        async with http.post(f"{DISCORD_API}/oauth2/token", data={
            "client_id": config.CLIENT_ID, "client_secret": config.CLIENT_SECRET,
            "grant_type": "authorization_code", "code": code, "redirect_uri": config.REDIRECT_URI,
        }) as resp:
            if resp.status != 200:
                log.warning("OAuth token exchange failed: %s", await resp.text())
                return await render("error.html", request, {
                    "code": 400, "message": "Échec de l'authentification Discord."}, status=400)
            token = (await resp.json())["access_token"]
        async with http.get(f"{DISCORD_API}/users/@me", headers={"Authorization": f"Bearer {token}"}) as resp:
            me = await resp.json()
    session = secrets.token_urlsafe(32)
    avatar = (f"https://cdn.discordapp.com/avatars/{me['id']}/{me['avatar']}.png" if me.get("avatar")
              else "https://cdn.discordapp.com/embed/avatars/0.png")
    await bot_of(request).db.create_session(session, int(me["id"]), me.get("global_name") or me["username"],
                                            avatar, secrets.token_urlsafe(24), SESSION_TTL)
    response = web.HTTPFound("/guilds")
    response.set_cookie(SESSION_COOKIE, session, max_age=SESSION_TTL, httponly=True, samesite="Lax",
                        secure=config.COOKIE_SECURE)
    response.del_cookie("tb_state")
    raise response


@routes.post("/logout")
async def logout(request):
    await bot_of(request).db.delete_session(request.cookies.get(SESSION_COOKIE, ""))
    response = web.HTTPFound("/")
    response.del_cookie(SESSION_COOKIE)
    raise response


@routes.get("/guilds")
@login_required
async def guilds(request):
    bot = bot_of(request)
    items = []
    for guild in bot.guilds:
        level = await access_level(bot, request["user"]["user_id"], guild)
        if level:
            items.append((guild, level))
    invite = ("https://discord.com/oauth2/authorize?" +
              urlencode({"client_id": config.CLIENT_ID, "permissions": BOT_PERMISSIONS,
                         "scope": "bot applications.commands"}))
    return await render("guilds.html", request, {"guilds": items, "invite": invite})


# =================================================================== overview

@routes.get("/g/{gid}")
@guild_page("staff")
async def overview(request, guild):
    db = bot_of(request).db
    return await render("overview.html", request, {
        "stats": await db.stats(guild.id),
        "recent": await db.list_tickets(guild.id, limit=8),
        "types": {t["id"]: t for t in await db.get_types(guild.id)},
        "setup_missing": await _setup_checklist(bot_of(request), guild),
    })


async def _setup_checklist(bot, guild) -> list[str]:
    settings = await bot.db.get_settings(guild.id)
    todo = []
    if not settings["staff_role_ids"]:
        todo.append("Définir au moins un rôle staff (Paramètres).")
    if not settings["admin_role_ids"]:
        todo.append("Définir les rôles admin qui verront les archives (Paramètres).")
    if not settings["log_channel_id"]:
        todo.append("Choisir un salon de logs (Paramètres).")
    if not await bot.db.get_types(guild.id):
        todo.append("Créer au moins un type de ticket.")
    if not [p for p in await bot.db.get_panels(guild.id) if p["message_id"]]:
        todo.append("Publier un panel.")
    me = guild.me.guild_permissions
    if not (me.administrator or (me.manage_channels and me.manage_roles)):
        todo.append("⚠️ Le bot n'a pas les permissions Gérer les salons + Gérer les rôles.")
    return todo


# =================================================================== settings

@routes.get("/g/{gid}/settings")
@guild_page("admin")
async def settings_page(request, guild):
    settings = await bot_of(request).db.get_settings(guild.id)
    translations = getattr(bot_of(request), "translations", None)
    return await render("settings.html", request, {
        "s": settings, "engine": translations.provider_name if translations else None,
        "usage_today": translations.usage_today(guild.id) if translations else 0, **guild_lists(guild)})


BOOL_SETTINGS = ("close_reason_required", "dm_transcript", "dm_on_blacklist", "claim_lock",
                 "closerequest_enabled", "ping_staff_on_open", "rating_enabled",
                 "auto_detect_language", "language_selector", "translation_enabled",
                 "translate_member_to_staff", "translate_staff_to_member", "translation_only_if_different")


@routes.post("/g/{gid}/settings")
@guild_page("admin")
async def settings_save(request, guild):
    db = bot_of(request).db
    data = await request.post()
    settings = dict(await db.get_settings(guild.id))
    settings.update({
        "staff_role_ids": form_ids(data, "staff_role_ids"),
        "admin_role_ids": form_ids(data, "admin_role_ids"),
        "archive_category_ids": form_ids(data, "archive_category_ids"),
        "roblox_group_id": form_id(data, "roblox_group_id") or None,
        "log_channel_id": form_id(data, "log_channel_id", guild),
        "transcript_channel_id": form_id(data, "transcript_channel_id", guild),
        "max_open_tickets": form_int(data, "max_open_tickets", 1, 0, 50),
        "channel_name_template": form_str(data, "channel_name_template", 90) or DEFAULT_SETTINGS["channel_name_template"],
        "closed_name_template": form_str(data, "closed_name_template", 90) or DEFAULT_SETTINGS["closed_name_template"],
        "accent_color": form_color(data, "accent_color") or DEFAULT_SETTINGS["accent_color"],
        "inactivity_hours": form_float(data, "inactivity_hours", 0, 0, 8760),
        "inactivity_grace_hours": form_float(data, "inactivity_grace_hours", 12, 0, 8760),
        "delete_archived_after_days": form_float(data, "delete_archived_after_days", 0, 0, 3650),
        **{k: data.get(k) == "on" for k in BOOL_SETTINGS},
        "languages": [c for c in data.getall("languages", []) if c in LANGUAGES],
        "default_language": data.get("default_language") if data.get("default_language") in LANGUAGES else "fr",
        "language_role_ids": {c: form_ids(data, f"lang_roles_{c}") for c in LANGUAGES},
        "staff_language": data.get("staff_language") if data.get("staff_language") in LANGUAGES else "fr",
        "translation_ignore_prefix": form_str(data, "translation_ignore_prefix", 10),
        "translation_min_chars": form_int(data, "translation_min_chars", 3, 1, 100),
        "translation_daily_char_limit": form_int(data, "translation_daily_char_limit", 0, 0, 10_000_000),
    })
    await db.save_settings(guild.id, settings)
    await db.log(guild.id, "web_settings", request["user"]["user_id"])
    await bot_of(request).tickets.refresh_panels(guild.id)
    raise redirect(f"/g/{guild.id}/settings", "Paramètres enregistrés ✔")


@routes.get("/g/{gid}/messages")
@guild_page("admin")
async def messages_page(request, guild):
    settings = await bot_of(request).db.get_settings(guild.id)
    lang = request.query.get("lang")
    lang = lang if lang in LANGUAGES else settings["default_language"]
    custom = settings["messages_i18n"].get(lang, {})
    return await render("messages.html", request, {
        "lang": lang, "s": settings, "custom": custom, "labels": MESSAGE_LABELS,
        "message_keys": MESSAGE_KEYS, "ui_keys": UI_KEYS, "default": lambda k: i18n.default(lang, k)})


@routes.post("/g/{gid}/messages")
@guild_page("admin")
async def messages_save(request, guild):
    db = bot_of(request).db
    data = await request.post()
    lang = data.get("lang") if data.get("lang") in LANGUAGES else "fr"
    settings = dict(await db.get_settings(guild.id))
    texts = dict(settings["messages_i18n"])
    if data.get("reset") == "lang":
        texts.pop(lang, None)
    else:
        # only store what differs from the built-in translation
        texts[lang] = {k: v for k in MESSAGE_KEYS + UI_KEYS
                       if (v := form_str(data, f"m_{k}", 2000)) and v != i18n.default(lang, k)}
    settings["messages_i18n"] = texts
    await db.save_settings(guild.id, settings)
    raise redirect(f"/g/{guild.id}/messages?lang={lang}", f"Textes {i18n.label(lang)} enregistrés ✔")


def parse_options(text: str, warnings: list[str] | None = None, where: str = "") -> list[str]:
    """Dropdown choices typed one per line: trimmed, no blanks, no duplicates, 100 characters, 25 at most."""
    seen: list[str] = []
    for line in (text or "").splitlines():
        choice = line.strip()[:100]
        if choice and choice not in seen:
            seen.append(choice)
    if len(seen) > 25:
        if warnings is not None:
            warnings.append(f"{where}: seuls les 25 premiers choix sont gardés (limite de Discord)")
        seen = seen[:25]
    return seen


def form_translations(data, settings: dict, fields: tuple[str, ...], questions: int = 0,
                      slots: list[int] | None = None) -> dict:
    """tr_<lang>_<field> inputs -> {lang: {field: value, questions: [{label, placeholder}]}}.

    `slots` = the form slots of the questions that were kept, in order: the translated questions follow the
    same compaction as the questions themselves (removing question 2 must not shift the other translations)."""
    out: dict = {}
    for code in settings["languages"]:
        if code == settings["default_language"]:
            continue
        entry = {f: form_str(data, f"tr_{code}_{f}", 3000) for f in fields}
        entry = {k: v for k, v in entry.items() if v}
        if questions:
            qs = [{"label": form_str(data, f"tr_{code}_q{i}_label", 45),
                   "placeholder": form_str(data, f"tr_{code}_q{i}_placeholder", 100),
                   "options": parse_options(data.get(f"tr_{code}_q{i}_options", ""))}
                  for i in (slots if slots is not None else range(questions))]
            if any(q["label"] or q["placeholder"] or q["options"] for q in qs):
                entry["questions"] = qs
        if entry:
            out[code] = entry
    return out


# =================================================================== ticket types

@routes.get("/g/{gid}/types")
@guild_page("admin")
async def types_page(request, guild):
    types = await bot_of(request).db.get_types(guild.id)
    return await render("types.html", request, {"types": types})


@routes.get("/g/{gid}/types/{tid}")
@guild_page("admin")
async def type_edit(request, guild):
    tid = request.match_info["tid"]
    ttype = None if tid == "new" else await bot_of(request).db.get_type(int(tid))
    if tid != "new" and (not ttype or ttype["guild_id"] != guild.id):
        raise web.HTTPNotFound()
    ttype = ttype or {"name": "", "emoji": "", "description": "", "button_style": "primary",
                      "discord_category_ids": [], "staff_role_ids": [], "ping_role_ids": [],
                      "required_role_ids": [], "welcome_message": "", "questions": [],
                      "channel_name_template": "", "color": "", "enabled": 1, "position": 0, "translations": {}}
    questions = (ttype["questions"] + [{}] * 5)[:5]
    settings = await bot_of(request).db.get_settings(guild.id)
    return await render("type_edit.html", request, {
        "t": ttype, "tid": tid, "questions": questions, "settings": settings,
        "other_langs": [c for c in settings["languages"] if c != settings["default_language"]],
        **guild_lists(guild)})


@routes.post("/g/{gid}/types/{tid}")
@guild_page("admin")
async def type_save(request, guild):
    bot = bot_of(request)
    tid = request.match_info["tid"]
    data = await request.post()
    if data.get("action") == "delete" and tid != "new":
        ttype = await bot.db.get_type(int(tid))
        if ttype and ttype["guild_id"] == guild.id:
            await bot.db.delete_type(int(tid))
            await bot.tickets.refresh_panels(guild.id)
        raise redirect(f"/g/{guild.id}/types", "Type supprimé.")
    name = form_str(data, "name", 80)
    if not name:
        raise redirect(f"/g/{guild.id}/types/{tid}", "Le nom est obligatoire.", error=True)
    questions, kept_slots, warnings = [], [], []
    for i in range(5):
        label = form_str(data, f"q{i}_label", 45)
        if label:
            kept_slots.append(i)
            style = data.get(f"q{i}_style")
            style = style if style in ("short", "paragraph", "select") else "short"
            options = parse_options(data.get(f"q{i}_options", ""), warnings, f"question {i + 1}")
            if style == "select" and len(options) < 2:
                warnings.append(f"question {i + 1} : une liste déroulante a besoin d'au moins 2 choix, elle est restée en réponse courte")
                style = "short"
            extra = {"options": options, "multiple": data.get(f"q{i}_multiple") == "on"} if style == "select" else {}
            questions.append({**extra,
                "label": label, "placeholder": form_str(data, f"q{i}_placeholder", 100),
                "style": style,
                "required": data.get(f"q{i}_required") == "on",
                "max_length": form_int(data, f"q{i}_max", 1000, 1, 4000),
            })
    values = dict(
        name=name, emoji=form_str(data, "emoji", 64) or None, description=form_str(data, "description", 100) or None,
        button_style=data.get("button_style") if data.get("button_style") in layouts.BUTTON_STYLES else "primary",
        discord_category_ids=form_ids(data, "discord_category_ids"), staff_role_ids=form_ids(data, "staff_role_ids"),
        ping_role_ids=form_ids(data, "ping_role_ids"), required_role_ids=form_ids(data, "required_role_ids"),
        welcome_message=form_str(data, "welcome_message", 3000) or None, questions=questions,
        channel_name_template=form_str(data, "channel_name_template", 90) or None,
        color=form_color(data, "color"), enabled=int(data.get("enabled") == "on"),
        position=form_int(data, "position", 0, 0, 1000),
        translations=form_translations(data, await bot.db.get_settings(guild.id),
                                       ("name", "description", "welcome_message"), questions=5, slots=kept_slots),
    )
    for code, tr in values["translations"].items():
        tr["name"] = tr.get("name", "")[:80]
        tr["description"] = tr.get("description", "")[:100]
        for n, tq in enumerate(tr.get("questions", [])):
            original = questions[n].get("options", []) if n < len(questions) else []
            if tq.get("options") and len(tq["options"]) != len(original):
                warnings.append(f"traduction {code.upper()}, question {n + 1} : {len(tq['options'])} choix traduits pour "
                                f"{len(original)} choix d'origine, ils sont ignorés (même nombre de lignes, même ordre)")
                tq["options"] = []
    note = (" ⚠️ " + " ; ".join(warnings)) if warnings else ""
    if values["emoji"]:
        # validate emoji: unicode or <:name:id>
        try:
            discord.PartialEmoji.from_str(values["emoji"])
        except Exception:  # noqa: BLE001
            values["emoji"] = None
    if tid == "new":
        new_id = await bot.db.create_type(guild.id, **values)
        await bot.db.log(guild.id, "web_type_create", request["user"]["user_id"], None, name)
        raise redirect(f"/g/{guild.id}/types/{new_id}", "Type créé ✔ — ajoute-le à un panel pour l'utiliser." + note)
    ttype = await bot.db.get_type(int(tid))
    if not ttype or ttype["guild_id"] != guild.id:
        raise web.HTTPNotFound()
    await bot.db.update_type(int(tid), **values)
    await bot.tickets.refresh_panels(guild.id)
    raise redirect(f"/g/{guild.id}/types/{tid}", "Type enregistré ✔ (panels mis à jour)" + note)


# =================================================================== panels

@routes.get("/g/{gid}/panels")
@guild_page("admin")
async def panels_page(request, guild):
    db = bot_of(request).db
    return await render("panels.html", request, {
        "panels": await db.get_panels(guild.id), "types": {t["id"]: t for t in await db.get_types(guild.id)}})


@routes.get("/g/{gid}/panels/{pid}")
@guild_page("admin")
async def panel_edit(request, guild):
    db = bot_of(request).db
    pid = request.match_info["pid"]
    panel = None if pid == "new" else await db.get_panel(int(pid))
    if pid != "new" and (not panel or panel["guild_id"] != guild.id):
        raise web.HTTPNotFound()
    settings = await db.get_settings(guild.id)
    panel = panel or {"title": "🎫 Support", "description": "Clique sur un bouton ci-dessous pour ouvrir un ticket.",
                      "image_url": "", "thumbnail_url": "", "color": settings["accent_color"], "mode": "buttons",
                      "placeholder": "Choisis le type de ticket…", "footer": "", "type_ids": [], "channel_id": None}
    panel.setdefault("translations", {})
    return await render("panel_edit.html", request, {
        "p": panel, "pid": pid, "types": await db.get_types(guild.id), "settings": settings,
        "other_langs": [c for c in settings["languages"] if c != settings["default_language"]],
        **guild_lists(guild)})


@routes.post("/g/{gid}/panels/{pid}")
@guild_page("admin")
async def panel_save(request, guild):
    bot = bot_of(request)
    pid = request.match_info["pid"]
    data = await request.post()
    if pid != "new":
        panel = await bot.db.get_panel(int(pid))
        if not panel or panel["guild_id"] != guild.id:
            raise web.HTTPNotFound()
    if data.get("action") == "delete" and pid != "new":
        panel = await bot.db.get_panel(int(pid))
        if panel["message_id"]:
            channel = guild.get_channel(panel["channel_id"] or 0)
            if channel:
                try:
                    await channel.get_partial_message(panel["message_id"]).delete()
                except discord.HTTPException:
                    pass
        await bot.db.delete_panel(int(pid))
        raise redirect(f"/g/{guild.id}/panels", "Panel supprimé.")

    valid_types = {t["id"] for t in await bot.db.get_types(guild.id)}
    values = dict(
        title=form_str(data, "title", 200) or "Support", description=form_str(data, "description", 3000),
        image_url=form_str(data, "image_url", 500) or None, thumbnail_url=form_str(data, "thumbnail_url", 500) or None,
        color=form_color(data, "color"), mode="select" if data.get("mode") == "select" else "buttons",
        placeholder=form_str(data, "placeholder", 150) or "Choisis le type de ticket…",
        footer=form_str(data, "footer", 300) or None,
        type_ids=[i for i in form_ids(data, "type_ids") if i in valid_types],
        translations=form_translations(data, await bot.db.get_settings(guild.id),
                                       ("title", "description", "placeholder", "footer")),
    )
    for key in ("image_url", "thumbnail_url"):
        if values[key] and not values[key].startswith(("https://", "http://")):
            values[key] = None
    channel_id = form_id(data, "channel_id", guild)
    if pid == "new":
        pid = str(await bot.db.create_panel(guild.id, channel_id=channel_id, **values))
    else:
        # An unpublished panel remembers the chosen channel on a plain save. A published panel only moves
        # when it is re-published (the old message has to be deleted from the old channel).
        if not panel["message_id"] and channel_id:
            values["channel_id"] = channel_id
        await bot.db.update_panel(int(pid), **values)
    if data.get("action") == "publish":
        if not channel_id:
            raise redirect(f"/g/{guild.id}/panels/{pid}", "Choisis un salon pour publier.", error=True)
        try:
            msg = await bot.tickets.publish_panel(int(pid), channel_id)
        except (TicketError, discord.HTTPException) as exc:
            raise redirect(f"/g/{guild.id}/panels/{pid}", f"Publication impossible : {exc}", error=True)
        raise redirect(f"/g/{guild.id}/panels/{pid}", f"Panel publié dans #{msg.channel.name} ✔")
    if pid != "new" and (await bot.db.get_panel(int(pid)))["message_id"]:
        try:
            await bot.tickets.publish_panel(int(pid))
        except (TicketError, discord.HTTPException):
            pass
    if channel_id and panel_channel_changed(data, guild, pid, channel_id, await bot.db.get_panel(int(pid))):
        raise redirect(f"/g/{guild.id}/panels/{pid}",
                       "Panel enregistré ✔ — pour le déplacer dans ce salon, utilise « Enregistrer & publier ».")
    raise redirect(f"/g/{guild.id}/panels/{pid}", "Panel enregistré ✔")


def panel_channel_changed(data, guild, pid, channel_id: int, panel: dict | None) -> bool:
    return bool(panel and panel["message_id"] and panel["channel_id"] != channel_id)


# =================================================================== tickets

@routes.get("/g/{gid}/tickets")
@guild_page("staff")
async def tickets_page(request, guild):
    db = bot_of(request).db
    status = request.query.get("status", "open")
    status = status if status in ("open", "closed", "deleted", "all") else "open"
    page = max(1, int(request.query.get("page", "1") if request.query.get("page", "1").isdigit() else 1))
    owner = request.query.get("user", "")
    rows = await db.list_tickets(guild.id, None if status == "all" else status,
                                 int(owner) if owner.isdigit() else None, limit=50, offset=(page - 1) * 50)
    return await render("tickets.html", request, {
        "tickets": rows, "status": status, "page": page, "owner": owner,
        "types": {t["id"]: t for t in await db.get_types(guild.id)}})


@routes.get("/g/{gid}/tickets/{tid}")
@guild_page("staff")
async def ticket_page(request, guild):
    db = bot_of(request).db
    ticket = await db.get_ticket(int(request.match_info["tid"]))
    if not ticket or ticket["guild_id"] != guild.id:
        raise web.HTTPNotFound()
    if ticket["status"] != "open" and request["level"] != "admin":
        return await render("error.html", request, {
            "code": 403, "message": "Les tickets archivés sont réservés aux administrateurs."}, status=403)
    events = await db.fetchall("SELECT * FROM audit_log WHERE ticket_id = ? ORDER BY id", ticket["id"])
    return await render("ticket.html", request, {
        "t": ticket, "ttype": await db.get_type(ticket["type_id"]) if ticket["type_id"] else None,
        "events": events, "has_transcript": bool(ticket["transcript_file"] and os.path.exists(ticket["transcript_file"]))})


@routes.post("/g/{gid}/tickets/{tid}")
@guild_page("staff")
async def ticket_action(request, guild):
    bot = bot_of(request)
    ticket = await bot.db.get_ticket(int(request.match_info["tid"]))
    if not ticket or ticket["guild_id"] != guild.id:
        raise web.HTTPNotFound()
    data = await request.post()
    action = data.get("action")
    actor = guild.get_member(request["user"]["user_id"])
    url = f"/g/{guild.id}/tickets/{ticket['id']}"
    if actor is None:
        raise redirect(url, "Tu dois être membre du serveur.", error=True)
    try:
        if action == "close" and ticket["status"] == "open":
            await bot.tickets.close_ticket(guild, ticket, actor, form_str(data, "reason", 500) or "Fermé depuis le dashboard")
        elif action == "claim" and ticket["status"] == "open":
            await bot.tickets.claim(guild, ticket, actor)
        elif action == "reopen" and ticket["status"] == "closed" and request["level"] == "admin":
            await bot.tickets.reopen(guild, ticket, actor)
        elif action == "delete" and ticket["status"] != "deleted" and request["level"] == "admin":
            await bot.tickets.delete(guild, ticket, actor)
        else:
            raise redirect(url, "Action impossible.", error=True)
    except TicketError as exc:
        raise redirect(url, str(exc), error=True)
    except discord.HTTPException as exc:
        raise redirect(url, f"Erreur Discord : {exc.text}", error=True)
    raise redirect(url, "Action effectuée ✔")


@routes.get("/g/{gid}/transcripts/{tid}")
@guild_page("admin")
async def transcript_view(request, guild):
    ticket = await bot_of(request).db.get_ticket(int(request.match_info["tid"]))
    if not ticket or ticket["guild_id"] != guild.id or not ticket["transcript_file"]:
        raise web.HTTPNotFound()
    root = os.path.realpath(config.TRANSCRIPTS_DIR)
    path = os.path.realpath(ticket["transcript_file"])
    if not path.startswith(root + os.sep) or not os.path.exists(path):
        raise web.HTTPNotFound()
    response = web.FileResponse(path, headers={"Content-Type": "text/html; charset=utf-8"})
    # Transcript = user generated content: no scripts, no forms.
    response.headers["Content-Security-Policy"] = "default-src 'none'; img-src * data:; style-src 'unsafe-inline'; sandbox"
    if request.query.get("download"):
        response.headers["Content-Disposition"] = f'attachment; filename="transcript-{ticket["number"]:04d}.html"'
    return response


# =================================================================== blacklist

@routes.get("/g/{gid}/blacklist")
@guild_page("staff")
async def blacklist_page(request, guild):
    db = bot_of(request).db
    return await render("blacklist.html", request, {
        "active": await db.list_blacklist(guild.id), "history": await db.list_blacklist(guild.id, active_only=False)})


@routes.post("/g/{gid}/blacklist")
@guild_page("staff")
async def blacklist_action(request, guild):
    bot = bot_of(request)
    data = await request.post()
    url = f"/g/{guild.id}/blacklist"
    moderator = guild.get_member(request["user"]["user_id"])
    if moderator is None:
        raise redirect(url, "Tu dois être membre du serveur.", error=True)
    user_id = form_str(data, "user_id", 25)
    if not user_id.isdigit():
        raise redirect(url, "ID utilisateur invalide.", error=True)
    try:
        if data.get("action") == "revoke":
            await bot.tickets.unblacklist(guild, int(user_id), moderator, form_str(data, "reason", 500) or "")
            raise redirect(url, "Sanction levée ✔")
        reason = form_str(data, "reason", 500)
        duration = form_str(data, "duration", 20) or "perm"
        try:
            user = bot.get_user(int(user_id)) or await bot.fetch_user(int(user_id))
        except discord.HTTPException:
            raise redirect(url, "Utilisateur Discord introuvable.", error=True)
        await bot.tickets.blacklist(guild, user, moderator, reason, duration)
    except TicketError as exc:
        raise redirect(url, str(exc), error=True)
    raise redirect(url, "Membre blacklisté ✔")


# =================================================================== presets

PART_LABELS = {"settings": "Réglages", "messages": "Messages", "types": "Types de tickets",
               "panel": "Panel", "tags": "Réponses (tags)", "roblox": "Groupe Roblox"}


@routes.get("/g/{gid}/presets")
@guild_page("admin")
async def presets_page(request, guild):
    return await render("presets.html", request, {"presets": presets_mod.list_presets(), "report": None, "part_labels": PART_LABELS})


@routes.post("/g/{gid}/presets")
@guild_page("admin")
async def presets_apply(request, guild):
    data = await request.post()
    preset = presets_mod.load_preset(form_str(data, "preset", 40))
    if not preset:
        raise redirect(f"/g/{guild.id}/presets", "Préréglage introuvable.", error=True)
    parts = [x for x in data.getall("parts", []) if x in presets_mod.ALL_PARTS]
    if not parts:
        raise redirect(f"/g/{guild.id}/presets", "Coche au moins une partie à appliquer.", error=True)
    report = await presets_mod.apply_preset(bot_of(request), guild, preset, parts)
    await bot_of(request).db.log(guild.id, "web_preset", request["user"]["user_id"], None, preset["meta"]["name"])
    return await render("presets.html", request, {"presets": presets_mod.list_presets(), "report": report, "part_labels": PART_LABELS})


# =================================================================== bot status (global, bot owners only)

def owner_page(handler):
    @functools.wraps(handler)
    @login_required
    async def wrapper(request: web.Request):
        if request["user"]["user_id"] not in config.OWNER_IDS:
            return await render("error.html", request, {
                "code": 403, "message": "Réservé aux propriétaires du bot (variable OWNER_IDS du .env)."}, status=403)
        return await handler(request)
    return wrapper


@routes.get("/bot")
@owner_page
async def bot_status_page(request):
    current = presence_mod.sanitize(await bot_of(request).db.get_bot_config("presence"))
    return await render("bot_status.html", request, {
        "p": current, "activity_types": {k: v[0] for k, v in presence_mod.ACTIVITY_TYPES.items()},
        "statuses": {k: v[0] for k, v in presence_mod.STATUSES.items()}, "max_text": presence_mod.MAX_TEXT})


@routes.post("/bot")
@owner_page
async def bot_status_save(request):
    bot = bot_of(request)
    data = await request.post()
    values = presence_mod.sanitize({"status": data.get("status"), "type": data.get("type"),
                                    "text": form_str(data, "text", presence_mod.MAX_TEXT)})
    await bot.db.set_bot_config("presence", values)
    await bot.apply_presence()
    raise redirect("/bot", "Statut du bot mis à jour ✔")


# =================================================================== tags & logs

@routes.get("/g/{gid}/tags")
@guild_page("admin")
async def tags_page(request, guild):
    return await render("tags.html", request, {"tags": await bot_of(request).db.get_tags(guild.id)})


@routes.post("/g/{gid}/tags")
@guild_page("admin")
async def tags_save(request, guild):
    db = bot_of(request).db
    data = await request.post()
    name = form_str(data, "name", 50).lower().replace(" ", "-")
    if not name:
        raise redirect(f"/g/{guild.id}/tags", "Nom requis.", error=True)
    if data.get("action") == "delete":
        await db.delete_tag(guild.id, name)
    else:
        content = form_str(data, "content", 3500)
        if not content:
            raise redirect(f"/g/{guild.id}/tags", "Contenu requis.", error=True)
        await db.set_tag(guild.id, name, content)
    raise redirect(f"/g/{guild.id}/tags", "Tags mis à jour ✔")


@routes.get("/g/{gid}/logs")
@guild_page("admin")
async def logs_page(request, guild):
    return await render("logs.html", request, {
        "logs": await bot_of(request).db.get_audit(guild.id, 300)})


# =================================================================== app

async def handle_errors(request, exc_status: int, message: str):
    return await render("error.html", request, {"code": exc_status, "message": message},
                                          status=exc_status)


@web.middleware
async def error_middleware(request, handler):
    try:
        return await handler(request)
    except web.HTTPNotFound:
        return await handle_errors(request, 404, "Page introuvable.")
    except web.HTTPException:
        raise
    except Exception:  # noqa: BLE001
        log.exception("Web error on %s", request.path)
        return await handle_errors(request, 500, "Erreur interne. Consulte les logs du bot.")


def create_app(bot: "TicketBot") -> web.Application:
    app = web.Application(middlewares=[security_headers, error_middleware, session_middleware],
                          client_max_size=2 * 1024 * 1024)
    app["bot"] = bot
    env = aiohttp_jinja2.setup(app, loader=jinja2.FileSystemLoader(os.path.join(HERE, "templates")),
                               autoescape=True)
    env.filters["urlq"] = quote
    app.add_routes(routes)
    app.router.add_static("/static", os.path.join(HERE, "static"))
    return app


async def start_web(bot: "TicketBot") -> web.AppRunner:
    runner = web.AppRunner(create_app(bot), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, config.WEB_HOST, config.WEB_PORT).start()
    log.info("Dashboard disponible sur %s", config.PUBLIC_URL)
    return runner
