import discord
from datetime import datetime
from typing import Optional, List


def user_mention(user: discord.User) -> str:
    return f"{user.mention} (`{user}` | `{user.id}`)"


def channel_mention(channel: discord.abc.GuildChannel) -> str:
    return f"{channel.mention} (`{channel.name}` | `{channel.id}`)"


def role_mention(role: discord.Role) -> str:
    return f"{role.mention} (`{role.name}` | `{role.id}`)"


def format_timestamp(dt: datetime, style: str = "F") -> str:
    """Format a datetime as a Discord timestamp."""
    ts = int(dt.timestamp())
    return f"<t:{ts}:{style}>"


def truncate(text: str, max_len: int = 1024) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def paginate_list(items: List, page: int, per_page: int = 10):
    """Return paginated slice and total pages."""
    total = max(1, (len(items) + per_page - 1) // per_page)
    page = max(0, min(page, total - 1))
    start = page * per_page
    return items[start : start + per_page], total, page


def bool_to_emoji(val: bool) -> str:
    return "✅" if val else "❌"


def escape_markdown(text: str) -> str:
    return discord.utils.escape_markdown(str(text))


def count_label(n: int, singular: str, plural: str = None) -> str:
    if plural is None:
        plural = singular + "s"
    return f"{n} {singular if n == 1 else plural}"
