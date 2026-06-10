"""Cursor hook: fires on `stop` (agent finished a turn). Two jobs:

1. If the turn ran >= LONG_TURN_THRESHOLD_SEC (default 600 = 10 min),
   push a notification on every channel in CURSOR_NOTIFY_CHANNELS. Subject
   leads with the chat name (e.g. "memory") so the user can switch back
   to the right sidebar chat in one tap. Includes a "Got it" ntfy button.

2. Spawn a detached idle-timer subprocess that fires "awaiting your
   input" IDLE_THRESHOLD_SEC (default 300 = 5 min) from now, unless
   the next turn-start hook kills it first.

Fail-open: never blocks the agent.

Installed by the cursor-phone-notifications skill.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOOK_DIR   = Path(__file__).resolve().parent
STATE_DIR  = HOOK_DIR / "state"
CRED_FILE_ = Path.home() / ".cursor" / "notify-credentials.env"
if CRED_FILE_.exists():
    for _line in CRED_FILE_.read_text(encoding="utf-8-sig").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip().strip('"'))

LONG_TURN_THRESHOLD_SEC = int(os.environ.get("CURSOR_NOTIFY_LONG_TURN_SEC", "600"))
IDLE_THRESHOLD_SEC      = int(os.environ.get("CURSOR_NOTIFY_IDLE_SEC", "300"))
NOTIFY_CHANNELS         = os.environ.get("CURSOR_NOTIFY_CHANNELS", "ntfy,email")
STATE_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HOOK_DIR))

NOTIFY_PY  = HOOK_DIR / "notify.py"
PYTHON_EXE = sys.executable or "python"
CRED_FILE  = CRED_FILE_

SESSION_KEYS = ("session_id", "sessionId", "agent_id", "agentId",
                "conversation_id", "conversationId")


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


def _fmt_duration(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 60:
        return f"{sec}s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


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


def _build_done_actions(chat_id: str, chat_name: str) -> str:
    topic, server = _ntfy_topic_and_server()
    if not topic:
        return ""
    url = f"{server}/{urllib.request.quote(topic, safe='')}"
    cid = (chat_id or "default")[:12]
    label = (chat_name or "chat")[:30]
    return (f"http, Got it, {url}, method=POST, "
            f"body=cursor-ack:got-it:{cid}:{label}, clear=true, headers.Priority=1")


def _fire_notify(subject: str, body: str, status: str,
                 ntfy_actions: str | None = None) -> None:
    if not NOTIFY_PY.exists():
        return
    cmd = [PYTHON_EXE, str(NOTIFY_PY),
           "--subject", subject,
           "--body", body,
           "--status", status,
           "--channel", NOTIFY_CHANNELS,
           "--no-context"]
    if ntfy_actions:
        cmd += ["--ntfy-actions", ntfy_actions]
    try:
        subprocess.run(cmd, timeout=25,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _spawn_idle_timer(key: str, project_cwd: str, prompt: str,
                      chat_name: str, chat_id: str) -> int:
    idle_script = HOOK_DIR / "notify_idle.py"
    if not idle_script.exists():
        return 0
    try:
        args = [PYTHON_EXE, str(idle_script), key, project_cwd, prompt[:200],
                "0", chat_name or "", chat_id or ""]
        if os.name == "nt":
            DETACHED_PROCESS = 0x00000008
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            CREATE_NO_WINDOW = 0x08000000
            flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            proc = subprocess.Popen(
                args, creationflags=flags,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                close_fds=True,
            )
        else:
            proc = subprocess.Popen(
                args, start_new_session=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                close_fds=True,
            )
        return int(proc.pid)
    except Exception:
        return 0


def _resolve_chat_name(key: str) -> tuple[str, str]:
    try:
        from get_session_name import resolve  # type: ignore
        c = resolve(STATE_DIR / f"composers_baseline_{key}.json")
        if c:
            return c.get("name", "") or "", c.get("composerId", "") or ""
    except Exception:
        pass
    return "", ""


def main() -> int:
    try:
        raw = sys.stdin.read() or "{}"
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    try:
        (STATE_DIR / "last_payload_stop.json").write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8"
        )
    except Exception:
        pass

    key = _session_key(payload)
    start_path = STATE_DIR / f"turn_start_{key}.json"

    elapsed_sec = -1.0
    project_cwd = os.getcwd()
    prompt_text = ""
    if start_path.exists():
        try:
            st = json.loads(start_path.read_text(encoding="utf-8-sig"))
            start_ts = float(st.get("start_ts", 0))
            elapsed_sec = max(0.0, time.time() - start_ts)
            project_cwd = st.get("project_cwd") or st.get("cwd") or project_cwd
            prompt_text = st.get("prompt") or ""
        except Exception:
            pass

    chat_name, chat_id = _resolve_chat_name(key)

    if elapsed_sec >= LONG_TURN_THRESHOLD_SEC:
        dur = _fmt_duration(elapsed_sec)
        prompt_excerpt = prompt_text.strip().replace("\r", " ").replace("\n", " ")
        if len(prompt_excerpt) > 140:
            prompt_excerpt = prompt_excerpt[:137] + "..."

        title_chat = chat_name or "(unnamed)"
        subject = f"Done | {title_chat} | {dur}"
        body_lines = [
            f"Ran {dur}.",
            "",
            f"Chat:    {title_chat}",
        ]
        if project_cwd and "AppData\\Local\\Programs\\cursor" not in project_cwd \
                       and "/cursor.app/Contents/" not in project_cwd:
            body_lines.append(f"Project: {project_cwd}")
        if chat_id:
            body_lines.append(f"ChatId:  {chat_id}")
        if prompt_excerpt:
            body_lines += ["", f'Prompt: "{prompt_excerpt}"']
        _fire_notify(subject, "\n".join(body_lines), status="ok",
                     ntfy_actions=_build_done_actions(chat_id, chat_name))

    idle_pid = _spawn_idle_timer(key, project_cwd, prompt_text, chat_name, chat_id)
    if idle_pid:
        try:
            (STATE_DIR / f"idle_pid_{key}.txt").write_text(str(idle_pid), encoding="utf-8")
        except Exception:
            pass

    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
