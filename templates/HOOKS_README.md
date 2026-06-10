# Cursor phone-notification hooks

Installed by the **cursor-phone-notifications** skill.

## What's here

| File | Role |
|---|---|
| `notify.py` | Channel-agnostic notification helper (ntfy + email + Teams). Reads credentials from `~/.cursor/notify-credentials.env`. |
| `get_session_name.py` | Resolves the active Cursor chat's human name from Cursor's global SQLite, using a snapshot+diff strategy. |
| `notify_turn_start.py` | Hook (`beforeSubmitPrompt`) — records turn-start metadata + snapshots composer headers. |
| `notify_turn_stop.py` | Hook (`stop`) — fires "Done" push if turn ran ≥ long-task threshold; spawns idle timer. |
| `notify_idle.py` | Detached process — sleeps idle threshold, fires "Waiting" push with Snooze/Mute/On-my-way buttons. |
| `state/` | Per-session scratch (turn-start timestamps, composer baselines, idle pids, mute flags). Safe to delete. |

## Tuning

All thresholds are env vars. Edit `~/.cursor/notify-credentials.env` and restart Cursor:

| Variable | Default | Meaning |
|---|---|---|
| `CURSOR_NOTIFY_LONG_TURN_SEC` | `600` | Min turn duration (sec) that triggers the "Done" push |
| `CURSOR_NOTIFY_IDLE_SEC` | `300` | Idle delay before the first "Waiting" push |
| `CURSOR_NOTIFY_SNOOZE_SEC` | `600` | Time added per "Snooze 10m" tap |
| `CURSOR_NOTIFY_MAX_SNOOZES` | `3` | Give up after this many snoozes |
| `CURSOR_NOTIFY_ACK_WAIT_SEC` | `300` | How long to poll ntfy for a button tap |
| `CURSOR_NOTIFY_CHANNELS` | `ntfy,email` | Comma-separated. Set to just `ntfy` or just `email` to disable the other. |

## Pause / resume

- **Pause everything**: rename `~/.cursor/hooks.json` → `~/.cursor/hooks.json.disabled`, restart Cursor.
- **Mute one chat**: tap the `Mute chat` button on its next idle ping. The mute is cleared automatically when you send your next prompt in that chat.
- **Just want the long-task push, no idle**: set `CURSOR_NOTIFY_IDLE_SEC=999999`.

## Debugging

If pushes aren't arriving:

1. Run the test: `python ~/.cursor/skills/cursor-phone-notifications/scripts/test_notification.py`
2. Check the most recent hook payloads: `~/.cursor/hooks/state/last_payload_*.json`
3. Check the agent-mail / ntfy logs in your accounts
4. Verify hook registration: `cat ~/.cursor/hooks.json`
5. Confirm Cursor reloaded hooks: a Cursor restart is required after editing `hooks.json`

## Uninstall

```bash
python ~/.cursor/skills/cursor-phone-notifications/scripts/uninstall.py
```
