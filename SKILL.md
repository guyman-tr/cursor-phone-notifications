---
name: cursor-phone-notifications
description: Installs Cursor hooks that push notifications to the user's phone (ntfy.sh) and email (AgentMail) when an agent turn runs over 10 minutes OR when Cursor has been waiting on the user for 5+ minutes. Push subjects lead with the human chat name from Cursor's sidebar (e.g. "Done | memory | 12m") so the user can find the right chat fast. Idle pings carry tappable Snooze 10m / Mute / On my way buttons. Use when the user asks to set up phone notifications for Cursor, get pinged when long Cursor tasks finish, get alerts when Cursor is waiting for input, install the notification skill, or share the notification setup with colleagues.
---

# Cursor phone notifications

Installs a self-contained notification system into `~/.cursor/hooks/`. The user gets a push (ntfy + email) when:

1. **A turn ran longer than ~10 minutes** → `Done | <chat-name> | 12m` push when the agent finishes
2. **The agent has been waiting on the user for 5+ minutes** → `Waiting | <chat-name> | 5m+` push with `On my way` / `Snooze 10m` / `Mute chat` buttons

Quiet for normal short turns. No notification for every reply.

## Interview the user — what to ask, in this order

Use the AskQuestion tool when available; otherwise ask conversationally one at a time.

### 1. Which channels?

- **Push to phone (ntfy.sh)** — instant, free, just install the ntfy app on phone
- **Email (AgentMail)** — slower but searchable history
- **Both** (recommended)

### 2. ntfy setup (if ntfy selected)

Ask: "Do you already have an ntfy topic, or want me to generate a random one?"

- Existing topic: just collect the topic string
- New: generate a random topic name like `cursor-{user-firstname}-{8 random hex chars}`. Tell the user to:
  1. Install the **ntfy** app on iOS / Android (free, open source)
  2. In the app: **Add subscription** → paste the generated topic name → use server `https://ntfy.sh`
  3. Confirm they can see it

### 3. Email setup (if email selected)

Ask: "Do you already have an AgentMail API key, or do you need to sign up?"

- Existing: collect `AGENTMAIL_API_KEY` and `AGENTMAIL_INBOX_ID`
- New: walk them through:
  1. Go to **https://agentmail.to** → sign up (free tier supports ~100 emails/day)
  2. Create an inbox → copy the API key from settings
  3. Copy the inbox id (it's the address like `something@agentmail.to`)

Then ask for the recipient email address (where alerts should go — typically their work email).

### 4. Thresholds (offer defaults)

| Setting | Default | Meaning |
|---|---|---|
| Long-task threshold | 10 min | Minimum agent turn duration that triggers the "Done" push |
| Idle threshold | 5 min | How long the agent waits for the user before firing the first idle ping |
| Snooze duration | 10 min | Time between snoozed pings when user taps "Snooze 10m" |
| Max snoozes | 3 | After this many snoozes, idle pings give up for the session |

Most people accept defaults. Only re-prompt if the user wants to tune.

## Install workflow

After the interview, run the install script with the gathered config:

```bash
python scripts/install.py --config-json '<JSON CONFIG>'
```

Or build a config file and pass `--config-file path/to/cfg.json`.

The config JSON schema:

```json
{
  "channels": ["ntfy", "email"],
  "ntfy_topic": "cursor-jane-a3f29b1c",
  "ntfy_server": "https://ntfy.sh",
  "agentmail_api_key": "am_...",
  "agentmail_inbox_id": "alerts@agentmail.to",
  "notify_default_to": "jane@company.com",
  "long_turn_sec": 600,
  "idle_sec": 300,
  "snooze_sec": 600,
  "max_snoozes": 3,
  "ack_wait_sec": 300
}
```

Only include keys for channels they chose. The install script fills in defaults for anything omitted.

### What the installer does

1. Detects the user's Python interpreter (`sys.executable`)
2. Detects the right Cursor globalStorage path for the OS (Windows / macOS / Linux)
3. Creates `~/.cursor/hooks/` and copies the 5 hook scripts + `notify.py`
4. Writes `~/.cursor/notify-credentials.env` with the user's chosen channels' credentials
5. Writes `~/.cursor/hooks.json` registering the `beforeSubmitPrompt` and `stop` hooks
6. Backs up any existing `hooks.json` or `notify-credentials.env` to `*.bak.{timestamp}`
7. Prints the final layout

## Verify it works

After install, fire a test push:

```bash
python scripts/test_notification.py
```

This sends "Cursor notifications: hello!" on every enabled channel. The user should see it on their phone (ntfy) and in their inbox (email) within seconds.

## Tell the user

After install + verify:

1. **Restart Cursor once** so the new `hooks.json` is picked up.
2. After restart, every long agent turn (>10 min) fires a push to their phone, and every 5 min of idle time fires a "Waiting" push with action buttons.
3. To pause notifications: rename `~/.cursor/hooks.json` to `~/.cursor/hooks.json.disabled`.
4. To tune thresholds later: edit env vars in `~/.cursor/notify-credentials.env` (e.g. `CURSOR_NOTIFY_LONG_TURN_SEC=900` for a 15-min threshold) and restart Cursor.

## Uninstall

```bash
python scripts/uninstall.py
```

Removes the hook scripts and `hooks.json`. Leaves credentials in place (the user can keep ntfy/email for other purposes).

## Architecture (one paragraph for context)

The `beforeSubmitPrompt` hook records turn-start time + snapshots all of Cursor's composer (chat) headers from the global SQLite. The `stop` hook reads back, diffs the snapshot, and the composer whose `lastUpdatedAt` bumped most during the turn is identified as the user's current chat — that's where the human name like `memory` comes from. If the turn ran over the long-task threshold it fires the push immediately. Either way it spawns a detached idle-timer subprocess that sleeps the idle threshold, fires the idle push, and then polls ntfy for button-tap replies before optionally re-spawning a snoozed follow-up.

## Files

- `templates/notify.py` — channel-agnostic notification helper (ntfy + email + Teams)
- `templates/get_session_name.py` — resolves the active Cursor chat name from the global SQLite
- `templates/notify_turn_start.py` — `beforeSubmitPrompt` hook
- `templates/notify_turn_stop.py` — `stop` hook
- `templates/notify_idle.py` — detached idle-timer process (spawned by stop hook)
- `templates/HOOKS_README.md` — user-facing reference, installed alongside the scripts
- `scripts/install.py` — interview output → install
- `scripts/test_notification.py` — verify both channels live
- `scripts/uninstall.py` — undo
