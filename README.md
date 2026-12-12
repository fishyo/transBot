# transBot

[English](README.md) | [简体中文](README_zh.md) | [Changelog](CHANGELOG.md)

Telegram bot for managing Transmission downloads via RPC. Supports magnet links, `.torrent` files, directory browsing, task management, disk space reporting, and completion alerts.

## Features

- Add tasks by sending magnet links, HTTP torrent URLs, or `.torrent` files.
- Browse target directories and create subdirectories from inline keyboards.
- Filter, pause, resume, rename, or remove torrents via `/manage`.
- Inspect transfer speeds, progress, peers, and free disk space via `/status`.
- Toggle Transmission alternative speed limits via `/turtle`.
- Send Telegram completion alerts, with optional SMTP email notifications.
- Restrict access by Telegram User ID whitelist (`ALLOWED_USER_IDS`).

## Commands

| Command | Description |
| :--- | :--- |
| `/status` | Show speeds, active tasks, and available disk space |
| `/manage` | Filter, pause, resume, rename, or delete torrents |
| `/dirs` | Show default path, recent paths, or browse directories |
| `/turtle` | Toggle alternative speed limits |
| `/help` | Show usage help |
| `/cancel` | Cancel the current prompt |

## Setup

1. Copy `.env.example` to `.env` and fill in `TELEGRAM_TOKEN`, `ALLOWED_USER_IDS`, and Transmission RPC credentials.
2. Run with Docker Compose:

```bash
docker compose up -d
```

Or run locally with Python 3.12+:

```bash
pip install -r requirements.txt
python main.py
```

## Development & Tests

```bash
pip install -r requirements-dev.txt
ruff check main.py bot tests
TELEGRAM_TOKEN="123456:dummy_token_for_testing" python -m pytest
```
