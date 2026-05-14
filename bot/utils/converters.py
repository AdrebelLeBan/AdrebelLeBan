import re
from datetime import timedelta
from typing import Optional


DURATION_PATTERN = re.compile(r"(\d+)\s*([smhdwMy])")

DURATION_MAP = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
    "M": 2592000,   # 30 days
    "y": 31536000,  # 365 days
}


def parse_duration(duration_str: str) -> Optional[timedelta]:
    """Parse a duration string like '1d', '2h30m', '30s' into a timedelta."""
    if not duration_str:
        return None
    total_seconds = 0
    matches = DURATION_PATTERN.findall(duration_str)
    if not matches:
        return None
    for amount, unit in matches:
        total_seconds += int(amount) * DURATION_MAP.get(unit, 0)
    if total_seconds <= 0:
        return None
    return timedelta(seconds=total_seconds)


def format_duration(td: timedelta) -> str:
    """Format a timedelta into a human-readable string."""
    total = int(td.total_seconds())
    if total <= 0:
        return "0s"
    parts = []
    for name, secs in [("y", 31536000), ("M", 2592000), ("w", 604800), ("d", 86400), ("h", 3600), ("m", 60), ("s", 1)]:
        val = total // secs
        if val > 0:
            parts.append(f"{val}{name}")
        total %= secs
    return " ".join(parts)


def format_seconds(seconds: int) -> str:
    """Format seconds into human-readable string."""
    return format_duration(timedelta(seconds=seconds))
