"""Resolve the current Cursor chat session's human-readable name.

Reads Cursor's global state.vscdb (the SQLite at
%APPDATA%\\Cursor\\User\\globalStorage\\state.vscdb) and inspects
`composer.composerHeaders.allComposers[].lastUpdatedAt` to identify which
chat the user just interacted with.

The reliable identification pattern is "snapshot + diff":
    - In `beforeSubmitPrompt` (turn start): snapshot all composer timestamps
      to a baseline JSON file.
    - In `stop` / idle ping: snapshot again, find the composer whose
      lastUpdatedAt INCREASED the most since the baseline. That's the chat
      that received new messages during the turn -- i.e. ours.
    - If diff is ambiguous (e.g. no baseline yet): fall back to "most
      recently updated overall", which is correct when only one chat is
      active across all Cursor windows.

Library usage (imported by the notification hook scripts):
    from get_session_name import snapshot, write_baseline, resolve

CLI usage (also useful for ad-hoc inspection):
    python get_session_name.py --write-baseline path/to/baseline.json
    python get_session_name.py --baseline path/to/baseline.json --format name
    python get_session_name.py --top 5
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path


def _db_path() -> Path:
    """Locate Cursor's globalStorage state.vscdb across Windows/macOS/Linux."""
    home = Path.home()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Cursor"
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Cursor"
    else:
        # Linux / *nix: respect XDG_CONFIG_HOME if set, else ~/.config
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Cursor"
    return base / "User" / "globalStorage" / "state.vscdb"


def snapshot() -> dict[str, dict]:
    """Return {composerId: header_dict} with current lastUpdatedAt for all chats.
    Empty dict if the DB can't be read."""
    db = _db_path()
    if not db.exists():
        return {}
    # mode=ro (NOT immutable) so each call sees the latest writes.
    uri = f"file:{db.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2)
    except sqlite3.OperationalError:
        return {}
    try:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT value FROM ItemTable WHERE key='composer.composerHeaders'"
        ).fetchone()
        if not row:
            return {}
        raw = row[0]
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        d = json.loads(raw)
    except Exception:
        return {}
    finally:
        conn.close()

    arr = d.get("allComposers") if isinstance(d, dict) else None
    if not isinstance(arr, list):
        return {}
    out: dict[str, dict] = {}
    for c in arr:
        cid = c.get("composerId")
        if not cid:
            continue
        out[cid] = {
            "composerId":    cid,
            "name":          c.get("name") or "",
            "lastUpdatedAt": c.get("lastUpdatedAt") or c.get("createdAt") or 0,
            "subtitle":      c.get("subtitle") or "",
            "mode":          c.get("unifiedMode") or c.get("forceMode") or "",
        }
    return out


def write_baseline(path: Path | str) -> bool:
    """Persist current snapshot to `path`. Returns True on success."""
    snap = snapshot()
    if not snap:
        return False
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(snap), encoding="utf-8")
        return True
    except Exception:
        return False


def _load_baseline(path: Path | str) -> dict[str, dict]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def resolve(baseline_path: Path | str | None = None) -> dict | None:
    """Identify the current chat. With a baseline path, diffs against it;
    without, falls back to most-recent overall."""
    current = snapshot()
    if not current:
        return None

    if baseline_path:
        baseline = _load_baseline(baseline_path)
        if baseline:
            best = None
            best_delta = 0
            for cid, ah in current.items():
                bh = baseline.get(cid)
                if bh is None:
                    # New chat appeared since baseline → that's almost certainly us.
                    return ah
                delta = ah["lastUpdatedAt"] - bh.get("lastUpdatedAt", 0)
                if delta > best_delta:
                    best_delta = delta
                    best = ah
            if best is not None and best_delta > 0:
                return best
            # Nothing bumped — fall through to "most recent" fallback.

    # Fallback: most recently updated globally.
    return max(current.values(), key=lambda c: c["lastUpdatedAt"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--baseline", help="Path to baseline JSON for diff resolution")
    ap.add_argument("--write-baseline", help="Write current snapshot to this path and exit")
    ap.add_argument("--top", type=int, default=1, help="(no baseline) how many to list")
    ap.add_argument("--format", choices=["json", "name"], default="json")
    args = ap.parse_args()

    if args.write_baseline:
        ok = write_baseline(args.write_baseline)
        print(json.dumps({"ok": ok, "path": args.write_baseline}))
        return 0 if ok else 1

    if args.baseline or args.top == 1:
        c = resolve(args.baseline)
        results = [c] if c else []
    else:
        snap = snapshot()
        results = sorted(snap.values(),
                         key=lambda c: c["lastUpdatedAt"], reverse=True)[:args.top]

    if args.format == "name":
        print(results[0]["name"] if results else "")
    else:
        print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
