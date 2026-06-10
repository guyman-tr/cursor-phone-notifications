"""Detached idle-timer process spawned by notify_turn_stop.py.

Flow:
  1. Sleep IDLE_THRESHOLD_SEC (default 300).
  2. If the parent stop hook re-fired since (next turn started), exit silently.
  3. If chat is muted, exit silently.
  4. Otherwise fire "Waiting | <chat> | Nm+" push with action buttons:
     - On my way    (acknowledge, kill all snoozes)
     - Snooze 10m   (re-spawn this script with snooze_count+1)
     - Mute chat    (write a mute flag so future idle pings for this chat skip)
  5. Poll ntfy for taps for ACK_WAIT_SEC; react accordingly.

Installed by the cursor-phone-notifications skill.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOOK_DIR  = Path(__file__).resolve().parent
STATE_DIR = HOOK_DIR / "state"
CRED_FILE = Path.home() / ".cursor" / "notify-credentials.env"
if CRED_FILE.exists():
    for _line in CRED_FILE.read_text(encoding="utf-8-sig").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip().strip('"'))

IDLE_THRESHOLD_SEC = int(os.environ.get("CURSOR_NOTIFY_IDLE_SEC", "300"))
SNOOZE_SEC         = int(os.environ.get("CURSOR_NOTIFY_SNOOZE_SEC", "600"))
MAX_SNOOZES        = int(os.environ.get("CURSOR_NOTIFY_MAX_SNOOZES", "3"))
ACK_WAIT_SEC       = int(os.environ.get("CURSOR_NOTIFY_ACK_WAIT_SEC", "300"))
NOTIFY_CHANNELS    = os.environ.get("CURSOR_NOTIFY_CHANNELS", "ntfy,email")

STATE_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HOOK_DIR))

NOTIFY_PY  = HOOK_DIR / "notify.py"
PYTHON_EXE = sys.executable or "python"


def _ntfy_topic_and_server() -> tuple[str, str]:
    topic, server = "", "https://ntfy.sh"
    if CRED_FILE.exists():
        for line in CRED_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("NTFY_TOPIC="):
                topic = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("NTFY_SERVER="):
                server = line.split("=", 1)[1].strip().strip('"').rstrip("/")
    topic = topic or os.environ.get("NTFY_TOPIC", "").strip()
    return topic, server


def _build_actions(ack_key: str, chat_name: str) -> str:
    topic, server = _ntfy_topic_and_server()
    if not topic:
        return ""
    url = f"{server}/{urllib.parse.quote(topic, safe='')}"
    label = (chat_name or "chat")[:30]
    return ", ".join([
        f"http, On my way, {url}, method=POST, body=cursor-ack:on-my-way:{ack_key}:{label}, clear=true, headers.Priority=1",
        f"http, Snooze 10m, {url}, method=POST, body=cursor-ack:snooze:{ack_key}:{label}, clear=true, headers.Priority=1",
        f"http, Mute chat, {url}, method=POST, body=cursor-ack:mute:{ack_key}:{label}, clear=true, headers.Priority=1",
    ])


def _fire_push(subject: str, body: str, ntfy_actions: str | None) -> None:
    if not NOTIFY_PY.exists():
        return
    cmd = [PYTHON_EXE, str(NOTIFY_PY),
           "--subject", subject,
           "--body", body,
           "--status", "idle",
           "--channel", NOTIFY_CHANNELS,
           "--no-context"]
    if ntfy_actions:
        cmd += ["--ntfy-actions", ntfy_actions]
    try:
        subprocess.run(cmd, timeout=25,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _poll_taps(ack_key: str, since: float, wait_sec: int) -> str | None:
    """Poll ntfy's JSON stream for a button tap whose body matches ack_key.
    Returns the action verb (on-my-way / snooze / mute) or None on timeout.
    """
    topic, server = _ntfy_topic_and_server()
    if not topic:
        return None
    since_int = int(since)
    poll_url = f"{server}/{urllib.parse.quote(topic, safe='')}/json?poll=1&since={since_int}"
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        try:
            req = urllib.request.Request(poll_url, headers={"Accept": "application/x-ndjson"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                for line in resp:
                    try:
                        msg = json.loads(line.decode("utf-8", errors="ignore"))
                    except Exception:
                        continue
                    body = (msg.get("message") or "").strip()
                    if body.startswith("cursor-ack:") and ack_key in body:
                        parts = body.split(":")
                        if len(parts) >= 3:
                            return parts[1]
        except Exception:
            pass
        time.sleep(3)
    return None


def _re_spawn(session_key: str, project_cwd: str, prompt: str,
              snooze_count: int, chat_name: str, chat_id: str,
              delay_sec: int) -> None:
    """Re-spawn ourselves after delay_sec for a snoozed follow-up."""
    try:
        args = [PYTHON_EXE, str(Path(__file__).resolve()),
                session_key, project_cwd, prompt,
                str(snooze_count), chat_name or "", chat_id or "",
                str(delay_sec)]
        if os.name == "nt":
            DETACHED_PROCESS = 0x00000008
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            CREATE_NO_WINDOW = 0x08000000
            flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            subprocess.Popen(args, creationflags=flags,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, close_fds=True)
        else:
            subprocess.Popen(args, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, close_fds=True)
    except Exception:
        pass


def main() -> int:
    session_key  = sys.argv[1] if len(sys.argv) > 1 else "default"
    project_cwd  = sys.argv[2] if len(sys.argv) > 2 else os.getcwd()
    prompt       = sys.argv[3] if len(sys.argv) > 3 else ""
    snooze_count = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    chat_name    = sys.argv[5] if len(sys.argv) > 5 else ""
    chat_id      = sys.argv[6] if len(sys.argv) > 6 else ""
    sleep_sec    = int(sys.argv[7]) if len(sys.argv) > 7 else IDLE_THRESHOLD_SEC

    # If no fresh chat name was passed, try to resolve via baseline diff
    # (also gives us chat_id for the ack_key).
    if not chat_name:
        try:
            from get_session_name import resolve as _resolve  # type: ignore
            c = _resolve(STATE_DIR / f"composers_baseline_{session_key}.json")
            if c:
                chat_name = c.get("name", "") or chat_name
                chat_id   = c.get("composerId", "") or chat_id
        except Exception:
            pass

    pid_path  = STATE_DIR / f"idle_pid_{session_key}.txt"
    mute_path = STATE_DIR / f"mute_{session_key}.txt"

    try:
        pid_path.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass

    time.sleep(max(1, sleep_sec))

    # If we were superseded (next turn started, killing us and writing new pid), exit.
    try:
        live_pid = int((pid_path.read_text(encoding="utf-8").strip() or "0"))
        if live_pid and live_pid != os.getpid():
            return 0
    except Exception:
        return 0

    if mute_path.exists():
        return 0

    mins = sleep_sec // 60 + (1 if sleep_sec % 60 else 0)
    title_chat = chat_name or "(unnamed)"
    subj_prefix = "Waiting" if snooze_count == 0 else f"Still waiting (snooze {snooze_count}/{MAX_SNOOZES})"
    subject = f"{subj_prefix} | {title_chat} | {mins}m+"

    body_lines = [
        f"Cursor has been waiting for {mins}m+.",
        "",
        f"Chat:    {title_chat}",
    ]
    if project_cwd and "AppData\\Local\\Programs\\cursor" not in project_cwd \
                   and "/cursor.app/Contents/" not in project_cwd:
        body_lines.append(f"Project: {project_cwd}")
    if chat_id:
        body_lines.append(f"ChatId:  {chat_id}")
    if prompt:
        excerpt = prompt.strip().replace("\r", " ").replace("\n", " ")
        if len(excerpt) > 140:
            excerpt = excerpt[:137] + "..."
        body_lines += ["", f'Last prompt: "{excerpt}"']

    ack_key = (chat_id or session_key)[:12]
    actions = _build_actions(ack_key, chat_name or "")
    _fire_push(subject, "\n".join(body_lines), actions)

    # Poll for the user's tap.
    sent_at = time.time()
    verb = _poll_taps(ack_key, sent_at - 5, ACK_WAIT_SEC)

    if verb == "on-my-way":
        return 0
    if verb == "mute":
        try:
            mute_path.write_text(str(time.time()), encoding="utf-8")
        except Exception:
            pass
        return 0
    if verb == "snooze" and snooze_count + 1 <= MAX_SNOOZES:
        _re_spawn(session_key, project_cwd, prompt,
                  snooze_count + 1, chat_name, chat_id, SNOOZE_SEC)
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
