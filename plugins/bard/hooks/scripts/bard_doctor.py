#!/usr/bin/env python3
"""Diagnose the bard plugin install when a session starts.

Resolves the plugin root through the same env-var chain the hooks use
(`BARD_PLUGIN_ROOT`, `$OPENHANDS_PROJECT_DIR/plugins/bard`,
`~/.agents/plugins/bard`, `~/.openhands/plugins/installed/bard`,
`~/plugins/installed/bard`, `$OH_PERSISTENCE_DIR/plugins/installed/bard`), probes for
`docker` and release verification prerequisites on `PATH`, and checks the plugin
layout (`.plugin/plugin.json`, `agents/`, `skills/`). Findings are reported
as additional context; the hook is advisory and always exits 0, even when the
plugin root cannot be resolved or a probe itself fails.

Python standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT_ENV = "BARD_PLUGIN_ROOT"
SDK_ROOT_ENV = "PLUGIN_ROOT"
PROJECT_ENV = "OPENHANDS_PROJECT_DIR"
SELF_PATH = Path("hooks") / "scripts" / "bard_doctor.py"
REQUIRED_PATHS = (".plugin/plugin.json", "agents", "skills")
PIN_REL = Path("skills") / "bard-render" / "tools-image.json"


def _candidate_roots() -> list[Path]:
    candidates: list[Path] = []
    for env in (ROOT_ENV, SDK_ROOT_ENV):
        root = os.environ.get(env)
        if root:
            candidates.append(Path(root).expanduser())
    project = os.environ.get(PROJECT_ENV) or "."
    candidates.append(Path(project).expanduser() / "plugins" / "bard")
    home = Path.home()
    candidates.append(home / ".agents" / "plugins" / "bard")
    candidates.append(home / ".openhands" / "plugins" / "installed" / "bard")
    # OpenHands docker conversation runtime: inner
    # HOME=/var/openhands/.openhands holds the installed plugins.
    candidates.append(home / "plugins" / "installed" / "bard")
    persistence = os.environ.get("OH_PERSISTENCE_DIR")
    if persistence:
        candidates.append(
            Path(persistence).expanduser() / "plugins" / "installed" / "bard"
        )
    return candidates


def _resolve_root() -> Path | None:
    """Resolve the plugin root exactly like the hooks.json command template."""
    for candidate in _candidate_roots():
        if (candidate / SELF_PATH).is_file():
            return candidate.resolve()
    return None


def _findings(root: Path | None) -> list[str]:
    lines: list[str] = []
    if root is None:
        lines.append(
            "plugin root unresolved; checked "
            + ", ".join(str(c) for c in _candidate_roots())
        )
    else:
        missing = [rel for rel in REQUIRED_PATHS if not (root / rel).exists()]
        if missing:
            lines.append(
                f"plugin layout incomplete at {root}: missing {', '.join(missing)}"
            )
        else:
            lines.append(f"plugin layout ok at {root}")
    repo = root.parents[1] if root is not None and len(root.parents) > 1 else None
    development = (
        repo is not None
        and (repo / ".git").exists()
        and (repo / "docker/bard-tools.Dockerfile").is_file()
    )
    tools = ("docker",) if development else ("docker", "gh")
    found = {tool: shutil.which(tool) for tool in tools}
    lines.append(
        "tools: "
        + ", ".join(f"{tool}={'ok' if found[tool] else 'missing'}" for tool in tools)
    )
    pin_ok = False
    if development and root is not None:
        pin_path = root / PIN_REL
        try:
            pin = json.loads(pin_path.read_text(encoding="utf-8"))
            pin_ok = bool(pin.get("image") and pin.get("digest"))
        except (OSError, json.JSONDecodeError):
            pin_ok = False
        lines.append(f"bard-tools pin: {'ok' if pin_ok else 'missing or unpinned'}")
    elif root is not None:
        lines.append(
            "bard-tools pin: verified from versioned Release metadata at render time"
        )
    if not found["docker"]:
        lines.append("score.png unavailable: needs docker")
    elif development and not pin_ok:
        lines.append("score.png unavailable: needs a development image pin")
    elif not development and not found["gh"]:
        lines.append("score.png release verification unavailable: needs GitHub CLI")
    lines.append(_liaison_line())
    return lines


def _liaison_line() -> str:
    """Advisory summary of open bard liaison requests (SLP v2)."""
    try:
        script = Path(__file__).resolve().parents[2] / "scripts" / "bard_liaison.py"
        if not script.is_file():
            return "liaison inbox: bard_liaison.py not found"
        spec = importlib.util.spec_from_file_location("bard_liaison", script)
        if spec is None or spec.loader is None:
            return "liaison inbox: bard_liaison.py not loadable"
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        root = Path(os.environ.get(PROJECT_ENV) or ".").resolve()
        report = module.inbox(root)
        counts = Counter(r["state"] for r in report["requests"])
        summary = ", ".join(
            f"{state}={counts.get(state, 0)}"
            for state in ("new", "blocked", "stale", "answered")
        )
        return f"liaison inbox: {summary}, malformed={len(report['malformed'])}"
    except Exception as exc:  # noqa: BLE001 - advisory only
        return f"liaison inbox: probe failed ({exc})"


def main() -> int:
    try:
        context = "bard doctor: " + "; ".join(_findings(_resolve_root()))
    except Exception as exc:  # noqa: BLE001 - the doctor is advisory
        print(f"bard_doctor: {exc}", file=sys.stderr)
        context = "bard doctor: probe failed; see the hook stderr log"
    print(json.dumps({"decision": "allow", "additionalContext": context}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
