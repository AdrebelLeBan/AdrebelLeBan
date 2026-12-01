# AkaBot

A comprehensive, production-ready Discord bot built with discord.py 2.x.

## Features

- **Moderation**: warn, kick, ban, tempban, mute, tempmute, cmute, clear, lock, hide, nick, derank, and more
- **Anti-Raid**: 20+ modules including mass-join detection, account age filter, lockdown mode
- **Anti-Spam**: Configurable spam detection for duplicates, fast messages, mentions, emojis, caps, links, etc.
- **Auto-Mod**: Discord AutoMod integration
- **Logging**: Logs complets par salon (`/logs setup`) : messages supprimés/modifiés, vocal, arrivées/départs, rôles, salons, serveur, bans, divers. Emojis custom [fev](https://emoji.gg/user/488465748474331148) téléversés comme emojis d'application. Les logs de modération auto (spam, insultes, liens) sont exclus.
- **Tickets**: Full ticket system with panels, transcripts, multi-panel support
- **Custom Commands**: Builder with message/embed/role/reaction support
- **Invite Filter**: Profile/status/nickname/clan filtering
- **Temp Voice Channels**: Auto-creating voice channels with owner controls
- **Support Clans**: Auto-role via status/invite/clan
- **Counters**: Member/bot/role/channel/booster counter channels
- **Giveaways**: Full giveaway system with conditions, voice requirements
- **Invite Tracking**: Track invites, leaderboard, rewards
- **Levels/XP**: Full leveling system with rewards
- **Modmail**: DM-based modmail with thread support
- **Role Menus**: Buttons/reactions/select menu role menus
- **Games**: TicTacToe, Connect4, RPS, Hangman, Minesweeper, Memory, Pairs, Pokemon, Rapido
- **Embed Editor**: Interactive embed creator/editor

## Setup

1. Clone the repository
2. Install requirements: `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in your bot token
4. Run: `python main.py`

## Configuration

Copy `.env.example` to `.env` and configure:

```
TOKEN=your_bot_token_here
PREFIX=!
DATABASE_URL=data/akabot.db
LOG_LEVEL=INFO
DEFAULT_LOCALE=fr
```

## Supported Languages

- French (fr) - Default
- English (en)
- German (de)
- Spanish (es)
- Russian (ru)
