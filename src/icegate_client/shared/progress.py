"""Optional upload status on the DMS dot (`dms ipc call islandActivity`).

Status only. It never raises and never changes an upload, and it does nothing
where `dms` is missing. Pass counts and states, never file or client names.
"""

from __future__ import annotations

import json
import shutil
import subprocess

_STYLES = {
    "running": {"icon": "upload", "iconAnimation": "pulse", "persistent": True},
    "done": {"icon": "check_circle", "duration": 8000, "announce": True},
    # Stays until dismissed: these need the user to look before doing anything.
    "warning": {"icon": "warning", "severity": "warning", "persistent": True, "dismissible": True, "announce": True},
    "error": {"icon": "error", "severity": "error", "persistent": True, "dismissible": True, "announce": True},
}


def show(activity: str, title: str, subtitle: str = "", *, state: str = "running") -> None:
    try:
        dms = shutil.which("dms")
        if not dms:
            return
        payload = {"title": title, "subtitle": subtitle, **_STYLES[state]}
        subprocess.run(
            [dms, "ipc", "call", "islandActivity", "publish", "icegate", activity, json.dumps(payload)],
            capture_output=True,
            timeout=2,
            check=False,
        )
    except Exception:  # noqa: BLE001 - a status display must not break a filing
        pass
