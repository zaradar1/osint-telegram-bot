# OSINT Telegram Bot

A standalone Telegram Bot for querying OSINT information and managing broadcasts. Optimized for 24/7 hosting on Render or PythonAnywhere.

## Features

- **Standalone Single-File Engine**: Consolidated core OSINT engine and Telegram bot logic in `tg_osint_bot.py`.
- **Admin Authentication**: Permissions-enforced commands (`/users`, `/broadcasts`, `/broadcast`) mapped to DB roles and environment lists.
- **Group Support**: Handles mentions (`@bot_username`), replies to bot messages, and ignores random group spam.
- **Report Exports**: Generates formatted `.txt` report files with custom channel links.
- **Resilient Polling**: Auto-restarts on network exceptions or polling timeouts.
- **Render Health Server**: Built-in background HTTP health checks on `$PORT` to support Render Free Web Service hosting.
- **PythonAnywhere Keep-Alive**: Included daemon checking script to run bot 24/7 on PythonAnywhere tasks.

## Setup & Running

### Dependencies

Install packages:
```bash
pip install -r requirements.txt
```

### Environment Config (.env)

Create a `.env` file in the root folder:
```env
TG_BOT_TOKEN=your_bot_token
TG_ADMIN_IDS=admin_telegram_user_id
TG_ADMIN_USERNAMES=admin_telegram_usernames
```

### Run Locally

```bash
python tg_osint_bot.py
```

## Hosting Deployments

### Render
Deploy as a **Web Service** connecting your repository. Our HTTP health checker binds to Render's `$PORT` automatically.
- Build Command: `pip install -r requirements.txt`
- Start Command: `python tg_osint_bot.py`

### PythonAnywhere
Create a Scheduled Task running every hour:
- Command: `python /home/your_username/path_to_repo/keep_alive.py`
