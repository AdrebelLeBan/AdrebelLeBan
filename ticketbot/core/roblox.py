"""Roblox group membership check (public Roblox web APIs, no key needed).

Flow: Roblox username -> user id (users.roblox.com) -> the user's groups with their role (groups.roblox.com)
-> is `group_id` among them? The result is a small JSON-serialisable dict stored on the ticket.

Never raises: network errors, rate limits and unknown names all come back as a `status`:
  member | not_member | not_found | error
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Optional

import aiohttp

log = logging.getLogger("tickets.roblox")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
TIMEOUT = aiohttp.ClientTimeout(total=6)
USER_TTL, GROUPS_TTL, GROUP_INFO_TTL = 600, 60, 3600


def clean_username(raw: str | None) -> str:
    """'@ My_Name (display name)' -> 'My_Name'. Returns '' when nothing usable is left."""
    for line in (raw or "").splitlines():
        token = line.strip().lstrip("@").split()[:1]
        if token:
            return token[0].strip("()[]<>\"'`,;")
    return ""


def user_url(user_id: int) -> str:
    return f"https://www.roblox.com/users/{user_id}/profile"


def group_url(group_id: int) -> str:
    return f"https://www.roblox.com/groups/{group_id}"


class RobloxClient:
    # class attributes so tests can point them at a local fake server
    USERS_URL = "https://users.roblox.com/v1/usernames/users"
    USER_GROUPS_URLS = ("https://groups.roblox.com/v2/users/{uid}/groups/roles",
                        "https://groups.roblox.com/v1/users/{uid}/groups/roles")
    GROUP_URL = "https://groups.roblox.com/v1/groups/{gid}"

    def __init__(self) -> None:
        self.http: aiohttp.ClientSession | None = None
        self._cache: dict[tuple, tuple[float, object]] = {}

    async def close(self) -> None:
        if self.http:
            await self.http.close()

    # ------------------------------------------------------------------ low level
    def _session(self) -> aiohttp.ClientSession:
        if self.http is None or self.http.closed:
            self.http = aiohttp.ClientSession(timeout=TIMEOUT, headers={"User-Agent": "ticket-bot"})
        return self.http

    def _cached(self, key: tuple, ttl: int, force: bool):
        hit = self._cache.get(key)
        if hit and not force and time.monotonic() - hit[0] < ttl:
            return hit[1]
        return None

    def _store(self, key: tuple, value):
        if len(self._cache) > 2000:
            self._cache.clear()
        self._cache[key] = (time.monotonic(), value)
        return value

    async def _user(self, name: str, force: bool) -> Optional[dict]:
        """{'id', 'name'} or None when the username does not exist. Raises on network / API errors."""
        key = ("user", name.casefold())
        cached = self._cached(key, USER_TTL, force)
        if cached is not None:
            return cached or None
        async with self._session().post(self.USERS_URL, json={"usernames": [name], "excludeBannedUsers": False}) as resp:
            if resp.status != 200:
                raise aiohttp.ClientError(f"users API HTTP {resp.status}")
            data = (await resp.json()).get("data") or []
        user = {"id": int(data[0]["id"]), "name": data[0].get("name") or name} if data else {}
        self._store(key, user)
        return user or None

    async def _roles(self, user_id: int, force: bool) -> list[dict]:
        key = ("groups", user_id)
        cached = self._cached(key, GROUPS_TTL, force)
        if cached is not None:
            return cached
        last = None
        for url in self.USER_GROUPS_URLS:
            async with self._session().get(url.format(uid=user_id)) as resp:
                if resp.status == 200:
                    return self._store(key, (await resp.json()).get("data") or [])
                last = resp.status
        raise aiohttp.ClientError(f"groups API HTTP {last}")

    async def group_info(self, group_id: int) -> Optional[dict]:
        """{'id', 'name', 'memberCount'} or None (unknown group, or Roblox unreachable)."""
        key = ("group", int(group_id))
        cached = self._cached(key, GROUP_INFO_TTL, False)
        if cached is not None:
            return cached or None
        try:
            async with self._session().get(self.GROUP_URL.format(gid=int(group_id))) as resp:
                if resp.status in (400, 404):   # definitely no such group: remember it
                    self._store(key, {})
                    return None
                if resp.status != 200:          # rate limit / outage: do not cache
                    return None
                data = await resp.json()
            info = {"id": int(data["id"]), "name": data.get("name") or "", "memberCount": data.get("memberCount")}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError):
            return None
        return self._store(key, info)

    async def _group_name(self, group_id: int) -> Optional[str]:
        info = await self.group_info(group_id)
        return (info or {}).get("name") or None

    # ------------------------------------------------------------------ public
    async def check(self, username: str, group_id: int, force: bool = False, user_id: int | None = None) -> dict:
        """Is `username` in group `group_id`? Always returns a dict (see module docstring).
        With a known `user_id` (re-checks) the name is not looked up again, so a renamed account still works."""
        name = clean_username(username)
        base = {"status": "error", "name": name or (username or "").strip()[:40], "user_id": None, "role": None,
                "group_id": int(group_id), "group_name": None, "checked_at": int(time.time())}
        if not user_id and not USERNAME_RE.match(name):
            return {**base, "status": "not_found"}
        try:
            user = {"id": int(user_id), "name": base["name"]} if user_id else await self._user(name, force)
            if user is None:
                return {**base, "status": "not_found"}
            base.update(name=user["name"], user_id=user["id"])
            roles = await self._roles(user["id"], force)
            for entry in roles:
                group = entry.get("group") or {}
                if int(group.get("id", 0)) == int(group_id):
                    return {**base, "status": "member", "role": (entry.get("role") or {}).get("name"),
                            "group_name": group.get("name")}
            return {**base, "status": "not_member", "group_name": await self._group_name(int(group_id))}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError) as exc:
            log.warning("Vérification Roblox impossible (%s) : %s", name, exc)
            return base
