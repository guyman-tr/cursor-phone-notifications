"""Send a test notification on every enabled channel.

Usage:
  python test_notification.py
  python test_notification.py --subject "custom subject" --body "custom body"

Reads ~/.cursor/notify-credentials.env and shells out to ~/.cursor/hooks/notify.py.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HOME       = Path.home()
HOOKS_DIR  = HOME / ".cursor" / "hooks"
NOTIFY_PY  = HOOKS_DIR / "notify.py"
CRED_FILE  = HOME / ".cursor" / "notify-credentials.env"


def _channels_from_creds() -> str:
    if CRED_FILE.exists():
        for line in CRED_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("CURSOR_NOTIFY_CHANNELS="):
                return line.split("=", 1)[1].strip().strip('"')
    return "ntfy,email"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--subject", default="Cursor notifications: hello!")
    p.add_argument("--body",    default="Test push from the cursor-phone-notifications skill.\n"
                                        "If you can read this on your phone (and/or in your inbox), "
                                        "setup is complete.")
    p.add_argument("--channels", default=_channels_from_creds())
    p.add_argument("--status",   default="ok", choices=["ok", "info", "warn", "fail"])
    args = p.parse_args()

    if not NOTIFY_PY.exists():
        print(f"ERROR: {NOTIFY_PY} not found. Run install.py first.", file=sys.stderr)
        return 1
    if not CRED_FILE.exists():
        print(f"ERROR: {CRED_FILE} not found. Run install.py first.", file=sys.stderr)
        return 1

    print(f"Sending test push on channels: {args.channels}")
    print(f"  via {NOTIFY_PY}")
    cmd = [
        sys.executable, str(NOTIFY_PY),
        "--subject", args.subject,
        "--body", args.body,
        "--channel", args.channels,
        "--status", args.status,
        "--no-context",
    ]
    rc = subprocess.run(cmd).returncode
    if rc == 0:
        print("\nOK — check your phone and/or inbox.")
    else:
        print(f"\nFAIL — notify.py exited {rc}. "
              f"Inspect credentials in {CRED_FILE}.", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
