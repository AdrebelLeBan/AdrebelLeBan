"""Self-contained HTML transcript generator (dark, Discord-like)."""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import os
import re

import discord

MAX_INLINE_IMAGE = 1_500_000      # bytes – small images are embedded so the transcript never breaks
MAX_INLINE_TOTAL = 12_000_000

CSS = """
*{box-sizing:border-box}body{margin:0;background:#313338;color:#dbdee1;font:15px/1.4 "gg sans","Segoe UI",Roboto,sans-serif}
header{background:#1e1f22;padding:20px 28px;display:flex;gap:16px;align-items:center;border-bottom:1px solid #111}
header img{width:64px;height:64px;border-radius:50%}header h1{margin:0;font-size:20px;color:#fff}
header .meta{color:#949ba4;font-size:13px}.info{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.pill{background:#2b2d31;border-radius:12px;padding:3px 10px;font-size:12px}
main{padding:16px 0 40px}.msg{display:flex;gap:14px;padding:4px 28px}.msg:hover{background:#2e3035}
.msg.cont{padding-top:0}.msg.cont .avatar{visibility:hidden;height:0}
.avatar{width:40px;height:40px;border-radius:50%;flex:none;margin-top:4px}
.head{display:flex;gap:8px;align-items:baseline;margin-top:8px}.name{font-weight:600;color:#f2f3f5}
.bot{background:#5865f2;color:#fff;font-size:10px;border-radius:3px;padding:1px 4px;font-weight:600}
.time{color:#949ba4;font-size:12px}.content{white-space:pre-wrap;word-wrap:break-word}
.content code{background:#1e1f22;border-radius:4px;padding:1px 4px;font-family:Consolas,monospace;font-size:13px}
.content pre{background:#1e1f22;border:1px solid #111;border-radius:6px;padding:8px;white-space:pre-wrap}
.mention{background:rgba(88,101,242,.3);color:#c9cdfb;border-radius:3px;padding:0 2px}
.card{border-left:4px solid #5865f2;background:#2b2d31;border-radius:6px;padding:10px 14px;margin:6px 0;max-width:620px}
.card .t{font-weight:600;color:#fff}.att img{max-width:420px;max-height:320px;border-radius:6px;margin-top:6px;display:block}
.att a{color:#00a8fc}.file{background:#2b2d31;border:1px solid #1e1f22;border-radius:6px;padding:10px;margin-top:6px;display:inline-block}
.sys{color:#949ba4;font-style:italic;padding:6px 28px}footer{color:#949ba4;text-align:center;font-size:12px;padding:20px}
blockquote{margin:2px 0;border-left:4px solid #4e5058;padding-left:10px}
"""


def _md(text: str, message: discord.Message) -> str:
    """Tiny, safe markdown subset."""
    text = html.escape(text)
    blocks: list[str] = []

    def keep(m):
        blocks.append(f"<pre>{m.group(1)}</pre>")
        return f"\x00{len(blocks) - 1}\x00"

    text = re.sub(r"```(?:\w+\n)?(.+?)```", keep, text, flags=re.S)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"__(.+?)__", r"<u>\1</u>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text)
    text = re.sub(r"^(?:&gt;|>) (.*)$", r"<blockquote>\1</blockquote>", text, flags=re.M)
    text = re.sub(r"^#{1,3} (.*)$", r"<b>\1</b>", text, flags=re.M)
    text = re.sub(r"^-# (.*)$", r"<small>\1</small>", text, flags=re.M)
    text = re.sub(r"(https?://[^\s<]+)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', text)

    guild = message.guild

    def user(m):
        uid = int(m.group(1))
        member = (guild and guild.get_member(uid)) or discord.utils.get(message.mentions, id=uid)
        return f'<span class="mention">@{html.escape(member.display_name if member else str(uid))}</span>'

    def role(m):
        r = guild and guild.get_role(int(m.group(1)))
        return f'<span class="mention">@{html.escape(r.name if r else "rôle")}</span>'

    def chan(m):
        c = guild and guild.get_channel(int(m.group(1)))
        return f'<span class="mention">#{html.escape(c.name if c else "salon")}</span>'

    text = re.sub(r"&lt;@!?(\d+)&gt;", user, text)
    text = re.sub(r"&lt;@&amp;(\d+)&gt;", role, text)
    text = re.sub(r"&lt;#(\d+)&gt;", chan, text)
    text = re.sub(r"&lt;t:(\d+)(?::\w)?&gt;",
                  lambda m: dt.datetime.fromtimestamp(int(m.group(1))).strftime("%d/%m/%Y %H:%M"), text)
    for i, block in enumerate(blocks):
        text = text.replace(f"\x00{i}\x00", block)
    return text


def _component_texts(components) -> list[str]:
    """Extract text from Components V2 (Container, Section, TextDisplay) recursively."""
    out: list[str] = []
    for comp in components or []:
        if isinstance(comp, discord.TextDisplay):
            out.append(comp.content)
        for attr in ("children", "components"):
            children = getattr(comp, attr, None)
            if children:
                out.extend(_component_texts(children))
    return out


async def build_transcript(channel: discord.TextChannel, ticket: dict, type_name: str,
                           owner: discord.abc.User | None, limit: int = 5000,
                           labels: dict | None = None) -> tuple[str, int]:
    """Return (html, message_count). `labels` = translated header texts (ticket language)."""
    lb = {"opened": "Ouvert le", "closed": "Fermé le", "messages": "messages",
          "generated": "Transcription générée automatiquement", "lang": "fr", **(labels or {})}
    messages = [m async for m in channel.history(limit=limit, oldest_first=True)]
    inline_budget = MAX_INLINE_TOTAL
    parts: list[str] = []
    last_author, last_time = None, None

    for msg in messages:
        if msg.type not in (discord.MessageType.default, discord.MessageType.reply,
                            discord.MessageType.chat_input_command, discord.MessageType.context_menu_command):
            parts.append(f'<div class="sys">{html.escape(msg.system_content or "")}</div>')
            last_author = None
            continue
        grouped = (last_author == msg.author.id and last_time
                   and (msg.created_at - last_time).total_seconds() < 420)
        last_author, last_time = msg.author.id, msg.created_at
        body = [f'<div class="content">{_md(msg.content, msg)}</div>' if msg.content else ""]

        for text in _component_texts(msg.components):
            body.append(f'<div class="card"><div class="content">{_md(text, msg)}</div></div>')
        for emb in msg.embeds:
            color = f"#{emb.colour.value:06x}" if emb.colour else "#5865f2"
            fields = "".join(f"<div><b>{html.escape(f.name)}</b><br>{_md(f.value, msg)}</div>" for f in emb.fields)
            body.append(
                f'<div class="card" style="border-color:{color}">'
                f'<div class="t">{html.escape(emb.title or "")}</div>'
                f'<div class="content">{_md(emb.description or "", msg)}</div>{fields}</div>'
            )
        for att in msg.attachments:
            is_image = (att.content_type or "").startswith("image/")
            if is_image and att.size <= MAX_INLINE_IMAGE and inline_budget - att.size > 0:
                try:
                    data = await att.read()
                    inline_budget -= len(data)
                    src = f"data:{att.content_type};base64,{base64.b64encode(data).decode()}"
                    body.append(f'<div class="att"><img src="{src}" alt="{html.escape(att.filename)}"></div>')
                    continue
                except discord.HTTPException:
                    pass
            body.append(f'<div class="att file">📎 <a href="{html.escape(att.url)}" target="_blank">'
                        f'{html.escape(att.filename)}</a> ({att.size // 1024} Ko)</div>')

        stamp = msg.created_at.astimezone().strftime("%d/%m/%Y %H:%M")
        head = "" if grouped else (
            f'<div class="head"><span class="name" style="color:{_role_color(msg.author)}">'
            f'{html.escape(msg.author.display_name)}</span>'
            f'{"<span class=bot>BOT</span>" if msg.author.bot else ""}<span class="time">{stamp}</span></div>'
        )
        parts.append(
            f'<div class="msg{" cont" if grouped else ""}"><img class="avatar" src="{msg.author.display_avatar.url}">'
            f'<div>{head}{"".join(body)}</div></div>'
        )

    created = dt.datetime.fromtimestamp(ticket["created_at"]).strftime("%d/%m/%Y %H:%M")
    closed = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    owner_name = html.escape(str(owner) if owner else str(ticket["owner_id"]))
    icon = channel.guild.icon.url if channel.guild.icon else ""
    doc = f"""<!doctype html><html lang="{html.escape(lb['lang'])}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ticket #{ticket['number']:04d} — {html.escape(channel.guild.name)}</title><style>{CSS}</style></head>
<body><header>{f'<img src="{icon}">' if icon else ''}<div><h1>#{html.escape(channel.name)}</h1>
<div class="meta">{html.escape(channel.guild.name)} • Ticket #{ticket['number']:04d} — {html.escape(type_name)}</div>
<div class="info"><span class="pill">👤 {owner_name}</span><span class="pill">📅 {lb['opened']} {created}</span>
<span class="pill">🔒 {lb['closed']} {closed}</span><span class="pill">💬 {len(messages)} {lb['messages']}</span></div></div></header>
<main>{''.join(parts)}</main><footer>{lb['generated']} — {closed}</footer></body></html>"""
    return doc, len(messages)


def _role_color(user) -> str:
    color = getattr(user, "color", None)
    return f"#{color.value:06x}" if color and color.value else "#f2f3f5"


def save_transcript(directory: str, guild_id: int, ticket_id: int, content: str) -> str:
    folder = os.path.join(directory, str(guild_id))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{ticket_id}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def as_file(content: str, name: str) -> discord.File:
    return discord.File(io.BytesIO(content.encode("utf-8")), filename=name)
