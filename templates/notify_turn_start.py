"""Cursor hook: fires on `beforeSubmitPrompt`. Records turn-start metadata
(timestamp + workspace + session id + the prompt itself), snapshots the
Cursor composer registry so the stop hook can identify the active chat by
diff, and cancels any pending idle-timer from the previous turn.

Fail-open: any error must NOT block the user's prompt.

Installed by the cursor-phone-notifications skill.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HOOK_DIR  = Path(__file__).resolve().parent
STATE_DIR = HOOK_DIR / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HOOK_DIR))

PROJECT_KEYS = ("workspace_root", "workspace_path", "project_root",
                "project_path", "cwd", "working_directory")
SESSION_KEYS = ("session_id", "sessionId", "agent_id", "agentId",
                "conversation_id", "conversationId")
PROMPT_KEYS  = ("prompt", "user_prompt", "message", "text", "input")


def _first(payload: dict, keys) -> str:
    for k in keys:
        v = payload.get(k)
        if v:
            return str(v)
    return ""


def _session_key(payload: dict) -> str:
    v = _first(payload, SESSION_KEYS)
    if v:
        return v.replace("/", "_").replace("\\", "_")[:64]
    return "default"


def _project_cwd(payload: dict) -> str:
    v = _first(payload, PROJECT_KEYS)
    if v:
        return v
    for env in ("CURSOR_WORKSPACE_PATH", "CURSOR_PROJECT_ROOT",
                "WORKSPACE_FOLDER", "VSCODE_CWD"):
        ev = os.environ.get(env)
        if ev:
            return ev
    return os.getcwd()


def _kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
            )
        else:
            os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def main() -> int:
    try:
        raw = sys.stdin.read() or "{}"
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    try:
        (STATE_DIR / "last_payload_beforeSubmitPrompt.json").write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8"
        )
    except Exception:
        pass

    key = _session_key(payload)

    idle_pid_path = STATE_DIR / f"idle_pid_{key}.txt"
    if idle_pid_path.exists():
        try:
            pid = int(idle_pid_path.read_text().strip() or "0")
            _kill_pid(pid)
        except Exception:
            pass
        try:
            idle_pid_path.unlink()
        except Exception:
            pass

    # Talking to a chat un-mutes it.
    mute_path = STATE_DIR / f"mute_{key}.txt"
    if mute_path.exists():
        try:
            mute_path.unlink()
        except Exception:
            pass

    try:
        prompt_text = _first(payload, PROMPT_KEYS)
        (STATE_DIR / f"turn_start_{key}.json").write_text(
            json.dumps({
                "start_ts":    time.time(),
                "session_id":  key,
                "project_cwd": _project_cwd(payload),
                "prompt":      prompt_text[:500],
            }, default=str),
            encoding="utf-8",
        )
    except Exception:
        pass

    # Snapshot composer headers so the stop/idle hook can diff and identify
    # which Cursor chat the user is in by name (e.g. "memory").
    try:
        from get_session_name import write_baseline as _wb
        _wb(STATE_DIR / f"composers_baseline_{key}.json")
    except Exception:
        pass

    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
