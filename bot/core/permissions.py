import json
import logging
from typing import List, Optional
from bot.core.database import AsyncDatabase

logger = logging.getLogger("akabot.permissions")


class PermissionSystem:
    def __init__(self, db: AsyncDatabase):
        self.db = db

    async def has_permission(
        self,
        guild_id: int,
        user_id: int,
        permission: str,
        roles: List[int] = None,
    ) -> bool:
        """Check if user/roles have the given permission."""
        roles = roles or []

        # Check bypass first
        # User bypass
        row = await self.db.fetchone(
            "SELECT 1 FROM permission_bypasses WHERE guild_id = ? AND permission = ? AND target_type = 'user' AND target_id = ?",
            (guild_id, permission, user_id),
        )
        if row:
            return True

        # Role bypass
        for role_id in roles:
            row = await self.db.fetchone(
                "SELECT 1 FROM permission_bypasses WHERE guild_id = ? AND permission = ? AND target_type = 'role' AND target_id = ?",
                (guild_id, permission, role_id),
            )
            if row:
                return True

        # Direct user permission
        row = await self.db.fetchone(
            "SELECT 1 FROM permissions_config WHERE guild_id = ? AND permission = ? AND target_type = 'user' AND target_id = ?",
            (guild_id, permission, user_id),
        )
        if row:
            return True

        # Role permission
        for role_id in roles:
            row = await self.db.fetchone(
                "SELECT 1 FROM permissions_config WHERE guild_id = ? AND permission = ? AND target_type = 'role' AND target_id = ?",
                (guild_id, permission, role_id),
            )
            if row:
                return True

        # Check groups for user
        groups = await self.db.fetchall(
            "SELECT permissions FROM permission_groups WHERE guild_id = ? AND target_type = 'user' AND target_id = ?",
            (guild_id, user_id),
        )
        for g in groups:
            perms = json.loads(g["permissions"])
            if permission in perms:
                return True

        # Check groups for roles
        for role_id in roles:
            groups = await self.db.fetchall(
                "SELECT permissions FROM permission_groups WHERE guild_id = ? AND target_type = 'role' AND target_id = ?",
                (guild_id, role_id),
            )
            for g in groups:
                perms = json.loads(g["permissions"])
                if permission in perms:
                    return True

        return False

    async def add_permission(
        self,
        guild_id: int,
        permission: str,
        target_type: str,
        target_id: int,
    ):
        """Grant a permission to a user or role."""
        await self.db.execute(
            "INSERT OR IGNORE INTO permissions_config (guild_id, permission, target_type, target_id) VALUES (?, ?, ?, ?)",
            (guild_id, permission, target_type, target_id),
        )

    async def remove_permission(
        self,
        guild_id: int,
        permission: str,
        target_type: str,
        target_id: int,
    ):
        """Revoke a permission from a user or role."""
        await self.db.execute(
            "DELETE FROM permissions_config WHERE guild_id = ? AND permission = ? AND target_type = ? AND target_id = ?",
            (guild_id, permission, target_type, target_id),
        )

    async def add_bypass(
        self,
        guild_id: int,
        permission: str,
        target_type: str,
        target_id: int,
    ):
        """Add a bypass for a permission."""
        await self.db.execute(
            "INSERT OR IGNORE INTO permission_bypasses (guild_id, permission, target_type, target_id) VALUES (?, ?, ?, ?)",
            (guild_id, permission, target_type, target_id),
        )

    async def add_group(
        self,
        guild_id: int,
        group_name: str,
        target_type: str,
        target_id: int,
        permissions: List[str],
    ):
        """Add or update a permission group."""
        existing = await self.db.fetchone(
            "SELECT id FROM permission_groups WHERE guild_id = ? AND group_name = ? AND target_type = ? AND target_id = ?",
            (guild_id, group_name, target_type, target_id),
        )
        if existing:
            await self.db.execute(
                "UPDATE permission_groups SET permissions = ? WHERE guild_id = ? AND group_name = ? AND target_type = ? AND target_id = ?",
                (json.dumps(permissions), guild_id, group_name, target_type, target_id),
            )
        else:
            await self.db.execute(
                "INSERT INTO permission_groups (guild_id, group_name, target_type, target_id, permissions) VALUES (?, ?, ?, ?, ?)",
                (guild_id, group_name, target_type, target_id, json.dumps(permissions)),
            )

    async def list_permissions(self, guild_id: int):
        """List all permissions for a guild."""
        return await self.db.fetchall(
            "SELECT * FROM permissions_config WHERE guild_id = ?", (guild_id,)
        )
