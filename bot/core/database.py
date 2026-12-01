import aiosqlite
import logging
from typing import Any, Optional, List, Dict
from config import config

logger = logging.getLogger("akabot.database")


class AsyncDatabase:
    def __init__(self):
        self.db_path = config.DATABASE_URL
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self):
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self.create_tables()
        logger.info("Database connected")

    async def close(self):
        if self._conn:
            await self._conn.close()
            logger.info("Database closed")

    async def execute(self, query: str, params: tuple = ()) -> aiosqlite.Cursor:
        cursor = await self._conn.execute(query, params)
        await self._conn.commit()
        return cursor

    async def fetchone(self, query: str, params: tuple = ()) -> Optional[aiosqlite.Row]:
        cursor = await self._conn.execute(query, params)
        return await cursor.fetchone()

    async def fetchall(self, query: str, params: tuple = ()) -> List[aiosqlite.Row]:
        cursor = await self._conn.execute(query, params)
        return await cursor.fetchall()

    async def create_tables(self):
        tables = [
            """CREATE TABLE IF NOT EXISTS guilds (
                guild_id INTEGER PRIMARY KEY,
                prefix TEXT DEFAULT '!',
                locale TEXT DEFAULT 'fr',
                logs_channel INTEGER,
                internal_logs_channel INTEGER,
                modmail_channel INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS mutes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT,
                expires_at TIMESTAMP,
                active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS bans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT,
                expires_at TIMESTAMP,
                active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS sanctions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                reason TEXT,
                duration TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                user_id INTEGER,
                moderator_id INTEGER,
                reason TEXT,
                extra TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS internal_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                user_id INTEGER NOT NULL,
                command TEXT NOT NULL,
                args TEXT,
                result TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                panel_id INTEGER,
                status TEXT DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS ticket_panels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER,
                title TEXT NOT NULL,
                description TEXT,
                button_label TEXT DEFAULT 'Create Ticket',
                category_id INTEGER,
                staff_role_id INTEGER,
                ticket_type TEXT DEFAULT 'channel',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS ticket_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                content TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS custom_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                response_type TEXT DEFAULT 'message',
                content TEXT,
                embed_data TEXT,
                add_roles TEXT,
                remove_roles TEXT,
                reactions TEXT,
                cooldown INTEGER DEFAULT 0,
                response_target TEXT DEFAULT 'here',
                target_channel INTEGER,
                dm_user INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(guild_id, name)
            )""",
            """CREATE TABLE IF NOT EXISTS invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                inviter_id INTEGER NOT NULL,
                invitee_id INTEGER NOT NULL,
                invite_code TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS invite_counts (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                total INTEGER DEFAULT 0,
                bonus INTEGER DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS invite_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                invites_needed INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS levels (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                xp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 0,
                last_message TIMESTAMP,
                PRIMARY KEY (guild_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS level_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                level_needed INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS level_config (
                guild_id INTEGER PRIMARY KEY,
                xp_min INTEGER DEFAULT 10,
                xp_max INTEGER DEFAULT 25,
                cooldown INTEGER DEFAULT 60,
                levelup_channel INTEGER,
                levelup_message TEXT,
                ignored_channels TEXT DEFAULT '[]'
            )""",
            """CREATE TABLE IF NOT EXISTS giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER,
                host_id INTEGER NOT NULL,
                prize TEXT NOT NULL,
                winners_count INTEGER DEFAULT 1,
                entries TEXT DEFAULT '[]',
                required_roles TEXT DEFAULT '[]',
                required_servers TEXT DEFAULT '[]',
                min_account_age INTEGER DEFAULT 0,
                imposed_winners TEXT DEFAULT '[]',
                require_voice INTEGER DEFAULT 0,
                mode TEXT DEFAULT 'button',
                ends_at TIMESTAMP NOT NULL,
                ended INTEGER DEFAULT 0,
                winners TEXT DEFAULT '[]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS rolemenu (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER,
                title TEXT NOT NULL,
                mode TEXT DEFAULT 'buttons',
                filter_type TEXT DEFAULT 'toggle',
                roles TEXT DEFAULT '[]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS tempvoc_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                owner_id INTEGER NOT NULL,
                panel_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS tempvoc_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                panel_channel_id INTEGER NOT NULL,
                category_id INTEGER,
                channel_name TEXT DEFAULT '{username}''s Channel',
                max_channels INTEGER DEFAULT 0,
                required_roles TEXT DEFAULT '[]',
                forbidden_roles TEXT DEFAULT '[]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS counters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                counter_type TEXT NOT NULL,
                template TEXT NOT NULL,
                role_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS modmail (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                thread_id INTEGER,
                status TEXT DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS modmail_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                modmail_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                content TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS modmail_blacklist (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS antispam_config (
                guild_id INTEGER PRIMARY KEY,
                enabled INTEGER DEFAULT 1,
                duplicate_enabled INTEGER DEFAULT 1,
                duplicate_threshold INTEGER DEFAULT 3,
                fast_enabled INTEGER DEFAULT 1,
                fast_threshold INTEGER DEFAULT 5,
                fast_window INTEGER DEFAULT 5,
                mention_enabled INTEGER DEFAULT 1,
                mention_threshold INTEGER DEFAULT 5,
                emoji_enabled INTEGER DEFAULT 1,
                emoji_threshold INTEGER DEFAULT 10,
                caps_enabled INTEGER DEFAULT 1,
                caps_percentage INTEGER DEFAULT 70,
                link_enabled INTEGER DEFAULT 1,
                link_threshold INTEGER DEFAULT 3,
                attachment_enabled INTEGER DEFAULT 1,
                attachment_threshold INTEGER DEFAULT 5,
                line_enabled INTEGER DEFAULT 1,
                line_threshold INTEGER DEFAULT 15,
                invite_enabled INTEGER DEFAULT 1,
                action TEXT DEFAULT 'warn',
                ignored_channels TEXT DEFAULT '[]',
                ignored_roles TEXT DEFAULT '[]'
            )""",
            """CREATE TABLE IF NOT EXISTS antiraid_config (
                guild_id INTEGER PRIMARY KEY,
                enabled INTEGER DEFAULT 1,
                mass_join_enabled INTEGER DEFAULT 1,
                mass_join_threshold INTEGER DEFAULT 10,
                mass_join_window INTEGER DEFAULT 10,
                min_account_age INTEGER DEFAULT 7,
                account_age_enabled INTEGER DEFAULT 1,
                avatar_filter_enabled INTEGER DEFAULT 0,
                bot_detection_enabled INTEGER DEFAULT 1,
                mass_mention_enabled INTEGER DEFAULT 1,
                mass_mention_threshold INTEGER DEFAULT 10,
                webhook_spam_enabled INTEGER DEFAULT 1,
                invite_flood_enabled INTEGER DEFAULT 1,
                lockdown_active INTEGER DEFAULT 0,
                action TEXT DEFAULT 'kick',
                whitelist_roles TEXT DEFAULT '[]'
            )""",
            """CREATE TABLE IF NOT EXISTS permissions_config (
                guild_id INTEGER NOT NULL,
                permission TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, permission, target_type, target_id)
            )""",
            """CREATE TABLE IF NOT EXISTS permission_groups (
                guild_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                permissions TEXT DEFAULT '[]',
                PRIMARY KEY (guild_id, group_name, target_type, target_id)
            )""",
            """CREATE TABLE IF NOT EXISTS permission_bypasses (
                guild_id INTEGER NOT NULL,
                permission TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, permission, target_type, target_id)
            )""",
            """CREATE TABLE IF NOT EXISTS games_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                game_type TEXT NOT NULL,
                player1_id INTEGER NOT NULL,
                player2_id INTEGER,
                state TEXT DEFAULT '{}',
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS invite_filter (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                filter_type TEXT NOT NULL,
                pattern TEXT NOT NULL,
                action TEXT DEFAULT 'warn',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS support_triggers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                trigger_type TEXT NOT NULL,
                value TEXT NOT NULL,
                role_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                note TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS channel_mutes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(guild_id, channel_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS log_channels (
                guild_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                channel_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, category)
            )""",
            """CREATE TABLE IF NOT EXISTS log_ignored_channels (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, channel_id)
            )""",
        ]
        for table in tables:
            await self._conn.execute(table)
        await self._conn.commit()
        logger.info("Database tables created/verified")

    # --- Guild methods ---
    async def get_guild(self, guild_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM guilds WHERE guild_id = ?", (guild_id,))

    async def ensure_guild(self, guild_id: int):
        await self.execute(
            "INSERT OR IGNORE INTO guilds (guild_id) VALUES (?)", (guild_id,)
        )

    async def update_guild(self, guild_id: int, **kwargs):
        await self.ensure_guild(guild_id)
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [guild_id]
        await self.execute(f"UPDATE guilds SET {sets} WHERE guild_id = ?", tuple(vals))

    # --- Warning methods ---
    async def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str) -> int:
        cursor = await self.execute(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, reason),
        )
        return cursor.lastrowid

    async def get_warnings(self, guild_id: int, user_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY created_at DESC",
            (guild_id, user_id),
        )

    async def count_warnings(self, guild_id: int, user_id: int) -> int:
        row = await self.fetchone(
            "SELECT COUNT(*) as cnt FROM warnings WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return row["cnt"] if row else 0

    # --- Mute methods ---
    async def add_mute(self, guild_id: int, user_id: int, moderator_id: int, reason: str, expires_at=None) -> int:
        cursor = await self.execute(
            "INSERT INTO mutes (guild_id, user_id, moderator_id, reason, expires_at) VALUES (?, ?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, reason, expires_at),
        )
        return cursor.lastrowid

    async def get_active_mutes(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM mutes WHERE guild_id = ? AND active = 1", (guild_id,)
        )

    async def deactivate_mute(self, guild_id: int, user_id: int):
        await self.execute(
            "UPDATE mutes SET active = 0 WHERE guild_id = ? AND user_id = ? AND active = 1",
            (guild_id, user_id),
        )

    # --- Ban methods ---
    async def add_ban(self, guild_id: int, user_id: int, moderator_id: int, reason: str, expires_at=None) -> int:
        cursor = await self.execute(
            "INSERT INTO bans (guild_id, user_id, moderator_id, reason, expires_at) VALUES (?, ?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, reason, expires_at),
        )
        return cursor.lastrowid

    async def get_active_bans(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM bans WHERE guild_id = ? AND active = 1 ORDER BY created_at DESC",
            (guild_id,),
        )

    async def deactivate_ban(self, guild_id: int, user_id: int):
        await self.execute(
            "UPDATE bans SET active = 0 WHERE guild_id = ? AND user_id = ? AND active = 1",
            (guild_id, user_id),
        )

    # --- Sanction methods ---
    async def add_sanction(self, guild_id: int, user_id: int, moderator_id: int, sanction_type: str, reason: str, duration: str = None) -> int:
        cursor = await self.execute(
            "INSERT INTO sanctions (guild_id, user_id, moderator_id, type, reason, duration) VALUES (?, ?, ?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, sanction_type, reason, duration),
        )
        return cursor.lastrowid

    async def get_sanctions(self, guild_id: int, user_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM sanctions WHERE guild_id = ? AND user_id = ? ORDER BY created_at DESC",
            (guild_id, user_id),
        )

    # --- Log methods ---
    async def add_log(self, guild_id: int, action: str, user_id: int = None, moderator_id: int = None, reason: str = None, extra: str = None):
        await self.execute(
            "INSERT INTO logs (guild_id, action, user_id, moderator_id, reason, extra) VALUES (?, ?, ?, ?, ?, ?)",
            (guild_id, action, user_id, moderator_id, reason, extra),
        )

    async def add_internal_log(self, guild_id: int, user_id: int, command: str, args: str = None, result: str = None):
        await self.execute(
            "INSERT INTO internal_logs (guild_id, user_id, command, args, result) VALUES (?, ?, ?, ?, ?)",
            (guild_id, user_id, command, args, result),
        )

    # --- Ticket methods ---
    async def create_ticket(self, guild_id: int, channel_id: int, user_id: int, panel_id: int = None) -> int:
        cursor = await self.execute(
            "INSERT INTO tickets (guild_id, channel_id, user_id, panel_id) VALUES (?, ?, ?, ?)",
            (guild_id, channel_id, user_id, panel_id),
        )
        return cursor.lastrowid

    async def get_ticket(self, channel_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM tickets WHERE channel_id = ? AND status = 'open'", (channel_id,))

    async def close_ticket(self, ticket_id: int):
        await self.execute(
            "UPDATE tickets SET status = 'closed', closed_at = CURRENT_TIMESTAMP WHERE id = ?",
            (ticket_id,),
        )

    async def create_ticket_panel(self, guild_id: int, channel_id: int, title: str, description: str, button_label: str, category_id: int = None, staff_role_id: int = None, ticket_type: str = "channel") -> int:
        cursor = await self.execute(
            "INSERT INTO ticket_panels (guild_id, channel_id, title, description, button_label, category_id, staff_role_id, ticket_type) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, title, description, button_label, category_id, staff_role_id, ticket_type),
        )
        return cursor.lastrowid

    async def get_ticket_panel(self, panel_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM ticket_panels WHERE id = ?", (panel_id,))

    async def update_ticket_panel_message(self, panel_id: int, message_id: int):
        await self.execute("UPDATE ticket_panels SET message_id = ? WHERE id = ?", (message_id, panel_id))

    async def get_ticket_panels(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM ticket_panels WHERE guild_id = ?", (guild_id,))

    # --- Level methods ---
    async def get_level(self, guild_id: int, user_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM levels WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    async def ensure_level(self, guild_id: int, user_id: int):
        await self.execute("INSERT OR IGNORE INTO levels (guild_id, user_id) VALUES (?, ?)", (guild_id, user_id))

    async def add_xp(self, guild_id: int, user_id: int, xp: int):
        await self.ensure_level(guild_id, user_id)
        await self.execute(
            "UPDATE levels SET xp = xp + ?, last_message = CURRENT_TIMESTAMP WHERE guild_id = ? AND user_id = ?",
            (xp, guild_id, user_id),
        )

    async def set_xp(self, guild_id: int, user_id: int, xp: int):
        await self.ensure_level(guild_id, user_id)
        await self.execute(
            "UPDATE levels SET xp = ?, level = ? WHERE guild_id = ? AND user_id = ?",
            (xp, self._xp_to_level(xp), guild_id, user_id),
        )

    def _xp_to_level(self, xp: int) -> int:
        level = 0
        while xp >= self._level_xp(level + 1):
            xp -= self._level_xp(level + 1)
            level += 1
        return level

    def _level_xp(self, level: int) -> int:
        return 5 * (level ** 2) + 50 * level + 100

    async def get_leaderboard(self, guild_id: int, limit: int = 10) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM levels WHERE guild_id = ? ORDER BY xp DESC LIMIT ?",
            (guild_id, limit),
        )

    async def get_level_rewards(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM level_rewards WHERE guild_id = ? ORDER BY level_needed", (guild_id,))

    async def add_level_reward(self, guild_id: int, level_needed: int, role_id: int) -> int:
        cursor = await self.execute(
            "INSERT INTO level_rewards (guild_id, level_needed, role_id) VALUES (?, ?, ?)",
            (guild_id, level_needed, role_id),
        )
        return cursor.lastrowid

    async def remove_level_reward(self, reward_id: int):
        await self.execute("DELETE FROM level_rewards WHERE id = ?", (reward_id,))

    async def get_level_config(self, guild_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM level_config WHERE guild_id = ?", (guild_id,))

    async def update_level_config(self, guild_id: int, **kwargs):
        await self.execute("INSERT OR IGNORE INTO level_config (guild_id) VALUES (?)", (guild_id,))
        if kwargs:
            sets = ", ".join(f"{k} = ?" for k in kwargs)
            vals = list(kwargs.values()) + [guild_id]
            await self.execute(f"UPDATE level_config SET {sets} WHERE guild_id = ?", tuple(vals))

    # --- Giveaway methods ---
    async def create_giveaway(self, guild_id: int, channel_id: int, host_id: int, prize: str, winners_count: int, ends_at, mode: str = "button", **kwargs) -> int:
        import json
        cursor = await self.execute(
            "INSERT INTO giveaways (guild_id, channel_id, host_id, prize, winners_count, ends_at, mode, required_roles, required_servers, min_account_age, imposed_winners, require_voice) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, host_id, prize, winners_count, ends_at, mode,
             json.dumps(kwargs.get("required_roles", [])),
             json.dumps(kwargs.get("required_servers", [])),
             kwargs.get("min_account_age", 0),
             json.dumps(kwargs.get("imposed_winners", [])),
             1 if kwargs.get("require_voice") else 0),
        )
        return cursor.lastrowid

    async def get_giveaway(self, giveaway_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))

    async def get_giveaway_by_message(self, message_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM giveaways WHERE message_id = ?", (message_id,))

    async def update_giveaway(self, giveaway_id: int, **kwargs):
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [giveaway_id]
        await self.execute(f"UPDATE giveaways SET {sets} WHERE id = ?", tuple(vals))

    async def get_active_giveaways(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM giveaways WHERE guild_id = ? AND ended = 0 ORDER BY ends_at",
            (guild_id,),
        )

    # --- Invite methods ---
    async def track_invite(self, guild_id: int, inviter_id: int, invitee_id: int, invite_code: str):
        await self.execute(
            "INSERT INTO invites (guild_id, inviter_id, invitee_id, invite_code) VALUES (?, ?, ?, ?)",
            (guild_id, inviter_id, invitee_id, invite_code),
        )
        await self.execute(
            "INSERT OR IGNORE INTO invite_counts (guild_id, user_id) VALUES (?, ?)",
            (guild_id, inviter_id),
        )
        await self.execute(
            "UPDATE invite_counts SET total = total + 1 WHERE guild_id = ? AND user_id = ?",
            (guild_id, inviter_id),
        )

    async def get_invite_count(self, guild_id: int, user_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM invite_counts WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    async def adjust_invites(self, guild_id: int, user_id: int, amount: int):
        await self.execute("INSERT OR IGNORE INTO invite_counts (guild_id, user_id) VALUES (?, ?)", (guild_id, user_id))
        await self.execute(
            "UPDATE invite_counts SET bonus = bonus + ? WHERE guild_id = ? AND user_id = ?",
            (amount, guild_id, user_id),
        )

    async def reset_invites(self, guild_id: int, user_id: int):
        await self.execute(
            "UPDATE invite_counts SET total = 0, bonus = 0 WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )

    async def get_invite_leaderboard(self, guild_id: int, limit: int = 10) -> List[aiosqlite.Row]:
        return await self.fetchall(
            "SELECT * FROM invite_counts WHERE guild_id = ? ORDER BY (total + bonus) DESC LIMIT ?",
            (guild_id, limit),
        )

    async def get_invite_rewards(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM invite_rewards WHERE guild_id = ? ORDER BY invites_needed", (guild_id,))

    async def add_invite_reward(self, guild_id: int, invites_needed: int, role_id: int) -> int:
        cursor = await self.execute(
            "INSERT INTO invite_rewards (guild_id, invites_needed, role_id) VALUES (?, ?, ?)",
            (guild_id, invites_needed, role_id),
        )
        return cursor.lastrowid

    async def remove_invite_reward(self, reward_id: int):
        await self.execute("DELETE FROM invite_rewards WHERE id = ?", (reward_id,))

    # --- Modmail methods ---
    async def create_modmail(self, guild_id: int, user_id: int, thread_id: int) -> int:
        cursor = await self.execute(
            "INSERT INTO modmail (guild_id, user_id, thread_id) VALUES (?, ?, ?)",
            (guild_id, user_id, thread_id),
        )
        return cursor.lastrowid

    async def get_open_modmail(self, guild_id: int, user_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone(
            "SELECT * FROM modmail WHERE guild_id = ? AND user_id = ? AND status = 'open'",
            (guild_id, user_id),
        )

    async def close_modmail(self, modmail_id: int):
        await self.execute(
            "UPDATE modmail SET status = 'closed', closed_at = CURRENT_TIMESTAMP WHERE id = ?",
            (modmail_id,),
        )

    async def is_modmail_blacklisted(self, guild_id: int, user_id: int) -> bool:
        row = await self.fetchone(
            "SELECT 1 FROM modmail_blacklist WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return row is not None

    async def blacklist_modmail(self, guild_id: int, user_id: int):
        await self.execute("INSERT OR IGNORE INTO modmail_blacklist (guild_id, user_id) VALUES (?, ?)", (guild_id, user_id))

    async def unblacklist_modmail(self, guild_id: int, user_id: int):
        await self.execute("DELETE FROM modmail_blacklist WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    # --- Rolemenu methods ---
    async def create_rolemenu(self, guild_id: int, channel_id: int, title: str, mode: str = "buttons", filter_type: str = "toggle") -> int:
        cursor = await self.execute(
            "INSERT INTO rolemenu (guild_id, channel_id, title, mode, filter_type) VALUES (?, ?, ?, ?, ?)",
            (guild_id, channel_id, title, mode, filter_type),
        )
        return cursor.lastrowid

    async def get_rolemenu_by_message(self, message_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM rolemenu WHERE message_id = ?", (message_id,))

    async def update_rolemenu(self, rolemenu_id: int, **kwargs):
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [rolemenu_id]
        await self.execute(f"UPDATE rolemenu SET {sets} WHERE id = ?", tuple(vals))

    # --- TempVoc methods ---
    async def create_tempvoc_panel(self, guild_id: int, panel_channel_id: int, category_id: int = None, channel_name: str = "{username}'s Channel") -> int:
        cursor = await self.execute(
            "INSERT INTO tempvoc_config (guild_id, panel_channel_id, category_id, channel_name) VALUES (?, ?, ?, ?)",
            (guild_id, panel_channel_id, category_id, channel_name),
        )
        return cursor.lastrowid

    async def get_tempvoc_panel(self, channel_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM tempvoc_config WHERE panel_channel_id = ?", (channel_id,))

    async def get_tempvoc_panels(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM tempvoc_config WHERE guild_id = ?", (guild_id,))

    async def create_tempvoc_channel(self, guild_id: int, channel_id: int, owner_id: int, panel_id: int = None) -> int:
        cursor = await self.execute(
            "INSERT INTO tempvoc_channels (guild_id, channel_id, owner_id, panel_id) VALUES (?, ?, ?, ?)",
            (guild_id, channel_id, owner_id, panel_id),
        )
        return cursor.lastrowid

    async def get_tempvoc_channel(self, channel_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM tempvoc_channels WHERE channel_id = ?", (channel_id,))

    async def delete_tempvoc_channel(self, channel_id: int):
        await self.execute("DELETE FROM tempvoc_channels WHERE channel_id = ?", (channel_id,))

    # --- Counter methods ---
    async def create_counter(self, guild_id: int, channel_id: int, counter_type: str, template: str, role_id: int = None) -> int:
        cursor = await self.execute(
            "INSERT INTO counters (guild_id, channel_id, counter_type, template, role_id) VALUES (?, ?, ?, ?, ?)",
            (guild_id, channel_id, counter_type, template, role_id),
        )
        return cursor.lastrowid

    async def get_counters(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM counters WHERE guild_id = ?", (guild_id,))

    async def delete_counter(self, counter_id: int):
        await self.execute("DELETE FROM counters WHERE id = ?", (counter_id,))

    # --- Antispam config ---
    async def get_antispam_config(self, guild_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM antispam_config WHERE guild_id = ?", (guild_id,))

    async def ensure_antispam_config(self, guild_id: int):
        await self.execute("INSERT OR IGNORE INTO antispam_config (guild_id) VALUES (?)", (guild_id,))

    async def update_antispam_config(self, guild_id: int, **kwargs):
        await self.ensure_antispam_config(guild_id)
        if kwargs:
            sets = ", ".join(f"{k} = ?" for k in kwargs)
            vals = list(kwargs.values()) + [guild_id]
            await self.execute(f"UPDATE antispam_config SET {sets} WHERE guild_id = ?", tuple(vals))

    # --- Antiraid config ---
    async def get_antiraid_config(self, guild_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone("SELECT * FROM antiraid_config WHERE guild_id = ?", (guild_id,))

    async def ensure_antiraid_config(self, guild_id: int):
        await self.execute("INSERT OR IGNORE INTO antiraid_config (guild_id) VALUES (?)", (guild_id,))

    async def update_antiraid_config(self, guild_id: int, **kwargs):
        await self.ensure_antiraid_config(guild_id)
        if kwargs:
            sets = ", ".join(f"{k} = ?" for k in kwargs)
            vals = list(kwargs.values()) + [guild_id]
            await self.execute(f"UPDATE antiraid_config SET {sets} WHERE guild_id = ?", tuple(vals))

    # --- Invite filter ---
    async def add_invite_filter(self, guild_id: int, filter_type: str, pattern: str, action: str) -> int:
        cursor = await self.execute(
            "INSERT INTO invite_filter (guild_id, filter_type, pattern, action) VALUES (?, ?, ?, ?)",
            (guild_id, filter_type, pattern, action),
        )
        return cursor.lastrowid

    async def get_invite_filters(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM invite_filter WHERE guild_id = ?", (guild_id,))

    async def remove_invite_filter(self, filter_id: int):
        await self.execute("DELETE FROM invite_filter WHERE id = ?", (filter_id,))

    # --- Support triggers ---
    async def add_support_trigger(self, guild_id: int, trigger_type: str, value: str, role_id: int) -> int:
        cursor = await self.execute(
            "INSERT INTO support_triggers (guild_id, trigger_type, value, role_id) VALUES (?, ?, ?, ?)",
            (guild_id, trigger_type, value, role_id),
        )
        return cursor.lastrowid

    async def get_support_triggers(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM support_triggers WHERE guild_id = ?", (guild_id,))

    async def remove_support_trigger(self, trigger_id: int):
        await self.execute("DELETE FROM support_triggers WHERE id = ?", (trigger_id,))

    # --- Notes ---
    async def add_note(self, guild_id: int, user_id: int, moderator_id: int, note: str) -> int:
        cursor = await self.execute(
            "INSERT INTO notes (guild_id, user_id, moderator_id, note) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, note),
        )
        return cursor.lastrowid

    async def get_notes(self, guild_id: int, user_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM notes WHERE guild_id = ? AND user_id = ? ORDER BY created_at DESC", (guild_id, user_id))

    # --- Channel mutes ---
    async def add_channel_mute(self, guild_id: int, channel_id: int, user_id: int, moderator_id: int, reason: str):
        await self.execute(
            "INSERT OR IGNORE INTO channel_mutes (guild_id, channel_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?, ?)",
            (guild_id, channel_id, user_id, moderator_id, reason),
        )

    async def remove_channel_mute(self, guild_id: int, channel_id: int, user_id: int):
        await self.execute(
            "DELETE FROM channel_mutes WHERE guild_id = ? AND channel_id = ? AND user_id = ?",
            (guild_id, channel_id, user_id),
        )

    async def get_channel_mute(self, guild_id: int, channel_id: int, user_id: int) -> Optional[aiosqlite.Row]:
        return await self.fetchone(
            "SELECT * FROM channel_mutes WHERE guild_id = ? AND channel_id = ? AND user_id = ?",
            (guild_id, channel_id, user_id),
        )

    # --- Custom commands ---
    async def get_custom_command(self, guild_id: int, name: str) -> Optional[aiosqlite.Row]:
        return await self.fetchone(
            "SELECT * FROM custom_commands WHERE guild_id = ? AND name = ? AND enabled = 1",
            (guild_id, name),
        )

    async def get_custom_commands(self, guild_id: int) -> List[aiosqlite.Row]:
        return await self.fetchall("SELECT * FROM custom_commands WHERE guild_id = ?", (guild_id,))

    async def create_custom_command(self, guild_id: int, name: str, **kwargs) -> int:
        cols = ["guild_id", "name"] + list(kwargs.keys())
        vals = [guild_id, name] + list(kwargs.values())
        placeholders = ", ".join("?" for _ in vals)
        col_str = ", ".join(cols)
        cursor = await self.execute(
            f"INSERT INTO custom_commands ({col_str}) VALUES ({placeholders})", tuple(vals)
        )
        return cursor.lastrowid

    async def update_custom_command(self, guild_id: int, name: str, **kwargs):
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [guild_id, name]
        await self.execute(
            f"UPDATE custom_commands SET {sets} WHERE guild_id = ? AND name = ?", tuple(vals)
        )

    async def delete_custom_command(self, guild_id: int, name: str):
        await self.execute("DELETE FROM custom_commands WHERE guild_id = ? AND name = ?", (guild_id, name))
