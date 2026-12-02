"""Reject writes to rendered song artifacts.

song.abc, song.mid, song.mml, song.md, song.provenance.json, song.lint.json
and score.png are projections of the proposal — render_song.py,
lint_score.py and render_score_png.py are the only writers. cues.json,
cues.md, cues.provenance.json and cue-<id>.mid / cue-<id>.mml are projections
of a product cue set and render_cues.py is their only writer. Editing them by
hand breaks the proposal-is-truth invariant; they must be re-rendered from
the proposal.

Only path-bearing arguments decide the verdict: file bodies such as
file_text/new_str may legitimately mention artifact names, so payload content
is never scanned. For the terminal, writes are detected from shell-level
operators (redirects, tee, cp/mv destinations, dd, sed -i, rm, mkdir, chmod,
...) instead of any mention of a protected path, so read-only commands like
`find` or `grep` on the artifacts are allowed.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any, cast

ARTIFACT_NAMES = (
    "song.abc",
    "song.mid",
    "song.mml",
    "song.md",
    "song.provenance.json",
    "song.lint.json",
    "song.contour.svg",
    "song.contour.png",
    "cues.json",
    "cues.md",
    "cues.provenance.json",
    "cues.timeline.svg",
    "cues.timeline.png",
)
RECORD_NAMES = (
    "decisions.jsonl",
    "impressions.jsonl",
    "vision-reviews.jsonl",
    "vision-tool-events.jsonl",
    "image-observations.jsonl",
    "reads.jsonl",
    "insights.jsonl",
    "reconciles.jsonl",
    "song-receipts.jsonl",
    "records-status.json",
)
CUE_ARTIFACT_RE = re.compile(r"^cue-[a-z][a-z0-9_]{0,31}\.(?:mid|mml)$")
UX_RESPONSE_SUFFIX = ".ux-response.json"
# Song deliveries are written only by `bard_cli.py record song-delivery`.
SONG_DELIVERY_RE = re.compile(r"^[^/]*\.bard-song\.json$")
WRITE_TOOLS = {"file_editor", "apply_patch"}
VIEW_ACTIONS = {"view", "read", "undo_edit"}
WRITE_ACTIONS = {"create", "str_replace", "insert", "edit", "write"}
PATH_KEYS = ("path", "file_path", "paths", "target_file", "old_path", "new_path")
PATCH_PREFIXES = (
    "*** Update File:",
    "*** Add File:",
    "*** Delete File:",
    "*** Move to:",
)
COMMAND_SEPARATORS = {"|", "||", "&&", "&", ";", "(", ")"}
WRAPPER_COMMANDS = {
    "sudo",
    "doas",
    "env",
    "nice",
    "time",
    "ionice",
    "taskset",
    "stdbuf",
}
LAST_OPERAND_WRITES = {"cp", "mv", "install", "rsync", "ln", "scp", "cpio"}
ANY_OPERAND_WRITES = {
    "tee",
    "rm",
    "rmdir",
    "touch",
    "mkdir",
    "chmod",
    "chown",
    "chgrp",
    "truncate",
    "shred",
}


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [item for child in value.values() for item in _strings(child)]
    if isinstance(value, list):
        return [item for child in value for item in _strings(child)]
    return []


def _path_values(tool_input: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in PATH_KEYS:
        if key in tool_input:
            values.extend(_strings(tool_input[key]))
    return values


def _patch_paths(tool_input: dict[str, Any]) -> list[str]:
    patch = tool_input.get("patch")
    if not isinstance(patch, str):
        return []
    return [
        line[len(prefix) :].strip()
        for line in patch.splitlines()
        for prefix in PATCH_PREFIXES
        if line.startswith(prefix)
    ]


def _workspace(payload: dict[str, Any]) -> Path:
    return Path(
        payload.get("working_dir") or os.environ.get("OPENHANDS_PROJECT_DIR") or "."
    )


def _is_bard_response(path: Path, root: Path) -> bool:
    stem = path.name.removesuffix(UX_RESPONSE_SUFFIX)
    request = path.with_name(f"{stem}.ux-request.json")
    for candidate, field in ((request, "target_agent"), (path, "responder")):
        try:
            candidate = (root / candidate).resolve()
            candidate.relative_to(root.resolve())
            envelope = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(envelope, dict) and isinstance(envelope.get(field), str):
            return envelope[field] == "bard"
    return False


def _is_protected(value: str, root: Path, workspace: Path | None = None) -> bool:
    path = Path(value.replace("\\", "/"))
    path = Path(os.path.normpath(root / path))
    parts = tuple(part.lower() for part in path.parts)
    base = path.name.lower()
    if not base:
        return False
    return (
        base in ARTIFACT_NAMES
        or (base == "score.png" and "songs" in parts[:-1])
        or CUE_ARTIFACT_RE.match(base) is not None
        or (base in RECORD_NAMES and parts[-3:-1] == ("observations", "bard"))
        or (
            base.endswith(UX_RESPONSE_SUFFIX)
            and _is_bard_response(path, workspace or root)
        )
        or SONG_DELIVERY_RE.match(base) is not None
    )


def _is_artifact_write(payload: dict[str, Any]) -> bool:
    tool_name = payload.get("tool_name")
    if tool_name not in WRITE_TOOLS:
        return False
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    tool_input = cast(dict[str, Any], tool_input)
    root = _workspace(payload)
    if tool_name == "apply_patch":
        return any(
            _is_protected(value, root)
            for value in _path_values(tool_input) + _patch_paths(tool_input)
        )
    if not any(_is_protected(value, root) for value in _path_values(tool_input)):
        return False
    action = tool_input.get("command") or tool_input.get("action")
    if isinstance(action, str):
        if action in VIEW_ACTIONS:
            return False
        if action in WRITE_ACTIONS:
            return True
    return any(
        key in tool_input for key in ("file_text", "new_str", "content", "insert_text")
    )


def _operands(tokens: list[str]) -> list[str]:
    return [token for token in tokens if not token.startswith("-")]


def _command_name(token: str) -> str:
    return token.rsplit("/", 1)[-1]


def _terminal_write_target(command: str, root: Path) -> str | None:
    workspace = Path(os.environ.get("OPENHANDS_PROJECT_DIR") or root).resolve()
    root = root.resolve()
    next_root = root

    def protected(value: str) -> bool:
        return _is_protected(value, root, workspace)

    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in COMMAND_SEPARATORS:
            root = next_root
            i += 1
            continue
        if token in {">", ">>", "1>", "1>>", "2>", "2>>", "&>", "&>>"}:
            if i + 1 < len(tokens) and protected(tokens[i + 1]):
                return tokens[i + 1]
            i += 2
            continue
        redirect = re.match(r"^(\d*|&)>(>?)([^&].*)?$", token)
        if redirect is not None:
            target = redirect.group(3) or (tokens[i + 1] if i + 1 < len(tokens) else "")
            if protected(target):
                return target
            i += 2 if not redirect.group(3) else 1
            continue
        name = _command_name(token)
        if (
            name == "cd"
            and i + 1 < len(tokens)
            and not tokens[i + 1].startswith("-")
            and tokens[i + 1] not in COMMAND_SEPARATORS
            and not re.match(r"^(\d*|&)[<>]", tokens[i + 1])
        ):
            next_root = Path(os.path.normpath(root / tokens[i + 1]))
            i += 2
            continue
        if name in WRAPPER_COMMANDS:
            i += 1
            while (
                i < len(tokens) and "=" in tokens[i] and not tokens[i].startswith("-")
            ):
                i += 1
            continue
        if name == "dd":
            j = i + 1
            while j < len(tokens) and tokens[j] not in COMMAND_SEPARATORS:
                if tokens[j].startswith("of=") and protected(tokens[j][3:]):
                    return tokens[j][3:]
                j += 1
            i = j
            continue
        if name == "sed":
            j = i + 1
            args: list[str] = []
            in_place = False
            while j < len(tokens) and tokens[j] not in COMMAND_SEPARATORS:
                if tokens[j] == "-i" or tokens[j].startswith("-i"):
                    in_place = True
                else:
                    args.append(tokens[j])
                j += 1
            if in_place:
                for operand in _operands(args):
                    if protected(operand):
                        return operand
            i = j
            continue
        if name in LAST_OPERAND_WRITES or name in ANY_OPERAND_WRITES:
            j = i + 1
            args = []
            while j < len(tokens) and tokens[j] not in COMMAND_SEPARATORS:
                args.append(tokens[j])
                j += 1
            operands = _operands(args)
            if name in LAST_OPERAND_WRITES:
                operands = operands[-1:] if operands else []
            for operand in operands:
                if protected(operand):
                    return operand
            i = j
            continue
        i += 1
    return None


def _is_terminal_write(payload: dict[str, Any]) -> str | None:
    if payload.get("tool_name") != "terminal":
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if not isinstance(command, str):
        return None
    return _terminal_write_target(command, _workspace(payload))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"invalid hook input: {exc}", file=sys.stderr)
        return 2
    if not isinstance(payload, dict):
        print("invalid hook input: not an object", file=sys.stderr)
        return 2
    payload = cast(dict[str, Any], payload)
    if _is_artifact_write(payload):
        print(
            "song artifacts (song.abc/.mid/.mml/.md, song.provenance.json,"
            " song.lint.json, score.png) are render projections; regenerate "
            "them with"
            " render_song.py / render_score_png.py, never edit them directly",
            file=sys.stderr,
        )
        return 2
    target = _is_terminal_write(payload)
    if target is not None:
        print(
            f"song artifacts may not be written through the terminal: {target}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
