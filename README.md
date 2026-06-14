# GitHub Workboard Bot

A Discord bot that publishes a compact GitHub issue workboard and keeps the same Discord message updated over time.

The bot is intentionally read-only for the first phase. GitHub issues and labels remain the source of truth.

## What It Shows

- Open issues across configured GitHub repositories
- Status groups from labels such as `status/doing`, `status/blocked`, and `status/triage`
- Priority from labels such as `priority/p0`, `priority/p1`, and `priority/p2`
- Per-repository open counts
- Relative update times using Discord timestamps

Pull requests are excluded by default because the GitHub Issues API returns pull requests as issue-like records.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Fill in `.env`:

```env
DISCORD_BOT_TOKEN=...
DISCORD_GUILD_ID=...
DISCORD_WORKBOARD_CHANNEL_ID=...

GITHUB_TOKEN=...
GITHUB_REPOS=owner/repo,owner/repo
```

For a quick prototype, `GITHUB_TOKEN` can be a fine-grained personal access token with read-only issue access to the selected repositories. For a long-lived production setup, use a GitHub App installation token path instead.

## Discord App

Create a Discord application and bot, then invite it with:

- `bot`
- `applications.commands`

The bot needs these channel permissions:

- View Channel
- Send Messages
- Embed Links
- Read Message History

Set `DISCORD_GUILD_ID` while testing so slash commands sync quickly to one server.

## Commands

- `/workboard publish` publishes or updates the dashboard in the current channel.
- `/workboard refresh` refreshes the saved dashboard message.
- `/workboard status` shows tracked repos and refresh settings.

The dashboard message also has a `Refresh` button. The bot refreshes the saved dashboard every `WORKBOARD_REFRESH_MINUTES`.

If `DISCORD_WORKBOARD_CHANNEL_ID` is set, `/workboard publish` always writes to that channel. If it is empty, the command writes to the channel where it was run.

## Labels

Recommended first-pass labels:

```text
status/triage
status/backlog
status/next
status/doing
status/blocked
status/waiting
status/review
priority/p0
priority/p1
priority/p2
priority/p3
```

Issues without a `status/*` label are treated as `triage`.

## Run

```bash
source .venv/bin/activate
python -m workboard_bot
```
