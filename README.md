# cursor-phone-notifications

A Cursor skill that pings your phone (and/or email) when:

- **A Cursor agent turn runs longer than ~10 minutes** → `Done | <chat-name> | 12m` push, so you know to come back.
- **Cursor has been waiting on you for 5+ minutes** → `Waiting | <chat-name> | 5m+` push with tappable **On my way / Snooze 10m / Mute chat** buttons.

Subject lines lead with the **human chat name from Cursor's sidebar** (`memory`, `lakebridge-migration`, …), not a UUID — so when 4 chats are running in parallel you immediately know which one to open.

Quiet for normal short turns. Free for personal use.

## Two ways to use it

### As a Cursor skill (recommended — agent walks you through setup)

1. Clone the repo to where Cursor looks for skills:

   ```bash
   # User scope — works across all your Cursor projects (recommended):
   git clone https://github.com/guyman-tr/cursor-phone-notifications.git \
     ~/.cursor/skills/cursor-phone-notifications

   # Or workspace scope — only inside one project:
   git clone https://github.com/guyman-tr/cursor-phone-notifications.git \
     <your-project>/.cursor/skills/cursor-phone-notifications
   ```

   On Windows PowerShell, `~/.cursor/skills/` is `$HOME\.cursor\skills\`.

2. In any Cursor chat, just ask:

   > install cursor phone notifications

   The agent picks up the skill, interviews you (channels, ntfy topic, email creds, thresholds), and runs the installer.
3. Restart Cursor once. Done.

### Manual (no agent — for the curious)

```bash
# 1. Interview yourself on stdin:
python scripts/install.py --interactive

# 2. Or hand it a JSON config:
python scripts/install.py --config-json '{
  "channels": ["ntfy", "email"],
  "ntfy_topic": "cursor-jane-a3f29b1c",
  "agentmail_api_key": "am_...",
  "agentmail_inbox_id": "alerts@agentmail.to",
  "notify_default_to": "jane@company.com"
}'

# 3. Verify:
python scripts/test_notification.py

# 4. Restart Cursor once.
```

## What gets installed

```
~/.cursor/
├── hooks/
│   ├── notify.py                  # channel-agnostic helper
│   ├── get_session_name.py        # chat-name resolver (Cursor SQLite reader)
│   ├── notify_turn_start.py       # beforeSubmitPrompt hook
│   ├── notify_turn_stop.py        # stop hook (fires "Done" + spawns idle timer)
│   ├── notify_idle.py             # detached idle timer (fires "Waiting")
│   ├── HOOKS_README.md
│   └── state/                     # per-session scratch
├── hooks.json                     # registers the two hooks above
└── notify-credentials.env         # your ntfy topic + AgentMail key + thresholds
```

`~/.cursor/notify-credentials.env` is chmod 600 (POSIX) and contains your credentials — treat it like an SSH key.

## What you need to sign up for

| Service | What for | Cost | Sign-up |
|---|---|---|---|
| [ntfy.sh](https://ntfy.sh) | Push notifications to your phone | Free | Install the iOS/Android app, subscribe to any unique topic name |
| [AgentMail](https://agentmail.to) | Sending email alerts via API | Free tier ~100/day | Sign up → create inbox → copy API key |

You don't need both. Either one works on its own. ntfy alone is the lightest setup.

## Tuning later

Edit `~/.cursor/notify-credentials.env`, change any of:

```
CURSOR_NOTIFY_LONG_TURN_SEC=900     # 15 min instead of 10
CURSOR_NOTIFY_IDLE_SEC=180          # 3 min idle threshold
CURSOR_NOTIFY_CHANNELS=ntfy         # disable email
```

Restart Cursor to apply.

## Pause / uninstall

- **Pause**: rename `~/.cursor/hooks.json` → `~/.cursor/hooks.json.disabled`, restart Cursor.
- **Uninstall hooks only**: `python scripts/uninstall.py`
- **Nuke everything including credentials**: `python scripts/uninstall.py --purge`

## How it works (the cool part)

Cursor doesn't tell hook scripts which sidebar chat is active. So:

1. On every prompt-submit, the `beforeSubmitPrompt` hook snapshots `lastUpdatedAt` for every chat in Cursor's global SQLite (`state.vscdb`).
2. On `stop`, the script snapshots again and diffs — whichever chat's timestamp bumped the most during the turn is the active one.
3. That chat's human name (the sidebar label like `memory`) goes into the push subject.

Cross-platform-aware: knows where Cursor stores its SQLite on Windows / macOS / Linux.

## Cross-platform support

| OS | Status |
|---|---|
| Windows 10/11 | Tested daily by the author |
| macOS | Should work — uses `~/Library/Application Support/Cursor/User/globalStorage/state.vscdb` |
| Linux | Should work — uses `$XDG_CONFIG_HOME/Cursor/User/globalStorage/state.vscdb` |

If you hit a platform bug, the relevant lookups live in `templates/get_session_name.py::_db_path`.

## Privacy

- Nothing leaves your machine except what you'd expect: a ntfy POST to your topic and an AgentMail POST to your inbox.
- Push bodies include the chat name, the workspace path (only if it's not Cursor's install dir), the chat id, and the first 140 chars of your last prompt. If you don't want prompt excerpts in pushes, comment out the `Last prompt:` line in `templates/notify_idle.py` and re-run install.
