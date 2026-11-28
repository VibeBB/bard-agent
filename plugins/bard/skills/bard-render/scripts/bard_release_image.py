"""Resolve and authenticate the tools image for a published Bard version."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple
from urllib.request import urlopen

REPOSITORY = "VibeBB/bard-agent"
IMAGE = "ghcr.io/vibebb/bard-tools"
RELEASE_WORKFLOW = f"{REPOSITORY}/.github/workflows/release.yml"
MANIFEST = "bard-tools-image.json"
BUNDLE = "bard-tools-image.bundle.jsonl"
VERSION_RE = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
SHA_RE = re.compile(r"[0-9a-f]{40}")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
MAX_ASSET_BYTES = 1024 * 1024


class ReleaseImage(NamedTuple):
    digest: str
    commit: str


def _download(tag: str, asset: str) -> bytes:
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{asset}"
    with urlopen(url, timeout=30) as response:  # noqa: S310 - fixed HTTPS origin and asset names
        data = response.read(MAX_ASSET_BYTES + 1)
    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError(f"invalid release asset size: {asset}")
    return data


def _manifest(data: bytes, tag: str) -> ReleaseImage:
    entry: object = json.loads(data)
    if not isinstance(entry, dict):
        raise ValueError("invalid Bard release image metadata")
    digest: object = entry.get("digest")  # pyright: ignore[reportUnknownMemberType]
    commit: object = entry.get("commit")  # pyright: ignore[reportUnknownMemberType]
    if (
        entry.get("tag") != tag  # pyright: ignore[reportUnknownMemberType]
        or entry.get("image") != IMAGE  # pyright: ignore[reportUnknownMemberType]
        or not isinstance(digest, str)
        or not DIGEST_RE.fullmatch(digest)
        or not isinstance(commit, str)
        or not SHA_RE.fullmatch(commit)
    ):
        raise ValueError("invalid Bard release image metadata")
    return ReleaseImage(digest, commit)


def resolve(plugin_json: Path) -> ReleaseImage:
    plugin: object = json.loads(plugin_json.read_text(encoding="utf-8"))
    version: object = (
        plugin.get("version") if isinstance(plugin, dict) else None  # pyright: ignore[reportUnknownMemberType]
    )
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise ValueError("invalid Bard plugin version")
    tag = f"v{version}"
    gh = shutil.which("gh")
    if gh is None:
        raise ValueError("GitHub CLI (gh) is required to verify Bard release metadata")
    data = _download(tag, MANIFEST)
    image = _manifest(data, tag)
    with tempfile.TemporaryDirectory(prefix="bard-image-") as tmp:
        manifest = Path(tmp) / MANIFEST
        manifest.write_bytes(data)
        bundle = Path(tmp) / BUNDLE
        bundle.write_bytes(_download(tag, BUNDLE))
        subprocess.run(
            [
                gh,
                "attestation",
                "verify",
                str(manifest),
                "--bundle",
                str(bundle),
                "--repo",
                REPOSITORY,
                "--signer-workflow",
                RELEASE_WORKFLOW,
                "--source-ref",
                f"refs/tags/{tag}",
                "--source-digest",
                image.commit,
                "--signer-digest",
                image.commit,
                "--deny-self-hosted-runners",
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    return image
