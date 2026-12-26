# Operations

## 2026-12-06 tooling update

- [uv 0.13.11](https://github.com/astral-sh/uv/releases/tag/0.13.11),
  [0.13.12](https://github.com/astral-sh/uv/releases/tag/0.13.12), and
  [0.13.13](https://github.com/astral-sh/uv/releases/tag/0.13.13): adopt
  credential selection/redaction, archive extraction, and resolver fixes
  through the existing required version. Keep preview indexes and lockfile
  features disabled; no package-index migration or Pyodide build is needed.
  The managed Python refresh does not change the selected Python minor.
- [Harden-Runner v2.24.0](https://github.com/step-security/harden-runner/releases/tag/v2.24.0):
  adopt the network attribution, DNS, and cache-mode fixes without changing
  network policy or enabling the enterprise Secure Registry.
- [setup-uv v10.4.1](https://github.com/astral-sh/setup-uv/releases/tag/v10.4.1)
  and [v10.4.2](https://github.com/astral-sh/setup-uv/releases/tag/v10.4.2):
  adopt the checksum refresh and version-manifest mirror fix. Keep the current
  mirror policy and resolve the version from the project pin where configured.

- [Trivy 0.77.0](https://github.com/aquasecurity/trivy/compare/v0.76.2...v0.77.0):
  adopt containerd image export, Node lockfile parsing, and secret detection
  fixes through the binary update. Keep existing scanners, severities, and
  exception handling; the new crypto scanner is not enabled.
- [OpenHands SDK and tools 1.67.0](https://github.com/OpenHands/software-agent-sdk/releases/tag/v1.67.0):
  adopt the pause and condensation fixes for SDK conversations, URL-safe
  Fernet derivation, and fail-closed settings reads in server builds. Existing
  encrypted tokens retain the same key bytes. Keep the configured models and
  gateway metadata behavior; this update does not deploy the remote server.

Operational detail for maintainers and installers: the release process,
plugin update caveats, and verification recipes. For a product overview see
the [README](../README.md).

## SBOM attestations

`publish-bard-images.yml` generates and attests a package-level SPDX-2.3 SBOM
for the published digest, uploads the full Syft SBOM as a 90-day workflow-run
artifact. The attested SBOM omits file entries and relationships involving files
to stay below the 16 MiB limit. `locked-image-check.yml` verifies the
SBOM attestation when present; an absent URL warns and continues. It also
renders the shipped score example through `render_score_png.py` and uploads
the smoke output.

## Release process

Configure `production` with required reviewers, administrator bypass disabled,
and exactly one deployment policy: the `v*` tag pattern.

Distribution uses unsigned, maintainer-created stable version tags.

1. Check that the intended tag is unused:
   `git ls-remote --exit-code --tags origin refs/tags/vX.Y.Z` must return
   exit status 2 (no matching tag). Stop on any other result.
2. Run `uv run python scripts/bump_version.py --set X.Y.Z` and merge the
   version bump through a pull request. Before tagging, confirm that the
   image publisher succeeded for the target commit or a first-parent ancestor
   with identical image and gate inputs.
3. Push the unsigned `vX.Y.Z` tag on the verified `main` commit. The release
   workflow validates the tag, version files, candidate provenance, and
   `production` policy. Normal CI, tag-based SDK install, and score renders
   using that exact digest must pass.
4. Approve the deployment in `production`. The publish job rechecks the
   policy, candidate and absence of any Release (including drafts), then
   publishes the versioned image and Release without creating a Git tag.
5. The Release contains both ZIPs, their provenance bundle, and the signed
   `bard-tools-image.json` with `bard-tools-image.bundle.jsonl`. Existing
   Releases are never modified by the workflow. A failed run without a
   Release can be rerun; fix a released version with a new patch tag.

## Tools image provenance

`publish-bard-images.yml` pushes public SHA-tagged candidates. It attaches
build provenance only after the immutable digest passes the smoke, measurement,
Trivy, and SBOM gates. The release workflow verifies the publisher identity,
source commit and ref, and requires the candidate and release commits to have
identical image and gate inputs. It rejects pre-migration attestations because
the publisher workflow itself is one of those inputs.

Dispatch the image publisher with `dry_run=true` to rehearse against a local
image without publishing, attesting or uploading SARIF to code scanning.

## Container hardening

Three layers were adopted after a comparative evaluation of Lynis,
`docker build --check`, Trivy, Grype, Dockle, and hadolint:

- **Dockerfile lint** (`dockerfile-lint` job in `ci.yml`): hadolint
  v2.15.1 via `hadolint-action` v3.5.0 plus `docker build --check`
  (BuildKit built-in). `.hadolint.yaml` allows only docker.io and
  ghcr.io registries and waives DL3008 (exact deb pins rot when Debian
  archives drop them; the build-time smoke checks inside the RUN verify
  the installed tools work).
- **Image scan on publish** (`publish-bard-images.yml`): Trivy v0.75.0
  via `trivy-action` v0.36.0 scans the pushed digest for
  CRITICAL/HIGH fixable vulnerabilities, secrets, and misconfiguration,
  gated (`exit-code 1`), with SARIF uploaded to code scanning
  (`category: trivy-bard-tools`) and a full JSON report as an artifact.
  The action is SHA-pinned and `version:` is explicit — the March 2026
  Trivy supply-chain compromise made both non-negotiable.
- **Weekly audit** (`container-audit.yml`, Mondays 03:42 UTC): pulls the
  pinned digest from `plugins/bard/skills/bard-render/tools-image.json`,
  re-scans with a fresh vulnerability DB (new CVEs against the frozen
  image), runs the Docker CIS compliance report, runs an informational
  in-image Lynis 3.1.7 audit, aggregates `container-hardening.json`
  (artifact), and edits/creates a "Container hardening report" issue.
  The issue closes automatically when fixable HIGH/CRITICAL findings
  reach zero. The Lynis Hardening Index is recorded as a trend metric
  only — its denominator shifts with container-skipped tests, so it
  never gates.

Not adopted, with reasons: `lynis audit dockerfile` (~6 greps, frozen
since 2018, subset of hadolint, hardening index always 1);
Dockle (v0.4.15 stale; its CIS-derived checks are covered by Trivy's
`--compliance docker-cis` report); Grype (equivalent for the SBOM path,
kept as fallback); checkov (redundant third linter); `cisofy/lynis`
Docker image (does not exist — Lynis runs from a pinned git clone);
non-root USER enforcement and HEALTHCHECK enforcement (CI tools images —
deferred policy decisions).

Changelog evaluation for the adopted pins is in the introducing PR.
Suppressions: `.hadolint.yaml` waivers above; `.trivyignore` holds
time-boxed finding IDs — entries must carry an `exp:` date and a
rationale line here when added.

The pinned `debian:13-slim` base digest keeps shipping the debs it was
built with, so the Dockerfile upgrades the packages Trivy flagged at
publish (libpcre2-8-0, libssl3t64, openssl-provider-legacy) via a
targeted `apt-get install --only-upgrade` layer rather than waiving them.
It also appends `UMASK 027` to `/etc/login.defs` (Lynis AUTH-9328): the
image has no interactive users, so files created at runtime stay
group-readable only. Because the tightened umask makes Lynis write its
report and log 0640 root-owned, the audit step `chmod 644`s both files
so the runner-side grep can read the index.

The weekly audit runs Lynis with the committed
`docker/lynis-container.prf` profile, which skips tests that are
inapplicable inside a container (kernel/systemd/mounts/storage/network/
PAM/accounting are governed by runtime flags, not the image filesystem).
The profile raises the Hardening Index and reduces the suggestion list
to image-actionable items; remaining suggestions are fixed in the
Dockerfile or silenced only with a documented reason.

The `git clone --depth 1 --branch 3.1.7` pin of `CISOfy/lynis` in
`container-audit.yml` is tracked by `scripts/check_dependency_updates.py`
as a `git-clone` surface (compared against the upstream repo's highest
semver tag), so a new Lynis release surfaces in the weekly dependency
report. The checker also covers subpath `uses:` actions such as
`github/codeql-action/upload-sarif` (tracked under the owning repo's
tags), the sha256-verified downloads in `workflow-lint.yml` (the zizmor
wheel against PyPI and the actionlint tarball against `rhysd/actionlint`
releases), and the trivy `version:` inputs on the aquasecurity
`trivy-action`/`setup-trivy` pins (against `aquasecurity/trivy` releases). The Python-version surface covers every
workflow's `python-version:` inputs and quoted `"3.x"` pins, the
`.python-version` dotfile, and any `uv python install`/`uv venv
--python`/`python3.x` pins inside the Dockerfiles.

`render_score_png.py` applies the runtime-hardening flags the container
profile defers to: `--network none`, `--user uid:gid`,
`--cap-drop ALL`, `--security-opt no-new-privileges`, plus a
`--read-only` root filesystem with a `/tmp` tmpfs for the tools' scratch
space.

### CIS baseline

The Trivy CIS compliance scan reports `DS-0002` (image runs as root) and
`DS-0026` (no `HEALTHCHECK`) on every tools image. Both are waived with
`exp:` entries in `.trivyignore`: these are CI build/tool containers, not
deployed services — workflows that need a non-root UID already run the
image with `docker run --user`, and batch tooling has no health endpoint
to probe. The waivers renew or get re-fixed by Dockerfile changes when
they lapse.

## Updating the plugin

Agent Canvas caches a plugin repository per source string. Because the refspec
fetches tags only, specifying a new ref with the same source string can leave an
old `resolved_ref` in place. A workaround confirmed with 1.46.0 is to
uninstall the plugin, then add it again using a source with different casing
(for example, `github:VIBEBB/bard-agent`) or the full URL
`https://github.com/VibeBB/bard-agent.git`. Confirm that the plugin details'
`resolved_ref` matches the new tag's SHA.

Reinstalling with `force: true` can still use the old cache
(`~/.openhands/cache/extensions/bard-agent-*`), leaving `resolved_ref`
unchanged; this was confirmed with 1.46.0. The reliable procedure is
"uninstall → delete the cache directory above and its `.lock` file → install".
After installation, confirm that the installed-plugin API's `resolved_ref`
matches the intended commit.

## If sub-agents do not activate

With 1.46.0, there are cases where enabling "sub-agents" in the agent profile
still leaves `task` unavailable in the conversation (the settings API continues
to return `enable_sub_agents=false`). In that case `/bard:sing` uses its
fallback path and says so in the `実行経路:` line at the end of the response.
The fallback took approximately 34 minutes in one real-world run.

The environment verified in practice was OpenHands 1.46.0, which is separate
from the target SDK version 1.49.4. A conversation with `task_tool_set`
explicitly listed in the profile's `tools` showed the `task` path (nested
bard → bard-critic sub-agents) in its events. However, even when `task` is
available, the model sometimes handles the work in the parent conversation
(one of twelve songs in testing), so check the `/bard:sing` trailing
`実行経路:` line and the conversation events. A critic sub-agent LLM response
often takes 20–70 minutes or fails with a provider timeout; an
`llm.timeout` of at least 600 seconds is recommended.

Note: in SDK 1.49.4, `AgentSettings.create_agent` adds TaskToolSet through
`enable_sub_agents` only when the profile's `tools` is `None` (unspecified)
(source: `openhands-sdk/openhands/sdk/settings/model.py`). If `tools` is
explicitly set in the profile, `task` does not appear even when the setting is
ON. Either leave `tools` unspecified or explicitly add `task_tool_set`. Whether
1.46.0 behaves identically was not verified.

In SDK 1.51.0 (#5151), `enable_sub_agents` and `enable_switch_llm_tool` are
retired as stored fields and `tools` is the only tool control: `task` appears
exactly when the profile's effective `tools` contains `task_tool_set`. The
retired switches are still accepted as deprecated input (folded into `tools`,
removal announced for 1.56.0), and a persisted legacy `tools: []` still
migrates to the standard set — only `[]` written by a current-version payload
means a bare agent. Also, when a profile pins `tools` explicitly, `task`
offers only the sub-agents that fit the parent's tool set and refuses others
at start (#5358): `bard` needs `terminal`, `file_editor`, `grep`, `glob`,
`task_tracker` and `task_tool_set`, and `bard`'s nested delegation to
`bard-critic` (`terminal`, `grep`, `glob`) inherits the same scope. A profile
that lists `task_tool_set` but omits those tools leaves `task` present while
`bard` is not offered — the same symptom the fallback path already covers.

## Checking installation status via the API

Installation status can also be checked through the API (an
`X-Session-API-Key` is required). When `resolved_ref` matches the tag's commit
SHA, the intended version is installed.

```bash
curl -sS -H "X-Session-API-Key: $KEY" http://127.0.0.1:8000/api/plugins/installed
```

## OpenHands runtime surfaces

Runtime policy surfaces that the plugin declares but the host executes:

- `permission_mode: never_confirm` on bard and bard-critic — correct for a
  read-only creative sub-agent whose only write path is `out/bard/*` under
  the proposal contract. (For completeness: the SDK's task path never
  attaches a `security_analyzer` to the child conversation, so
  `confirm_risky` would see every action as `UNKNOWN` and auto-resume
  anyway — zero gating either way.)
- `model:` resolves through `LLMProfileStore` (`~/.openhands/profiles/`):
  `vibebb-author` for bard, `vibebb-review` for bard-critic. A missing
  profile raises `ValueError` at task spawn, so the `session_start` hook
  `hooks/scripts/ensure_llm_profiles.py` clones the conversation's
  `active_profile` into `vibebb-author.json`/`vibebb-review.json` when
  they are absent — edit those files afterwards to route the authoring
  or review lane at a different model. To fall back to the conversation
  model, set `model: inherit` locally.
- Secrets: bard declares no MCP servers; if one is added later,
  `${VAR}` / `${VAR:-default}` in `mcp_config` expands through the
  conversation `SecretRegistry` before env, and registry values reach
  bash commands that name the key.
- The `safety-rail` `pre_tool_use` hook (`hooks/scripts/safety_rail.py`)
  denies a deterministic denylist on terminal commands: root/home `rm
  -rf`, block-device writes, power commands, and the git operations the
  work contract bans. Advisory depth, not a security analyzer — it passes
  everything it does not positively recognize.
- `.openhands/memory/MEMORY.md` seeds the project-tier persistent memory
  loaded when the host enables `AgentContext(load_memory)` (canvas
  "Settings > Agent Context"). The agent maintains the index; keep the
  seed to durable facts only.
- `StuckDetector` is on by default for every conversation including task
  sub-agents; `max_iteration_per_run` remains the repo-side bound.

## Launcher-side verification

A tag installation still uses `github:VibeBB/bard-agent`. When a render is
requested, the plugin reads its installed version and downloads the image
manifest and signature bundle from that exact Release. Run
`render_score_png.py --prewarm` online with a GitHub CLI that supports
`gh attestation trusted-root` and `gh attestation verify --custom-trusted-root`.
GitHub login is not required. Once the pinned image and verified metadata
are cached locally, the renderer can reverify the metadata and run offline.
The verifier checks the repository, release workflow, tag and commit before
Docker uses the digest.

Default-branch installs and exact detached version checkouts can use the
checked-in lock while no public Release exists. Installed copies also retain
lock fallback for legacy versions that predate the verifier. Published versions
with a verifier require both assets; partial or invalid metadata fails closed.
In an exact detached version checkout, the signed commit must also match HEAD.
Neither path resolves a mutable `:latest` tag.

After publication, the separate protected promotion job verifies the published
metadata and moves `:latest` only if this tag is still GitHub's latest Release.
If verification or promotion fails, rerun the failed job and approve its
`production` deployment if prompted. Do not rerun successful publication:
it refuses to modify the existing Release. With a recent `gh` and a local
checkout of the published tag, you can also run the same verifier without
changing GitHub or GHCR:

```bash
PYTHONPATH=plugins/bard/skills/bard-render/scripts python3 - <<'PY'
import subprocess
from pathlib import Path

from bard_release_image import IMAGE, resolve

metadata = resolve(Path("plugins/bard/.plugin/plugin.json"))
commit = subprocess.check_output(
    ["git", "rev-parse", "HEAD"], encoding="utf-8"
).strip()
if metadata.commit != commit:
    raise SystemExit("published metadata does not match the checked-out tag")
print(f"{IMAGE}@{metadata.digest}")
PY
```

Compare the printed digest with the candidate recorded by the release job.
If verification still fails or the digest differs, leave that Release
untouched and publish a fix on a new version tag.

Development checkouts retain the `tools-image.json` lock and
`BARD_VERIFY_ATTESTATION=auto|require|off` for its OCI provenance. That
setting does not disable verification of installed release metadata.
`BARD_TOOLS_IMAGE` remains an explicit developer override.
`render_score_png.py --prewarm` verifies the selected pin before pulling.

## Local verification

pytest selects subsets directly for a faster local check — `-k <expr>`, a
test path, or `-n 0` to disable the default `-n auto` workers:

```bash
uv run pytest -q tests/test_render_score_png.py
uv run pytest -q -k abc
uv run pytest -q -n 0
```

Run the full `uv run pytest -q` before submitting.

## CI runner network auditing

CI and image-publishing jobs use `step-security/harden-runner` in audit-only mode. It observes network egress without blocking requests; per-run insights are available in the GitHub Actions job summary.

SPDX generation prefers the GHCR registry source, writes temporary data under
the runner's temporary directory, and disables file metadata. The publisher
removes file entries and relationships involving files to produce the
package-level SPDX-2.3 SBOM. A guard reports disk space and the attested SBOM
size after transformation and fails above 16 MiB; the full Syft SBOM is
uploaded as a 90-day workflow-run artifact.

## Repository settings

Two repository settings must be managed manually in the GitHub UI; the
workflows assume these values:

- **Code scanning > CodeQL analysis**: keep GitHub *default setup*
  enabled. A repo-managed `codeql.yml` cannot coexist with it — code
  scanning rejects the advanced configuration's SARIF upload outright
  ("cannot be processed when the default setup is enabled", observed on
  PR #110) — so the versioned-file adoption waits on disabling default
  setup first (Settings → Advanced Security → CodeQL analysis → stop
  using default setup).
- **Dependency graph**: keep enabled; `dependency-review.yml` fails with
  "not supported on this repository" when it is off.

## Python canary promotion policy

The `3.15` canary leg in `ci.yml` is advisory: step-level
`continue-on-error` converts its failure into a `::warning::` signal so a
forward-incompatible interpreter never blocks the gate chain. Promote it
to a required matrix leg only when all of these hold:

1. The interpreter is a stable release — release candidates and earlier
   pre-releases stay advisory.
2. Every required dependency publishes wheels carrying the new ABI tag.
   The blockers seen so far are `cadquery-ocp-novtk` (no `cp315` wheels)
   and PyO3-based transitive pins such as `fastuuid` via the OpenHands
   SDK. The leg detects the landing itself: it goes green once wheels
   exist.
3. Three consecutive green runs on main — weekly or push-triggered runs
   with no canary `::warning::` in their logs.

Promotion moves `3.15` into the required version list and drops the
`continue-on-error`/`::warning::` reporting step; record the adoption in
`docs/dependency-updates.md` where that file exists, otherwise in this
section. A regression after promotion is handled like any main CI
failure — the leg does not silently revert to advisory.

## Settings-level posture (recorded decisions)

The following live in repository Settings rather than code; they are
intentional for the solo-maintainer bot-merge workflow and are recorded
here so audits do not re-flag them:

- Require CODEOWNERS review for Actions changes. Configure the `production`
  Environment with a required reviewer, administrator bypass disabled, and
  only the custom `v*` tag deployment policy.
- The Dependency graph must stay enabled for `dependency-review.yml` to
  evaluate pull requests.

## Dependency update decisions

### 2026-11-14 sweep

sdk/tools `==1.59.0` -> `==1.62.0`, ruff `0.17.3` -> `0.17.5`, uv `==0.13.6` -> `==0.13.8`, trivy `v0.76.1` -> `v0.76.2`, codeql-action v4.39.1 -> v4.39.3, harden-runner v2.22.3 -> v2.22.4, docker/login-action v4.7.0 -> v4.8.0, zizmor `1.31.1` -> `1.32.0`; `pydantic` floated to 2.14.3 in the lock. Full changelog review: [SDK v1.62.0 feature evaluation](research/sdk-v1.62.0-feature-evaluation.md). SDK 1.61.0 `${PLUGIN_ROOT}` resolution adopted in hooks and agent frontmatter. Deferrals unchanged (Python 3.15 default); bard carries no mcp pin so the mcp 2.x migration does not apply.

### 2026-10-29 sweep

sdk/tools `==1.55.1` -> `==1.59.0`, pytest `9.1.1` -> `9.2.0`, ruff `0.17.1` -> `0.17.3` (lock), uv `==0.13.1` -> `==0.13.6`, trivy `v0.76.0` -> `v0.76.1`, codeql-action v4.39.0 -> v4.39.1, harden-runner v2.22.1 -> v2.22.3, setup-uv v10.3.0 -> v10.3.3, docker/login-action v4.6.0 -> v4.7.0. Full changelog review: [SDK v1.59.0 feature evaluation](research/sdk-v1.59.0-feature-evaluation.md). `debian:13-slim` digest re-pinned upstream in the merged dependabot lock PR. Deferrals unchanged (mcp 2.x, Python 3.15 default).

### 2026-10-18 sweep

sdk/tools `==1.54.0` -> `==1.55.1`, ruff `==0.17.0` -> `==0.17.1`, uv `==0.13.0` -> `==0.13.1`, zizmor `1.30.1` -> `1.31.1`, trivy `v0.75.0` -> `v0.76.0`, codeql-action v4.38.3 -> v4.39.0. Full changelog review: [SDK v1.55.1 feature evaluation](research/sdk-v1.55.1-feature-evaluation.md). Deferrals unchanged (mcp 2.x, Python 3.15 default); reasons refreshed to cite SDK 1.55.1.


- 2026-11-21: Dependency sweep. sdk/tools `==1.62.0` -> `==1.63.1`, uv `==0.13.8`
  -> `==0.13.9`, harden-runner v2.23.0, setup-uv v10.4.0, codeql-action
  v4.39.4, dependency-review-action v5.0.1, scorecard-action v2.6.0.
  Full changelog review:
  [SDK v1.63.1 feature evaluation](research/sdk-v1.63.1-feature-evaluation.md).

## Dependency update sweep procedure

When sweeping dependencies to latest releases:

1. Refresh `EXPECTED` hashes from the repo's actual canonical files
   (`sha256sum`); never copy a value from another repo.
2. Regenerate every lockfile (`uv.lock` plus language-specific locks such
   as `runtime/package-lock.json` where present).
3. Grep the whole repo for the previous version literals to catch a
   second hardcoded copy outside the checker's covered files.
4. Verify heavyweight pins end-to-end (download the artifact and run it);
   "latest" is not always adoptable.
5. Newly fixable Debian CVEs can land between PR CI and the publish
   gate; done means post-merge publish and CI runs are green, not just
   the PR checks.

- 2026-10-29: Added a `pull_request` dry-run rehearsal to
  `publish-bard-images.yml` and `scripts/trivy_gate_triage.py` (same
  semantics as the sibling repos).
- 2026-10-29: Added `scripts/lint_workflows_local.sh`, which runs
  the same pinned actionlint + zizmor checks as workflow-lint.yml locally
  before pushing workflow edits.

- 2026-11-29: Dependency sweep. sdk/tools `==1.63.1` -> `==1.64.1`, uv `==0.13.9`
  -> `==0.13.10`, zizmor `1.32.0` -> `1.33.1`, codeql-action v4.39.5,
  anchore/sbom-action v0.24.4 where used. Repo-specific updates: ruff 0.17.5 -> 0.17.6.
  Full changelog review:
  [SDK v1.64.1 feature evaluation](research/sdk-v1.64.1-feature-evaluation.md).

- 2026-11-30: Dependency sweep. sdk/tools `==1.64.1` -> `==1.65.0`;
  Python lockfiles regenerated with current compatible transitive versions.
  Full changelog review:
  [SDK v1.65.0 feature evaluation](research/sdk-v1.65.0-feature-evaluation.md).

- 2026-12-10: Dependency sweep. sdk/tools `==1.66.0` -> `==1.67.0`,
  codeql-action v4.39.5 -> v4.39.6; Python lockfiles regenerated without a
  broad transitive upgrade.
  Full changelog review:
  [SDK v1.67.0 feature evaluation](research/sdk-v1.67.0-feature-evaluation.md).

- 2026-12-26: Dependency sweep. mcp `2.3.0` -> `2.4.1`, harden-runner `v2.24.0` -> `v2.24.1`, and Python lockfiles were regenerated with uv 0.14.0, including checker-visible transitive maintenance updates. Heavyweight external artifacts were downloaded and hash-verified before pinning. The dependency checker reports zero non-deferred outdated rows after the sweep. Full changelog review: [dependency sweep 2026-12-26](research/dependency-sweep-2026-12-26.md).
  Repo-specific updates: no repository-specific toolchain update.

- 2026-12-18: Dependency sweep. sdk/tools `==1.67.0` -> `==1.73.1`,
  uv `==0.13.13` -> `==0.14.0`, pytest-xdist `3.8.0` -> `3.9.0`,
  ruff `0.17.6` -> `0.17.8`, and codeql-action v4.39.6 -> v4.39.7.
  Python lockfiles were regenerated with uv 0.14.0, including checker-visible
  transitive maintenance updates.
  The dependency checkers now parse uv dry-run update lines from stderr as well
  as stdout because uv 0.14.0 emits those lines on stderr; this keeps the
  transitive-drift surface exhaustive.
  Full shared changelog review:
  [SDK v1.73.1 feature evaluation](research/sdk-v1.73.1-feature-evaluation.md).
  No repo-specific external tool pin changed in this sweep.

2026-12-18 publish-cache hardening: the tools-image publish build now passes a
per-run `SECURITY_UPDATE_CACHE_BUSTER` build argument and the Dockerfile uses it
in the final apt security-refresh layer. This preserves cache reuse for heavy
toolchain/dependency layers while preventing a stale cached apt layer from
hiding security fixes that were published after the pinned base digest. Local
builds keep the deterministic `local` default.
