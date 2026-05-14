import discord
from datetime import datetime
from typing import Optional


class EmbedBuilder:
    COLOR_SUCCESS = discord.Color.green()
    COLOR_ERROR = discord.Color.red()
    COLOR_WARNING = discord.Color.orange()
    COLOR_INFO = discord.Color.blue()
    COLOR_MODERATION = discord.Color(0x7289DA)
    COLOR_MUTED = discord.Color.dark_grey()

    @staticmethod
    def _base(color: discord.Color, title: str = None, description: str = None) -> discord.Embed:
        embed = discord.Embed(
            title=title,
            description=description,
            color=color,
            timestamp=datetime.utcnow(),
        )
        return embed

    @classmethod
    def success(cls, title: str = "Success", description: str = None) -> discord.Embed:
        e = cls._base(cls.COLOR_SUCCESS, f"✅ {title}", description)
        return e

    @classmethod
    def error(cls, title: str = "Error", description: str = None) -> discord.Embed:
        e = cls._base(cls.COLOR_ERROR, f"❌ {title}", description)
        return e

    @classmethod
    def warning(cls, title: str = "Warning", description: str = None) -> discord.Embed:
        e = cls._base(cls.COLOR_WARNING, f"⚠️ {title}", description)
        return e

    @classmethod
    def info(cls, title: str = "Info", description: str = None) -> discord.Embed:
        e = cls._base(cls.COLOR_INFO, f"ℹ️ {title}", description)
        return e

    @classmethod
    def moderation(
        cls,
        action: str,
        user: discord.User,
        moderator: discord.User = None,
        reason: str = None,
        duration: str = None,
        extra: dict = None,
    ) -> discord.Embed:
        e = cls._base(cls.COLOR_MODERATION, f"🔨 {action}")
        e.add_field(name="User", value=f"{user.mention} (`{user}`)", inline=True)
        if moderator:
            e.add_field(name="Moderator", value=f"{moderator.mention} (`{moderator}`)", inline=True)
        if reason:
            e.add_field(name="Reason", value=reason, inline=False)
        if duration:
            e.add_field(name="Duration", value=duration, inline=True)
        if extra:
            for k, v in extra.items():
                e.add_field(name=k, value=str(v), inline=True)
        e.set_thumbnail(url=user.display_avatar.url)
        return e

    @classmethod
    def log_event(
        cls,
        action: str,
        color: discord.Color = None,
        user: discord.User = None,
        moderator: discord.User = None,
        reason: str = None,
        **fields,
    ) -> discord.Embed:
        color = color or cls.COLOR_INFO
        e = cls._base(color, action)
        if user:
            e.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=True)
        if moderator:
            e.add_field(name="Moderator", value=f"{moderator.mention}", inline=True)
        if reason:
            e.add_field(name="Reason", value=reason, inline=False)
        for k, v in fields.items():
            if v is not None:
                e.add_field(name=k, value=str(v), inline=True)
        return e

    @classmethod
    def paginate(cls, title: str, items: list, page: int = 0, per_page: int = 10) -> discord.Embed:
        total_pages = max(1, (len(items) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        start = page * per_page
        end = start + per_page
        chunk = items[start:end]
        description = "\n".join(str(i) for i in chunk) if chunk else "No items."
        e = cls._base(cls.COLOR_INFO, title, description)
        e.set_footer(text=f"Page {page + 1}/{total_pages}")
        return e
