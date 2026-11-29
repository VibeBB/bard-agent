"""Release metadata, candidate provenance, and workflow policy."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import nullcontext
from http.client import HTTPMessage
from pathlib import Path
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "plugins/bard/skills/bard-render/scripts"))

from scripts import validate_release_candidate as candidate  # noqa: E402

import bard_release_image as installed  # pyright: ignore[reportMissingImports]  # noqa: E402
import render_score_png as renderer  # pyright: ignore[reportMissingImports]  # noqa: E402

SHA = "a" * 40
OLDER = "b" * 40
DIGEST = "sha256:" + "c" * 64
TAG = "v1.2.3"
IMAGE = f"{candidate.PACKAGE}@{DIGEST}"


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    path = tmp_path / "plugin.json"
    path.write_text('{"version":"1.2.3"}', encoding="utf-8")
    return path


def test_metadata_verification_binds_workflow_tag_and_commit(
    monkeypatch: pytest.MonkeyPatch, plugin: Path, tmp_path: Path
) -> None:
    manifest = tmp_path / "manifest.json"
    candidate.write_manifest(manifest, TAG, SHA, IMAGE)

    def download(tag: str, asset: str) -> bytes:
        assert tag == TAG
        return manifest.read_bytes() if asset == installed.MANIFEST else b"bundle"

    def verify(
        args: list[str],
        *,
        check: bool,
        capture_output: bool,
        encoding: str,
        timeout: int,
    ) -> None:
        assert check and capture_output and encoding == "utf-8" and timeout > 0
        assert Path(args[3]).read_bytes() == manifest.read_bytes()
        assert Path(args[5]).read_bytes() == b"bundle"
        assert args[args.index("--source-ref") + 1] == f"refs/tags/{TAG}"
        assert args[args.index("--source-digest") + 1] == SHA
        assert args[args.index("--signer-workflow") + 1] == installed.RELEASE_WORKFLOW

    monkeypatch.setattr(installed, "_download", download)
    monkeypatch.setattr(installed.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(installed.subprocess, "run", verify)
    assert installed.resolve(plugin) == installed.ReleaseImage(DIGEST, SHA)
    bundle = tmp_path / "bundle.jsonl"
    bundle.write_bytes(b"bundle")
    assert installed.verify_local(plugin, manifest, bundle) == installed.ReleaseImage(
        DIGEST, SHA
    )


def test_rejects_invalid_release_asset_and_bad_signature(
    monkeypatch: pytest.MonkeyPatch, plugin: Path
) -> None:
    entry = {"tag": "v1.2.2", "image": installed.IMAGE, "digest": DIGEST, "commit": SHA}

    def download(_tag: str, _asset: str) -> bytes:
        return json.dumps(entry).encode()

    def reject(
        args: list[str],
        *,
        check: bool,
        capture_output: bool,
        encoding: str,
        timeout: int,
    ) -> None:
        raise subprocess.CalledProcessError(
            1, args, "verification detail", "invalid signature"
        )

    monkeypatch.setattr(installed, "_download", download)
    monkeypatch.setattr(installed.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(installed.subprocess, "run", reject)
    with pytest.raises(ValueError, match="invalid Bard release image metadata"):
        installed.resolve(plugin)
    entry["tag"] = TAG
    with pytest.raises(ValueError, match=r"verification detail\ninvalid signature"):
        installed.resolve(plugin)


@pytest.mark.parametrize(
    "tag_requires_metadata,published", [(True, True), (True, False), (False, True)]
)
def test_missing_metadata_uses_lock_only_for_default_branch_or_legacy_tag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tag_requires_metadata: bool,
    published: bool,
) -> None:
    plugin_json = tmp_path / "plugin.json"
    plugin_json.write_text('{"version":"1.2.3"}', encoding="utf-8")

    def urlopen(url: str, *, timeout: int) -> object:
        marker = (
            f"https://raw.githubusercontent.com/{installed.REPOSITORY}/refs/tags/{TAG}"
        )
        if tag_requires_metadata and url == f"{marker}/{installed.VERIFIER_PATH}":
            return nullcontext()
        if (
            published
            and url
            == f"https://api.github.com/repos/{installed.REPOSITORY}/releases/tags/{TAG}"
        ):
            return nullcontext()
        raise HTTPError(url, 404, "not found", HTTPMessage(), None)

    monkeypatch.setattr(installed, "urlopen", urlopen)
    if tag_requires_metadata and published:
        with pytest.raises(installed.MissingManifest, match=TAG):
            installed.resolve_if_released(plugin_json)
    else:
        assert installed.resolve_if_released(plugin_json) is None
        with pytest.raises(installed.MissingManifest, match=TAG):
            installed.resolve(plugin_json)


def test_legacy_lock_fallback_does_not_depend_on_release_api_quota(
    monkeypatch: pytest.MonkeyPatch, plugin: Path, tmp_path: Path
) -> None:
    def urlopen(url: str, *, timeout: int) -> object:
        if url.startswith("https://api.github.com/"):
            raise HTTPError(url, 403, "API rate limit exceeded", HTTPMessage(), None)
        raise HTTPError(url, 404, "Not Found", HTTPMessage(), None)

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(installed, "urlopen", urlopen)
    assert installed.resolve_if_released(plugin) is None
    with pytest.raises(HTTPError, match="API rate limit exceeded"):
        installed.resolve_if_released(plugin, allow_legacy=False)


def test_detached_tag_checkout_binds_verified_commit(
    monkeypatch: pytest.MonkeyPatch, plugin: Path, tmp_path: Path
) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=tmp_path, encoding="utf-8"
        ).strip()

    git("init", "-q")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "-qm",
        "initial",
        "--allow-empty",
    )
    commit = git("rev-parse", "HEAD")
    git("tag", TAG)
    release = None

    def resolve(
        path: Path, *, allow_legacy: bool = True, require_cache: bool = False
    ) -> installed.ReleaseImage | None:
        assert path == plugin and not allow_legacy
        return release

    monkeypatch.setattr(installed, "resolve_if_released", resolve)
    assert installed.resolve_checkout(plugin, tmp_path) is None
    git("switch", "--detach", "-q", TAG)
    assert installed.resolve_checkout(plugin, tmp_path) is None
    release = installed.ReleaseImage(DIGEST, commit)
    assert installed.resolve_checkout(plugin, tmp_path) == release
    release = installed.ReleaseImage(DIGEST, SHA)
    with pytest.raises(ValueError, match="does not match checkout commit"):
        installed.resolve_checkout(plugin, tmp_path)


@pytest.mark.parametrize("writable", [True, False])
def test_verified_release_cache_reuses_local_bundle_and_root(
    monkeypatch: pytest.MonkeyPatch,
    plugin: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    writable: bool,
) -> None:
    manifest = tmp_path / "manifest.json"
    candidate.write_manifest(manifest, TAG, SHA, IMAGE)
    offline = False

    def download(tag: str, asset: str) -> bytes:
        assert not offline and tag == TAG
        return manifest.read_bytes() if asset == installed.MANIFEST else b"bundle"

    def trusted_root(args: list[str], **_kwargs: object) -> bytes:
        assert not offline and args[-1] == "trusted-root"
        return b"trusted root"

    def verify(args: list[str], **_kwargs: object) -> None:
        assert Path(args[3]).read_bytes() == manifest.read_bytes()
        assert Path(args[5]).read_bytes() == b"bundle"
        assert (
            Path(args[args.index("--custom-trusted-root") + 1]).read_bytes()
            == b"trusted root"
        )

    def which(_name: str) -> str:
        return "/usr/bin/gh"

    def read_only_cache(_cache: Path, *_files: Path) -> None:
        raise PermissionError("read-only cache")

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(installed, "_download", download)
    monkeypatch.setattr(installed.shutil, "which", which)
    monkeypatch.setattr(installed.subprocess, "check_output", trusted_root)
    monkeypatch.setattr(installed.subprocess, "run", verify)
    if not writable:
        monkeypatch.setattr(installed, "_write_cache", read_only_cache)
    assert installed.resolve_if_released(plugin) == installed.ReleaseImage(DIGEST, SHA)
    if not writable:
        assert "cannot cache verified release metadata" in capsys.readouterr().err
        installed_root = tmp_path / "installed"
        metadata = installed_root / ".plugin"
        metadata.mkdir(parents=True)
        (metadata / "plugin.json").write_bytes(plugin.read_bytes())
        monkeypatch.setattr(renderer, "PLUGIN_ROOT", installed_root)
        monkeypatch.setattr(renderer, "DEVELOPMENT_ROOT", tmp_path)
        monkeypatch.delenv("BARD_TOOLS_IMAGE", raising=False)
        assert renderer.main(["--prewarm", "--json"]) != 0
        result = json.loads(capsys.readouterr().out)
        assert result["ok"] is False
        assert (
            "cannot cache verified release metadata: read-only cache"
            in result["reason"]
        )
        return
    offline = True
    assert installed.resolve_if_released(plugin) == installed.ReleaseImage(DIGEST, SHA)


def test_manifest_rejects_extra_keys(
    monkeypatch: pytest.MonkeyPatch, plugin: Path
) -> None:
    def download(_tag: str, _asset: str) -> bytes:
        return json.dumps(
            {
                "tag": TAG,
                "image": installed.IMAGE,
                "digest": DIGEST,
                "commit": SHA,
                "extra": 1,
            }
        ).encode()

    monkeypatch.setattr(installed, "_download", download)
    with pytest.raises(ValueError, match="invalid .* release image metadata"):
        installed.resolve(plugin)


def test_candidate_falls_back_only_to_unchanged_attested_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def git(*_args: str) -> str:
        return f"{SHA}\n{OLDER}"

    def verify(source: str) -> str:
        if source == SHA:
            raise subprocess.CalledProcessError(1, "gh")
        return IMAGE

    def changed(source: str, _sha: str) -> bool:
        return source == OLDER

    monkeypatch.setattr(candidate, "git", git)
    monkeypatch.setattr(candidate, "verify_candidate", verify)
    monkeypatch.setattr(candidate, "_inputs_changed", lambda *_: False)
    assert candidate.resolve_candidate(SHA) == (OLDER, IMAGE)
    monkeypatch.setattr(candidate, "_inputs_changed", changed)
    with pytest.raises(ValueError, match="no provenance-verified candidate"):
        candidate.resolve_candidate(SHA)


def test_candidate_inputs_match_both_publisher_filters() -> None:
    publisher = (ROOT / candidate.PUBLISHER).read_text(encoding="utf-8")
    filters = re.findall(r'    paths:\n((?:      - "[^"]+"\n)+)', publisher)
    assert len(filters) == 2
    inputs = {
        "!" + path.removeprefix(":(exclude)") if path.startswith(":(exclude)") else path
        for path in candidate.INPUTS
    }
    for paths in filters:
        assert set(re.findall(r'- "([^"]+)"', paths)) == inputs
    assert ".trivyignore" in inputs
    assert {
        "docker/**",
        "scripts/measure_image_tools.py",
        "scripts/package_level_sbom.py",
    } <= inputs


def test_candidate_attestation_is_after_gates_and_release_is_tag_only() -> None:
    workflows = ROOT / ".github/workflows"
    publisher = (workflows / "publish-bard-images.yml").read_text(encoding="utf-8")
    proof = publisher.index("Attest gated tools image provenance")
    for gate in (
        "Verify published tools smoke",
        "Scan tools image (Trivy SARIF)",
        "Validate tools SPDX SBOM",
        "Attest tools SBOM",
    ):
        assert publisher.index(gate) < proof
    assert "gh pr create" not in publisher
    assert "imagetools create" not in publisher
    assert "scan-ref: ${{ env.TOOLS_REF }}" in publisher
    release = (workflows / "release.yml").read_text(encoding="utf-8")
    assert 'on:\n  push:\n    tags: ["v[0-9]+.[0-9]+.[0-9]+"]\n' in release
    assert "workflow_dispatch" not in release
    publish = release[release.index("\n  publish:") :]
    assert "environment: production" in publish
    assert "gh release create" in publish and "--verify-tag" in publish
    assert publish.index("Attest versioned image") < publish.index(
        "metadata = verify_local("
    )
    assert publish.index("metadata = verify_local(") < publish.index("--publish-check")
    post_publish = publish.split(
        "Verify the published image metadata as an installed plugin", 1
    )[1]
    assert "unset GH_TOKEN GITHUB_TOKEN" in post_publish
    assert "github.token" not in post_publish.split("Promote latest only", 1)[0]
    assert publish.index("--publish-check") < publish.index("imagetools create")
    assert publish.index("gh release create") < publish.index("metadata = resolve(")
    assert publish.index('gh attestation verify "$zip"') < publish.index(
        "gh release create"
    )
    publication, promotion = publish.split("\n  promote_latest:", 1)
    assert ":latest" not in publication
    assert "needs: [validate, publish]" in promotion
    assert "environment: production" in promotion
    assert "gh release create" not in promotion
    assert promotion.index("metadata = resolve(") < promotion.index("releases/latest")
    assert promotion.index("releases/latest") < promotion.index("imagetools create")


def test_production_policy_refuses_draft_on_later_api_page(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Release Test",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            cwd=tmp_path,
            text=True,
        ).strip()

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "release test")
    sha = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", sha)
    git("tag", "-a", TAG, "-m", "test annotated tag")
    git("clone", "-q", "--bare", ".", "remote.git")
    git("remote", "add", "origin", str(tmp_path / "remote.git"))
    event = tmp_path / "event.json"
    event.write_text('{"deleted":false}', encoding="utf-8")
    gh = tmp_path / "gh"
    gh.write_text(
        """#!/usr/bin/env bash
case "${*: -1}" in
  */environments/production) printf '%s\n' "$TEST_ENVIRONMENT" ;;
  */deployment-branch-policies*)
    echo '[{"branch_policies":[{"name":"v*","type":"tag"}]}]' ;;
  */releases*) printf '%s\n' "$TEST_RELEASES" ;;
  *) exit 1 ;;
esac
""",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    python = tmp_path / "python3"
    python.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    python.chmod(0o755)
    production = {
        "can_admins_bypass": False,
        "deployment_branch_policy": {
            "protected_branches": False,
            "custom_branch_policies": True,
        },
        "protection_rules": [{"type": "required_reviewers", "reviewers": [{"id": 1}]}],
    }
    env = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_EVENT_PATH": str(event),
        "GITHUB_REF": f"refs/tags/{TAG}",
        "GITHUB_REF_NAME": TAG,
        "GITHUB_REPOSITORY": installed.REPOSITORY,
        "GITHUB_SHA": sha,
        "TEST_ENVIRONMENT": json.dumps(production),
    }

    def run(releases: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(ROOT / "scripts/validate_release.sh"), "--publish-check"],
            cwd=tmp_path,
            env=env | {"TEST_RELEASES": releases},
            capture_output=True,
            text=True,
            check=False,
        )

    assert run("[[]]").returncode == 0
    result = run(f'[[{{"tag_name":"v0.1.0"}}],[{{"tag_name":"{TAG}","draft":true}}]]')
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "Cannot confirm there is no existing Release" in output

    git("commit", "--allow-empty", "-qm", "different commit")
    moved_sha = git("rev-parse", "HEAD")
    git("--git-dir=remote.git", "fetch", "-q", str(tmp_path), moved_sha)
    git("--git-dir=remote.git", "update-ref", f"refs/tags/{TAG}", moved_sha)
    git("switch", "--detach", "-q", sha)
    result = run("[[]]")
    assert result.returncode != 0
    assert "Remote tag and checkout must resolve to the same commit" in result.stderr
