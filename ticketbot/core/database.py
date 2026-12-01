from __future__ import annotations

import json
import os
import time
from typing import Any, Optional

import aiosqlite

from .settings import merge_settings

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id        INTEGER PRIMARY KEY,
    data            TEXT NOT NULL DEFAULT '{}',
    ticket_counter  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ticket_types (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id              INTEGER NOT NULL,
    name                  TEXT NOT NULL,
    emoji                 TEXT,
    description           TEXT,
    button_style          TEXT NOT NULL DEFAULT 'primary',
    discord_category_ids  TEXT NOT NULL DEFAULT '[]',
    staff_role_ids        TEXT NOT NULL DEFAULT '[]',
    ping_role_ids         TEXT NOT NULL DEFAULT '[]',
    required_role_ids     TEXT NOT NULL DEFAULT '[]',
    welcome_message       TEXT,
    questions             TEXT NOT NULL DEFAULT '[]',
    channel_name_template TEXT,
    color                 TEXT,
    enabled               INTEGER NOT NULL DEFAULT 1,
    position              INTEGER NOT NULL DEFAULT 0,
    translations          TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS panels (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    channel_id    INTEGER,
    message_id    INTEGER,
    title         TEXT NOT NULL DEFAULT 'Support',
    description   TEXT NOT NULL DEFAULT 'Clique sur un bouton ci-dessous pour ouvrir un ticket.',
    image_url     TEXT,
    thumbnail_url TEXT,
    color         TEXT,
    mode          TEXT NOT NULL DEFAULT 'buttons',
    placeholder   TEXT NOT NULL DEFAULT 'Choisis le type de ticket…',
    footer        TEXT,
    type_ids      TEXT NOT NULL DEFAULT '[]',
    translations  TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id            INTEGER NOT NULL,
    number              INTEGER NOT NULL,
    channel_id          INTEGER UNIQUE,
    owner_id            INTEGER NOT NULL,
    type_id             INTEGER,
    status              TEXT NOT NULL DEFAULT 'open',
    priority            TEXT NOT NULL DEFAULT 'normal',
    claimed_by          INTEGER,
    control_message_id  INTEGER,
    answers             TEXT NOT NULL DEFAULT '[]',
    participants        TEXT NOT NULL DEFAULT '[]',
    created_at          INTEGER NOT NULL,
    last_activity       INTEGER NOT NULL,
    inactivity_warned   INTEGER NOT NULL DEFAULT 0,
    closed_at           INTEGER,
    closed_by           INTEGER,
    close_reason        TEXT,
    transcript_file     TEXT,
    reopen_count        INTEGER NOT NULL DEFAULT 0,
    rating              INTEGER,
    first_response_at   INTEGER,
    language            TEXT,
    translate           INTEGER NOT NULL DEFAULT 1,
    roblox              TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_tickets_guild_status ON tickets(guild_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_owner ON tickets(guild_id, owner_id);

CREATE TABLE IF NOT EXISTS blacklist (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL,
    user_id        INTEGER NOT NULL,
    moderator_id   INTEGER NOT NULL,
    reason         TEXT NOT NULL,
    created_at     INTEGER NOT NULL,
    expires_at     INTEGER,
    active         INTEGER NOT NULL DEFAULT 1,
    revoked_by     INTEGER,
    revoked_at     INTEGER,
    revoke_reason  TEXT
);
CREATE INDEX IF NOT EXISTS idx_blacklist_user ON blacklist(guild_id, user_id, active);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    ticket_id  INTEGER,
    action     TEXT NOT NULL,
    actor_id   INTEGER,
    details    TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_guild ON audit_log(guild_id, created_at);

CREATE TABLE IF NOT EXISTS tags (
    guild_id  INTEGER NOT NULL,
    name      TEXT NOT NULL,
    content   TEXT NOT NULL,
    PRIMARY KEY (guild_id, name)
);

CREATE TABLE IF NOT EXISTS web_sessions (
    token       TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    username    TEXT NOT NULL,
    avatar      TEXT,
    csrf        TEXT NOT NULL,
    expires_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS notices (
    channel_id  INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    user_id     INTEGER NOT NULL,
    sent_at     INTEGER NOT NULL,
    PRIMARY KEY (channel_id, kind)
);

CREATE TABLE IF NOT EXISTS bot_config (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

JSON_COLUMNS = {
    "discord_category_ids", "staff_role_ids", "ping_role_ids", "required_role_ids",
    "questions", "type_ids", "answers", "participants", "translations", "roblox",
}
JSON_DICT_COLUMNS = {"translations", "roblox"}

# Columns added after the first release: (table, column, definition)
MIGRATIONS = [
    ("tickets", "language", "TEXT"),
    ("ticket_types", "translations", "TEXT NOT NULL DEFAULT '{}'"),
    ("panels", "translations", "TEXT NOT NULL DEFAULT '{}'"),
    ("tickets", "translate", "INTEGER NOT NULL DEFAULT 1"),
    ("tickets", "roblox", "TEXT NOT NULL DEFAULT '{}'"),
]


def now() -> int:
    return int(time.time())


def _decode(row: aiosqlite.Row | None) -> Optional[dict]:
    if row is None:
        return None
    data = dict(row)
    for key in JSON_COLUMNS & data.keys():
        empty = {} if key in JSON_DICT_COLUMNS else []
        try:
            data[key] = json.loads(data[key]) if data[key] else empty
        except (TypeError, json.JSONDecodeError):
            data[key] = empty
    return data


def _encode(values: dict) -> dict:
    return {k: json.dumps(v) if k in JSON_COLUMNS else v for k, v in values.items()}


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None
        self._settings_cache: dict[int, dict] = {}

    async def connect(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(SCHEMA)
        for table, column, definition in MIGRATIONS:
            async with self.conn.execute(f"PRAGMA table_info({table})") as cur:
                columns = {row[1] for row in await cur.fetchall()}
            if column not in columns:
                await self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()

    # ---------- low level helpers ----------
    async def fetchone(self, sql: str, *params: Any) -> Optional[dict]:
        async with self.conn.execute(sql, params) as cur:
            return _decode(await cur.fetchone())

    async def fetchall(self, sql: str, *params: Any) -> list[dict]:
        async with self.conn.execute(sql, params) as cur:
            return [_decode(r) for r in await cur.fetchall()]

    async def execute(self, sql: str, *params: Any) -> int:
        async with self.conn.execute(sql, params) as cur:
            await self.conn.commit()
            return cur.lastrowid

    async def _insert(self, table: str, values: dict) -> int:
        values = _encode(values)
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        return await self.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", *values.values())

    async def _update(self, table: str, row_id: int, values: dict) -> None:
        if not values:
            return
        values = _encode(values)
        sets = ", ".join(f"{k} = ?" for k in values)
        await self.execute(f"UPDATE {table} SET {sets} WHERE id = ?", *values.values(), row_id)

    # ---------- settings ----------
    async def get_settings(self, guild_id: int) -> dict:
        if guild_id in self._settings_cache:
            return self._settings_cache[guild_id]
        row = await self.fetchone("SELECT data FROM guild_settings WHERE guild_id = ?", guild_id)
        settings = merge_settings(json.loads(row["data"]) if row else None)
        self._settings_cache[guild_id] = settings
        return settings

    async def save_settings(self, guild_id: int, settings: dict) -> None:
        merged = merge_settings(settings)
        await self.execute(
            "INSERT INTO guild_settings (guild_id, data) VALUES (?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET data = excluded.data",
            guild_id, json.dumps(merged),
        )
        self._settings_cache[guild_id] = merged

    async def next_ticket_number(self, guild_id: int) -> int:
        await self.execute(
            "INSERT INTO guild_settings (guild_id, ticket_counter) VALUES (?, 1) "
            "ON CONFLICT(guild_id) DO UPDATE SET ticket_counter = ticket_counter + 1",
            guild_id,
        )
        row = await self.fetchone("SELECT ticket_counter FROM guild_settings WHERE guild_id = ?", guild_id)
        return row["ticket_counter"]

    # ---------- ticket types ----------
    async def get_types(self, guild_id: int, enabled_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM ticket_types WHERE guild_id = ?"
        if enabled_only:
            sql += " AND enabled = 1"
        return await self.fetchall(sql + " ORDER BY position, id", guild_id)

    async def get_type(self, type_id: int) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM ticket_types WHERE id = ?", type_id)

    async def create_type(self, guild_id: int, **values) -> int:
        return await self._insert("ticket_types", {"guild_id": guild_id, **values})

    async def update_type(self, type_id: int, **values) -> None:
        await self._update("ticket_types", type_id, values)

    async def delete_type(self, type_id: int) -> None:
        await self.execute("DELETE FROM ticket_types WHERE id = ?", type_id)

    # ---------- panels ----------
    async def get_panels(self, guild_id: int) -> list[dict]:
        return await self.fetchall("SELECT * FROM panels WHERE guild_id = ? ORDER BY id", guild_id)

    async def get_panel(self, panel_id: int) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM panels WHERE id = ?", panel_id)

    async def create_panel(self, guild_id: int, **values) -> int:
        return await self._insert("panels", {"guild_id": guild_id, **values})

    async def update_panel(self, panel_id: int, **values) -> None:
        await self._update("panels", panel_id, values)

    async def delete_panel(self, panel_id: int) -> None:
        await self.execute("DELETE FROM panels WHERE id = ?", panel_id)

    # ---------- tickets ----------
    async def create_ticket(self, **values) -> int:
        ts = now()
        return await self._insert("tickets", {"created_at": ts, "last_activity": ts, **values})

    async def update_ticket(self, ticket_id: int, **values) -> None:
        await self._update("tickets", ticket_id, values)

    async def get_ticket(self, ticket_id: int) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM tickets WHERE id = ?", ticket_id)

    async def get_ticket_by_channel(self, channel_id: int) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM tickets WHERE channel_id = ?", channel_id)

    async def get_open_tickets_of(self, guild_id: int, user_id: int) -> list[dict]:
        return await self.fetchall(
            "SELECT * FROM tickets WHERE guild_id = ? AND owner_id = ? AND status = 'open'",
            guild_id, user_id,
        )

    async def list_tickets(self, guild_id: int, status: str | None = None, owner_id: int | None = None,
                           limit: int = 50, offset: int = 0) -> list[dict]:
        sql, params = "SELECT * FROM tickets WHERE guild_id = ?", [guild_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if owner_id:
            sql += " AND owner_id = ?"
            params.append(owner_id)
        sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
        return await self.fetchall(sql, *params, limit, offset)

    async def touch_ticket(self, channel_id: int, by_staff: bool) -> None:
        ts = now()
        await self.execute(
            "UPDATE tickets SET last_activity = ?, inactivity_warned = 0, "
            "first_response_at = CASE WHEN ? AND first_response_at IS NULL THEN ? ELSE first_response_at END "
            "WHERE channel_id = ? AND status = 'open'",
            ts, int(by_staff), ts, channel_id,
        )

    # ---------- blacklist ----------
    async def get_active_blacklist(self, guild_id: int, user_id: int) -> Optional[dict]:
        return await self.fetchone(
            "SELECT * FROM blacklist WHERE guild_id = ? AND user_id = ? AND active = 1 "
            "AND (expires_at IS NULL OR expires_at > ?) ORDER BY id DESC LIMIT 1",
            guild_id, user_id, now(),
        )

    async def add_blacklist(self, guild_id: int, user_id: int, moderator_id: int, reason: str,
                            expires_at: int | None) -> int:
        # one active sanction at a time: the new one replaces the previous
        await self.execute(
            "UPDATE blacklist SET active = 0, revoked_by = ?, revoked_at = ?, revoke_reason = 'Remplacée' "
            "WHERE guild_id = ? AND user_id = ? AND active = 1",
            moderator_id, now(), guild_id, user_id,
        )
        return await self._insert("blacklist", {
            "guild_id": guild_id, "user_id": user_id, "moderator_id": moderator_id,
            "reason": reason, "created_at": now(), "expires_at": expires_at,
        })

    async def revoke_blacklist(self, guild_id: int, user_id: int, moderator_id: int | None,
                               reason: str) -> bool:
        entry = await self.get_active_blacklist(guild_id, user_id)
        if not entry:
            return False
        await self._update("blacklist", entry["id"], {
            "active": 0, "revoked_by": moderator_id, "revoked_at": now(), "revoke_reason": reason,
        })
        return True

    async def list_blacklist(self, guild_id: int, active_only: bool = True) -> list[dict]:
        if active_only:
            return await self.fetchall(
                "SELECT * FROM blacklist WHERE guild_id = ? AND active = 1 "
                "AND (expires_at IS NULL OR expires_at > ?) ORDER BY id DESC",
                guild_id, now(),
            )
        return await self.fetchall("SELECT * FROM blacklist WHERE guild_id = ? ORDER BY id DESC LIMIT 200", guild_id)

    async def blacklist_history(self, guild_id: int, user_id: int) -> list[dict]:
        return await self.fetchall(
            "SELECT * FROM blacklist WHERE guild_id = ? AND user_id = ? ORDER BY id DESC", guild_id, user_id,
        )

    async def expired_blacklists(self) -> list[dict]:
        return await self.fetchall(
            "SELECT * FROM blacklist WHERE active = 1 AND expires_at IS NOT NULL AND expires_at <= ?", now(),
        )

    # ---------- audit ----------
    async def log(self, guild_id: int, action: str, actor_id: int | None = None,
                  ticket_id: int | None = None, details: str | None = None) -> None:
        await self._insert("audit_log", {
            "guild_id": guild_id, "ticket_id": ticket_id, "action": action,
            "actor_id": actor_id, "details": details, "created_at": now(),
        })

    async def get_audit(self, guild_id: int, limit: int = 100) -> list[dict]:
        return await self.fetchall(
            "SELECT * FROM audit_log WHERE guild_id = ? ORDER BY id DESC LIMIT ?", guild_id, limit,
        )

    # ---------- tags ----------
    async def get_tags(self, guild_id: int) -> list[dict]:
        return await self.fetchall("SELECT * FROM tags WHERE guild_id = ? ORDER BY name", guild_id)

    async def get_tag(self, guild_id: int, name: str) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM tags WHERE guild_id = ? AND name = ?", guild_id, name)

    async def set_tag(self, guild_id: int, name: str, content: str) -> None:
        await self.execute(
            "INSERT INTO tags (guild_id, name, content) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, name) DO UPDATE SET content = excluded.content",
            guild_id, name, content,
        )

    async def delete_tag(self, guild_id: int, name: str) -> None:
        await self.execute("DELETE FROM tags WHERE guild_id = ? AND name = ?", guild_id, name)

    # ---------- stats ----------
    async def stats(self, guild_id: int) -> dict:
        row = await self.fetchone(
            "SELECT "
            " SUM(status = 'open') AS open, SUM(status = 'closed') AS closed, COUNT(*) AS total, "
            " AVG(CASE WHEN first_response_at IS NOT NULL THEN first_response_at - created_at END) AS avg_first_response, "
            " AVG(CASE WHEN closed_at IS NOT NULL THEN closed_at - created_at END) AS avg_resolution, "
            " AVG(rating) AS avg_rating, COUNT(rating) AS ratings "
            "FROM tickets WHERE guild_id = ?",
            guild_id,
        )
        staff = await self.fetchall(
            "SELECT claimed_by AS user_id, COUNT(*) AS handled, AVG(rating) AS avg_rating FROM tickets "
            "WHERE guild_id = ? AND claimed_by IS NOT NULL GROUP BY claimed_by ORDER BY handled DESC LIMIT 10",
            guild_id,
        )
        per_type = await self.fetchall(
            "SELECT t.type_id, tt.name, COUNT(*) AS count FROM tickets t "
            "LEFT JOIN ticket_types tt ON tt.id = t.type_id WHERE t.guild_id = ? GROUP BY t.type_id "
            "ORDER BY count DESC", guild_id,
        )
        per_language = await self.fetchall(
            "SELECT COALESCE(language, '?') AS language, COUNT(*) AS count FROM tickets WHERE guild_id = ? "
            "GROUP BY language ORDER BY count DESC", guild_id,
        )
        blacklisted = await self.fetchone(
            "SELECT COUNT(*) AS n FROM blacklist WHERE guild_id = ? AND active = 1 "
            "AND (expires_at IS NULL OR expires_at > ?)", guild_id, now(),
        )
        return {**(row or {}), "staff": staff, "per_type": per_type, "per_language": per_language, "blacklisted": blacklisted["n"]}

    # ---------- one-off notices sent in old channels (never sent twice to the same channel) ----------
    async def notice_sent(self, channel_id: int, kind: str) -> bool:
        return await self.fetchone("SELECT 1 AS x FROM notices WHERE channel_id = ? AND kind = ?", channel_id, kind) is not None

    async def add_notice(self, channel_id: int, kind: str, user_id: int) -> None:
        await self.execute("INSERT OR IGNORE INTO notices (channel_id, kind, user_id, sent_at) VALUES (?, ?, ?, ?)",
                           channel_id, kind, user_id, now())

    async def count_notices(self, kind: str) -> int:
        return (await self.fetchone("SELECT COUNT(*) AS n FROM notices WHERE kind = ?", kind))["n"]

    # ---------- global bot configuration (not tied to a guild) ----------
    async def get_bot_config(self, key: str) -> dict:
        row = await self.fetchone("SELECT value FROM bot_config WHERE key = ?", key)
        try:
            value = json.loads(row["value"]) if row else {}
        except (TypeError, json.JSONDecodeError):
            value = {}
        return value if isinstance(value, dict) else {}

    async def set_bot_config(self, key: str, value: dict) -> None:
        await self.execute(
            "INSERT INTO bot_config (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            key, json.dumps(value),
        )

    # ---------- web sessions ----------
    async def create_session(self, token: str, user_id: int, username: str, avatar: str | None,
                             csrf: str, ttl: int) -> None:
        await self.execute("DELETE FROM web_sessions WHERE expires_at < ?", now())
        await self._insert_session(token, user_id, username, avatar, csrf, now() + ttl)

    async def _insert_session(self, token, user_id, username, avatar, csrf, expires_at) -> None:
        await self.execute(
            "INSERT INTO web_sessions (token, user_id, username, avatar, csrf, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            token, user_id, username, avatar, csrf, expires_at,
        )

    async def get_session(self, token: str) -> Optional[dict]:
        return await self.fetchone("SELECT * FROM web_sessions WHERE token = ? AND expires_at > ?", token, now())

    async def delete_session(self, token: str) -> None:
        await self.execute("DELETE FROM web_sessions WHERE token = ?", token)
