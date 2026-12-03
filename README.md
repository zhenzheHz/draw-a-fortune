# draw-a-fortune

**English** | [繁體中文](README.zh-TW.md)

A daily fortune-drawing Discord bot inspired by Luogu's "今日運勢" (today's fortune). The 宜 / 忌 ("good to do" / "avoid today") items and achievements are themed around competitive programming and software engineering.

Built with Python 3.11+, discord.py 2.x and SQLite (aiosqlite). The bot's user-facing text is in Traditional Chinese.

## Features

| Command | Description | Cooldown |
|---|---|---|
| `/抽籤` | Draw today's fortune, once per day (day boundary in Asia/Taipei): a fortune level, 2–3 宜 and 2–3 忌 items, a lucky color, a lucky number, and your check-in streak. Running it again the same day shows the same result. | 5 s |
| `/運勢紀錄` | This month's draws, per-level counts and your streak | 5 s |
| `/排行` | Today's and this week's leaderboards for the current server. The weekly board ranks by average score and requires at least 3 draws this week. Server only. | 10 s |
| `/祈福 對象:@user` | Bless someone: +1 to their score today. 3 per day; can't target yourself or bots. | 5 s |
| `/成就` | Your unlocked and locked achievements (only visible to you) | 5 s |

How it works:

- **Deterministic draws**: the RNG seed is `sha256("user_id:YYYY-MM-DD")`, so the same user always gets the same result on the same day, even across restarts.
- **Shared across servers**: draws, streaks, blessings and achievements belong to the user, not the server.
- **Per-server leaderboards**: only users who have used a command in that server (or been blessed there) appear. With default intents the bot can't see who left, so former members stay listed; when the bot is removed from a server, that server's list is cleared.
- **Streaks**: drawing the day after your last draw adds 1; missing a day resets it to 0.
- **Daily score**: level score + 1 per blessing received that day. Blessings never change the drawn level.
- **Achievements**: announced in the `/抽籤` or `/祈福` reply when unlocked. Rare achievements hide their conditions until unlocked.

## Getting started

```bash
python3.11 -m venv .venv          # any Python 3.11+
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # fill in DISCORD_TOKEN, and GUILD_ID for development
python bot.py
```

### Discord setup

1. Create an application in the [Developer Portal](https://discord.com/developers/applications) and copy the token from the **Bot** page. Only the default intents are needed; no privileged intents.
2. Invite the bot with the `bot` and `applications.commands` scopes and the **Send Messages** and **Embed Links** permissions.

### Command sync

- With `GUILD_ID` set, commands sync to that server only and appear immediately. Use this for development.
- With `GUILD_ID` empty, commands sync globally and can take up to an hour to appear.
- When switching from guild sync to global sync, the old guild commands remain and show up twice in that server. Clear them with `tree.clear_commands(guild=...)` and sync once more.

## Configuration (`data/*.json`)

Changes take effect on the next command, without restarting the bot. If a file is invalid, the previous data stays in use and the error is logged. Invalid data at startup stops the bot with a message that names the problem.

| File | Contents |
|---|---|
| `levels.json` | Fortune levels: `name`, `weight` (draw weight), `score` (leaderboard score), `color` (embed color) |
| `activities.json` | 宜 / 忌 items: `name`, `good` (text when it appears as 宜), `bad` (text when it appears as 忌). An item with only `bad` can only appear as 忌, and vice versa. |
| `colors.json` | Lucky colors: `name`, `hex` |
| `rules.json` | Item counts, lucky-number range, blessing limit and bonus, leaderboard size, and the weekly minimum days (`week_min_days`, 1–7) |
| `achievements.json` | Achievements, see below |

Changing weights or items changes the result for anyone who hasn't drawn yet today. Results that have already been drawn are stored and stay the same.

### Achievements

Each achievement has a `name`, `description` and `type`, plus optional `icon` (emoji, default 🏆), `threshold` (default 1) and `rare`.

| `type` | Condition | Extra fields |
|---|---|---|
| `draw_total` | Total number of draws | |
| `streak` | Current check-in streak | |
| `level_count` | Times a level was drawn | `level` |
| `level_consecutive` | Same level N days in a row, ending today | `level` |
| `level_sequence` | These levels in order on consecutive days, ending today | `levels`, e.g. `["大吉", "大凶"]` |
| `level_all` | Every level drawn at least once | |
| `good_count` / `bad_count` | Days an item appeared as 宜 / 忌 | `activity` |
| `lucky_number` | Times a lucky number was drawn | `number` |
| `combo` | On a single day: drew a level, and/or an item appeared as 宜, and/or an item appeared as 忌 | at least one of `level`, `good`, `bad` |
| `bless_given` / `bless_received` | Total blessings given / received | |

Unknown level or item names, and impossible conditions such as requiring a 忌-only item to appear as 宜, are rejected at startup.

## Database

Tables are created automatically on startup with `CREATE TABLE IF NOT EXISTS`; there are no manual migrations.

| Table | Purpose |
|---|---|
| `draws` | One row per user per day. The 宜 / 忌 items are stored as a snapshot. |
| `streaks` | Current and best streak |
| `blessings` | Blessing log |
| `achievements` | Unlocked achievements |
| `guild_members` | Who has used the bot in which server; used to filter leaderboards |

## Deployment (systemd)

The code is owned by root and the bot runs as a dedicated `fortune` user that can only read it. The database and logs live under `/var/lib` and `/var/log`, readable and writable only by the bot.

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin fortune
sudo git clone https://github.com/zhenzheHz/draw-a-fortune.git /opt/draw-a-fortune
cd /opt/draw-a-fortune
sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env && sudo nano .env       # set DISCORD_TOKEN
sudo chown root:fortune .env && sudo chmod 640 .env
sudo cp deploy/*.service deploy/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fortune-bot fortune-backup.timer
```

- **Database**: `/var/lib/fortune-bot/fortune.db`
- **Logs**: `journalctl -u fortune-bot -f`, or `/var/log/fortune-bot/bot.log` (rotated, 5 files × 5 MB).
- **Daily backup**: `fortune-backup.timer` runs at 04:00 Asia/Taipei, writes to `/var/lib/fortune-bot/backups/` and keeps the latest 14 copies.
- **Restore**: `sudo systemctl stop fortune-bot`, replace `fortune.db` with a backup, delete `fortune.db-wal` and `fortune.db-shm`, make sure the file is owned by `fortune`, then start it again.
- The units enable systemd sandboxing: read-only system, no extra privileges, network access only.

## Security

- **Never commit `.env` or your token**; `.gitignore` already excludes it. If the token leaks, reset it in the Developer Portal under **Bot → Reset Token**.
- User-chosen names are markdown-escaped before they go into messages, so they can't inject disguised links. Blessing messages only ping the blessed user, never `@everyone` or roles.
- Leaderboards only show a user's name from **that** server, so nicknames from other servers don't leak.
- To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover deterministic draws (including under different `PYTHONHASHSEED` values), the Asia/Taipei day boundary, 宜 / 忌 rules, the blessing limit, streaks, per-server leaderboards and every achievement type. GitHub Actions runs them on Python 3.11–3.13.

## Project layout

```
bot.py              entry point, logging, command sync, error handling
config.py           reads .env
db.py               SQLite data layer
core/               pure logic (drawing, data loading, time helpers), no Discord dependency
cogs/               fortune / stats / blessing / achievements
data/               items, levels, achievements and rules
deploy/             systemd service and timer
scripts/backup_db.py
tests/
```

## License

[MIT](LICENSE)
