"""Tests for scripts/check_dependency_updates.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "check_dependency_updates.py"


@pytest.fixture(scope="session")
def dep_check() -> Any:
    spec = importlib.util.spec_from_file_location("check_dependency_updates", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_dependency_updates"] = module
    spec.loader.exec_module(module)
    return module


def test_project_dependencies_parsed(dep_check: Any) -> None:
    deps = dep_check.dependency_names(dep_check.project_data(REPO_ROOT))
    assert "openhands-sdk" in deps
    assert "openhands-tools" in deps
    assert "pytest" in deps
    assert "ruff" in deps


def exact_dependency_version(data: Any, name: str) -> str:
    project = data.get("project", {})
    requirements = list(project.get("dependencies", []))
    for group in data.get("dependency-groups", {}).values():
        requirements.extend(group)
    for requirement in requirements:
        requirement_name, separator, version = requirement.partition("==")
        if separator and requirement_name.strip() == name:
            return version.split(";", 1)[0].strip().rstrip('",')
    raise AssertionError(f"{name} is not exactly pinned")


def test_lock_versions_cover_direct_deps(dep_check: Any) -> None:
    versions = dep_check.lock_versions(REPO_ROOT)
    deps = dep_check.dependency_names(dep_check.project_data(REPO_ROOT))
    missing = [name for name in deps if name not in versions]
    assert missing == []
    assert versions["openhands-sdk"] == exact_dependency_version(
        dep_check.project_data(REPO_ROOT), "openhands-sdk"
    )
    assert versions["pytest"] == "9.2.0"


def test_uv_pin_parsed(dep_check: Any) -> None:
    assert dep_check.uv_version_pin(REPO_ROOT) == "==0.14.0"


def test_workflow_files_have_expected_suffixes(dep_check: Any) -> None:
    files = dep_check.workflow_files(REPO_ROOT)
    assert all(f.suffix in {".yml", ".yaml"} for f in files)


def test_docker_arg_pins_parsed(dep_check: Any) -> None:
    assert dep_check.docker_arg_pins(REPO_ROOT) == {
        "SECURITY_UPDATE_CACHE_BUSTER": "local"
    }


def test_docker_base_image_parsed(dep_check: Any) -> None:
    assert dep_check.docker_base_image(REPO_ROOT) == ("debian", "13-slim")


def test_subpath_actions_resolve_to_owner_repo(dep_check: Any) -> None:
    """uses: owner/repo/sub/path@sha pins track the owning repo's tags."""
    tags = {"https://github.com/github/codeql-action": ["v4.39.0", "v4.40.0"]}
    statuses = dep_check.check_github_actions(
        REPO_ROOT, list_remote_tags=lambda url: tags.get(url, [])
    )
    codeql = next(
        status for status in statuses if status.name == "github/codeql-action"
    )
    assert codeql.current == "v4.39.7"
    assert codeql.latest == "v4.40.0"
    assert codeql.outdated is True


def test_wheel_download_pin_parsed(dep_check: Any) -> None:
    """The sha256-pinned zizmor wheel in workflow-lint.yml is tracked."""
    statuses = dep_check.check_workflow_downloads(
        REPO_ROOT,
        fetch_json=lambda url: {"info": {"version": "1.31.0"}},
        list_remote_tags=lambda url: [],
    )
    zizmor = next(status for status in statuses if status.name == "zizmor")
    assert zizmor.surface == "workflow-download"
    assert zizmor.current == "1.33.1"
    assert zizmor.latest == "1.31.0"
    assert zizmor.outdated is True


def test_release_download_pin_parsed(dep_check: Any) -> None:
    """The sha256-pinned actionlint tarball in workflow-lint.yml is tracked."""
    statuses = dep_check.check_workflow_downloads(
        REPO_ROOT,
        fetch_json=lambda url: {},
        list_remote_tags=lambda url: ["v1.7.11", "v1.7.12"],
    )
    actionlint = next(
        status for status in statuses if status.name == "rhysd/actionlint"
    )
    assert actionlint.surface == "workflow-download"
    assert actionlint.current == "v1.7.12"
    assert actionlint.latest == "v1.7.12"
    assert actionlint.outdated is False


def test_trivy_version_input_parsed(dep_check: Any) -> None:
    """trivy `version:` inputs on aquasecurity actions track trivy releases."""
    statuses = dep_check.check_action_inputs(
        REPO_ROOT, list_remote_tags=lambda url: ["v0.77.0", "v0.78.0"]
    )
    trivy = next(status for status in statuses if status.name == "aquasecurity/trivy")
    assert trivy.surface == "action-input"
    assert trivy.current == "v0.77.0"
    assert trivy.latest == "v0.78.0"
    assert trivy.outdated is True
    assert "container-audit.yml" in trivy.source
    assert "publish-bard-images.yml" in trivy.source


def test_lynis_clone_pin_parsed(dep_check: Any) -> None:
    statuses = dep_check.check_git_clones(
        REPO_ROOT, list_remote_tags=lambda url: ["3.1.7"]
    )
    lynis = next(status for status in statuses if status.name == "CISOfy/lynis")
    assert lynis.current == "3.1.7"
    assert lynis.latest == "3.1.7"
    assert lynis.outdated is False


def test_git_clones_report_outdated_and_fetch_failed(dep_check: Any) -> None:
    statuses = dep_check.check_git_clones(
        REPO_ROOT, list_remote_tags=lambda url: ["3.1.7", "3.2.0"]
    )
    lynis = next(status for status in statuses if status.name == "CISOfy/lynis")
    assert lynis.latest == "3.2.0"
    assert lynis.outdated is True

    def failed_tags(url: str) -> list[str]:
        raise OSError(url)

    statuses = dep_check.check_git_clones(REPO_ROOT, list_remote_tags=failed_tags)
    lynis = next(status for status in statuses if status.name == "CISOfy/lynis")
    assert lynis.latest == "?"
    assert lynis.fetch_failed is True
    assert lynis.outdated is False


def test_render_markdown_groups_by_surface(dep_check: Any) -> None:
    statuses = [
        dep_check.DependencyStatus(
            "pypi", "pydantic", "2.13.5", "2.13.5", "pyproject.toml", False
        ),
        dep_check.DependencyStatus(
            "pypi", "mcp", "1.30.0", "2.2.0", "pyproject.toml", True
        ),
        dep_check.DependencyStatus(
            "docker-base",
            "debian",
            "13-slim",
            "13-slim",
            "docker/bard-tools.Dockerfile",
            False,
        ),
    ]
    markdown = dep_check.render_markdown(statuses)
    assert "## PyPI (direct dependencies)" in markdown
    assert "## Docker base image" in markdown
    assert "| mcp | 1.30.0 | 2.2.0 | update available | pyproject.toml |" in markdown
    assert "| pydantic | 2.13.5 | 2.13.5 | up to date | pyproject.toml |" in markdown
    assert "update candidates: 1" in markdown


def test_apply_deferrals_marks_matching_outdated(
    dep_check: Any, tmp_path: Path
) -> None:
    deferrals_path = tmp_path / "scripts" / "dependency_update_deferrals.json"
    deferrals_path.parent.mkdir(parents=True)
    deferrals_path.write_text(
        json.dumps(
            {
                "deferrals": [
                    {
                        "surface": "pypi",
                        "name": "mcp",
                        "latest": "2.2.0",
                        "review_by": "2999-01-01",
                        "reason": "test",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    deferrals = dep_check.load_deferrals(tmp_path)
    statuses = dep_check.apply_deferrals(
        [
            dep_check.DependencyStatus(
                "pypi", "mcp", "1.30.0", "2.2.0", "pyproject.toml", True
            )
        ],
        deferrals,
        date(2026, 9, 23),
    )
    assert statuses[0].deferred is True
    assert statuses[0].outdated is False
    assert "test" in statuses[0].note


def test_fetch_failures_are_unknown_and_counted(
    dep_check: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def failed_json(url: str) -> Any:
        raise OSError(url)

    def failed_tags(url: str) -> list[str]:
        raise OSError(url)

    monkeypatch.setattr(dep_check, "_default_fetch_json", failed_json)
    statuses = [
        *dep_check.check_pypi(REPO_ROOT, fetch_json=failed_json),
        *dep_check.check_uv_pin(REPO_ROOT, fetch_json=failed_json),
        *dep_check.check_github_actions(REPO_ROOT, list_remote_tags=failed_tags),
    ]
    if hasattr(dep_check, "check_docker_args"):
        statuses.extend(
            dep_check.check_docker_args(REPO_ROOT, list_remote_tags=failed_tags)
        )
    if hasattr(dep_check, "check_docker_base"):
        statuses.extend(dep_check.check_docker_base(REPO_ROOT, fetch_json=failed_json))
    unknown = [status for status in statuses if status.fetch_failed]

    assert unknown
    assert all(not status.outdated for status in unknown)
    assert {"pypi", "uv-pin", "github-actions"} <= {
        status.surface for status in unknown
    }

    def failed_report(_root: Path) -> list[Any]:
        return unknown

    def no_deferrals(_root: Path) -> list[Any]:
        return []

    monkeypatch.setattr(dep_check, "check_dependency_updates", failed_report)
    monkeypatch.setattr(dep_check, "load_deferrals", no_deferrals)
    report_path = tmp_path / "report.json"
    assert (
        dep_check.main(["--repo-root", str(REPO_ROOT), "--json", str(report_path)]) == 0
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["unknown_count"] == len(unknown)
    assert report["outdated_count"] == 0
    assert "| unknown |" in capsys.readouterr().out


def test_python_versions_skip_older_legs_when_source_covers_latest(
    dep_check: Any, tmp_path: Path
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=3.12"\n', encoding="utf-8"
    )
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        "jobs:\n  verify:\n    strategy:\n      matrix:\n"
        '        python-version: ["3.12", "3.13", "3.14", "3.15"]\n',
        encoding="utf-8",
    )
    statuses = dep_check.check_python_versions(
        tmp_path,
        list_remote_tags=lambda url: ["v3.12.0", "v3.13.0", "v3.14.0", "v3.15.0"],
    )
    ci_statuses = [status for status in statuses if status.source.endswith("ci.yml")]
    assert ci_statuses
    assert all(not status.outdated for status in ci_statuses)


def test_python_versions_still_flag_source_without_latest(
    dep_check: Any, tmp_path: Path
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=3.12"\n', encoding="utf-8"
    )
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        "jobs:\n  verify:\n    steps:\n      - uses: actions/setup-python@x\n"
        '        with:\n          python-version: "3.12"\n',
        encoding="utf-8",
    )
    statuses = dep_check.check_python_versions(
        tmp_path,
        list_remote_tags=lambda url: ["v3.12.0", "v3.13.0", "v3.14.0", "v3.15.0"],
    )
    ci_statuses = [status for status in statuses if status.source.endswith("ci.yml")]
    assert ci_statuses
    assert all(status.outdated for status in ci_statuses)


def test_default_run_uv_reads_update_lines_from_stderr(
    tmp_path: Path, dep_check: Any
) -> None:
    fake_uv = tmp_path / "fake-uv"
    fake_uv.write_text(
        "#!/bin/sh\necho 'Update transitive-dep v1.0.0 -> v1.1.0' >&2\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    output = dep_check._default_run_uv([str(fake_uv)], tmp_path)
    assert "Update transitive-dep v1.0.0 -> v1.1.0" in output
