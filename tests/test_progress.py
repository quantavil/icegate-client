from __future__ import annotations

import json
import subprocess

from icegate_client.shared import progress

# Bound at import, before the autouse fixture replaces the module attribute.
show = progress.show


def test_publishes_a_payload(monkeypatch):
    sent = []
    monkeypatch.setattr(progress.shutil, "which", lambda name: "/usr/bin/dms")
    monkeypatch.setattr(progress.subprocess, "run", lambda args, **kw: sent.append(args))
    show("filing", "ICEGATE filing", "Uploading 1 of 2")
    assert sent[0][1:6] == ["ipc", "call", "islandActivity", "publish", "icegate"]
    assert json.loads(sent[0][-1])["subtitle"] == "Uploading 1 of 2"


def test_silent_without_dms(monkeypatch):
    monkeypatch.setattr(progress.shutil, "which", lambda name: None)
    monkeypatch.setattr(progress.subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(AssertionError))
    show("filing", "ICEGATE filing")


def test_failure_never_raises(monkeypatch):
    def boom(*args, **kw):
        raise subprocess.TimeoutExpired("dms", 2)

    monkeypatch.setattr(progress.shutil, "which", lambda name: "/usr/bin/dms")
    monkeypatch.setattr(progress.subprocess, "run", boom)
    show("filing", "ICEGATE filing", state="done")
