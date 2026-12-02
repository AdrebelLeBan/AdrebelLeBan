"""The bot stays connected to a voice channel (by default the one at the very top of the server): a permanent presence.
It only sits there (self-deafened, no audio): it needs the « Connect » permission on the channel."""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Optional

import discord

if TYPE_CHECKING:
    from .bot import TicketBot

log = logging.getLogger("tickets.voice")
_warned: set[str] = set()


def top_voice_channel(guild: discord.Guild) -> Optional[discord.VoiceChannel]:
    """The voice channel shown first in the channel list: loose channels (no category) come before the categories."""
    voices = list(guild.voice_channels)
    if not voices:
        return None
    return min(voices, key=lambda c: (c.category.position if c.category else -1, c.position))


def target_channel(guild: discord.Guild, settings: dict) -> Optional[discord.abc.Connectable]:
    chosen = guild.get_channel(int(settings.get("voice_channel_id") or 0))
    if isinstance(chosen, (discord.VoiceChannel, discord.StageChannel)):
        return chosen
    return top_voice_channel(guild)


def _warn_once(key: str, text: str, *args) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(text, *args)


async def ensure_connected(bot: "TicketBot", guild: discord.Guild) -> bool:
    """Connect (or reconnect / move) to the target channel. Returns True when the bot is in place."""
    settings = await bot.db.get_settings(guild.id)
    if not settings.get("voice_stay", True):
        if guild.voice_client:
            await guild.voice_client.disconnect(force=True)
        return False
    channel = target_channel(guild, settings)
    if channel is None:
        _warn_once("none", "Aucun salon vocal sur le serveur.")
        return False
    if not channel.permissions_for(guild.me).connect:
        _warn_once(f"perm{channel.id}", "Le bot n'a pas la permission « Se connecter » dans le salon vocal %s.", channel.name)
        return False
    client = guild.voice_client
    try:
        if client and client.is_connected():
            if client.channel.id != channel.id:
                await client.move_to(channel)
                log.info("Salon vocal : déplacé vers %s", channel.name)
            return True
        if client:
            await client.disconnect(force=True)   # half-dead connection: start again cleanly
        await channel.connect(timeout=30, reconnect=True, self_deaf=True)
        log.info("Connecté au salon vocal %s", channel.name)
        return True
    except (discord.ClientException, discord.HTTPException, asyncio.TimeoutError, RuntimeError) as exc:
        # RuntimeError / ClientException: the voice libraries (PyNaCl, davey) are missing
        _warn_once(f"err{channel.id}:{type(exc).__name__}", "Connexion vocale impossible (%s) : %s", channel.name, exc or type(exc).__name__)
        return False
