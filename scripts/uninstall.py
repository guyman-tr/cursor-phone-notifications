"""Uninstall the cursor-phone-notifications hooks.

Removes:
  - The 5 hook scripts + notify.py + HOOKS_README.md from ~/.cursor/hooks/
  - The two specific entries from ~/.cursor/hooks.json (preserves other hooks)

Keeps (in case you want them for other tools):
  - ~/.cursor/notify-credentials.env
  - ~/.cursor/hooks/state/  (per-session scratch, can be deleted manually)

Usage:
  python uninstall.py
  python uninstall.py --purge      # also delete credentials + state
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

HOME       = Path.home()
CURSOR_DIR = HOME / ".cursor"
HOOKS_DIR  = CURSOR_DIR / "hooks"
HOOKS_JSON = CURSOR_DIR / "hooks.json"
CRED_FILE  = CURSOR_DIR / "notify-credentials.env"

HOOK_FILES = [
    "notify.py",
    "get_session_name.py",
    "notify_turn_start.py",
    "notify_turn_stop.py",
    "notify_idle.py",
    "HOOKS_README.md",
]


def _ts() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--purge", action="store_true",
                   help="Also delete notify-credentials.env and the state dir.")
    args = p.parse_args()

    removed = []

    # 1. Hook scripts
    for n in HOOK_FILES:
        f = HOOKS_DIR / n
        if f.exists():
            f.unlink()
            removed.append(str(f))

    # 2. hooks.json — surgically remove our specific commands
    if HOOKS_JSON.exists():
        try:
            obj = json.loads(HOOKS_JSON.read_text(encoding="utf-8-sig"))
        except Exception:
            obj = {}
        hooks = obj.get("hooks") or {}
        for event, marker in [("beforeSubmitPrompt", "notify_turn_start.py"),
                              ("stop",               "notify_turn_stop.py")]:
            lst = hooks.get(event) or []
            new_lst = [h for h in lst if marker not in (h.get("command") or "")]
            if new_lst:
                hooks[event] = new_lst
            else:
                hooks.pop(event, None)
        if hooks:
            obj["hooks"] = hooks
            shutil.copy2(HOOKS_JSON, HOOKS_JSON.with_suffix(f".bak.{_ts()}"))
            HOOKS_JSON.write_text(json.dumps(obj, indent=2), encoding="utf-8")
            removed.append(f"{HOOKS_JSON} (entries pruned)")
        else:
            HOOKS_JSON.unlink()
            removed.append(f"{HOOKS_JSON} (deleted, was empty)")

    # 3. Purge credentials + state on demand
    if args.purge:
        if CRED_FILE.exists():
            CRED_FILE.unlink()
            removed.append(str(CRED_FILE))
        state_dir = HOOKS_DIR / "state"
        if state_dir.exists():
            shutil.rmtree(state_dir, ignore_errors=True)
            removed.append(str(state_dir))

    if not removed:
        print("Nothing to uninstall.")
        return 0

    print("Removed:")
    for r in removed:
        print(f"  - {r}")
    print("\nRestart Cursor so hooks.json changes take effect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
