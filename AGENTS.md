# Agent Work Contract

> Target: OpenHands Software Agent SDK v1.64.1, Python 3.12+

This document is the working contract for implementation, validation, and
documentation in this repository. The README is the product overview,
`docs/` contains specifications and operating policy, and `docs/adr/`
contains architectural decisions.
README (English first, followed by a Japanese section), docs, issues, PRs, commit messages, code comments, and identifiers are written in English. Existing Japanese documents under docs/ may stay Japanese until they are revised.

## Purpose

bard is a minstrel agent that writes songs about work in an OpenHands
workspace, conversations with the user, and conversations with other agents.
It is distributed as an OpenHands plugin (`plugins/bard`), and the parent
agent invokes it with the `task` tool (`subagent_type: bard`).

## Layout

```text
plugins/bard/
├── .plugin/plugin.json
├── agents/
│   ├── bard.md               # Minstrel that writes songs (task sub-agent)
│   ├── bard-critic.md        # Critic (no pass/fail authority)
│   ├── bard-blind-review.md  # Blind second vision review of score.png (VRP v2)
│   └── bard-cue.md           # Product sound cues (earcons) for ux-creator / firmware
├── commands/                 # sing.md, cue.md, inbox.md (/bard:inbox — SLP v2 liaison),
│                             # doctor.md (/bard:doctor — install probe)
├── hooks/                    # session_start doctor + require-records, pre_tool_use
│                             # song-artifact guard + safety rail, post_tool_use vision
│                             # records, stop hook require-records + render status
│                             # (stdlib only); records-policy.json holds the VRP policy
├── scripts/                  # bard_cli.py (record + ux-* CLI), bard_records.py (VRP
│                             # writers), bard_liaison.py (SLP v2 mirror) — stdlib only
├── skills/
│   ├── bard-songcraft/       # Songwriting theory decision tables, modes, and copyright contract
│   ├── bard-cuecraft/        # Product sound cue purposes, device ranges, originality rules
│   ├── bard-render/          # Proposal JSON validation and ABC/MIDI/MML/lyrics/provenance rendering,
│   │                         # plus cue-set rendering (render_cues.py) (stdlib only)
│   ├── bard-proposal-rules/  # Path-triggered rule on *.proposal.json (contract + originality reminders)
│   └── bard-out-rules/       # Path-triggered rule on out/, songs/, cues/ (read-only generated artifacts)
docs/                         # Index (README.md), architecture/workflow/agents/skills/
                              # commands/mcp/hooks/contracts/records-and-vision/
                              # sister-cooperation/performance-and-limits/development/
                              # improvement-notes, contracts, ADRs, research
docker/                       # bard-tools image (abcm2ps + rsvg-convert + IPA font), the
                              # render_score_png.py execution environment; see docker/README.md
scripts/                      # Release and image-lock helper scripts (stdlib Python / bash)
tests/                        # Plugin-asset consistency checks
```

## Invariants

- The proposal JSON (`docs/song-proposal-contract.md`) is the sole source of
  truth for a song. ABC, MIDI, and MML are derived deterministically from it.
  The same proposal produces byte-identical outputs.
- bard, the critic, and Skills do not judge whether work (code, design, or a
  PR) passes or fails. A song is an observation and must not feed judgments
  back into the work it describes. The critic returns observations only and
  does not rewrite the proposal.
- The validator judges proposal text only. Contract violations, parse failures,
  and read-back mismatches fail closed; partial output is not written.
- `bard-render` scripts use only the Python standard library. Do not couple
  imports to music libraries or import GPL/AGPL code. External tools such as
  FluidSynth and LilyPond are not adopted at this time.
- Quoting or adapting lyrics or melodies from existing songs, naming real
  artists as imitation targets, and mocking real people are prohibited. The
  proposal is rendered only when every `originality` declaration is `true`.
- Text-reading and text-writing paths must specify `encoding="utf-8"`.
- Never put API keys, tokens, or secrets in logs, inputs, or commits.
- Version expectations and pins in source code must derive from files
  the dependency-update checker covers (pyproject pins, lockfiles,
  Dockerfiles, workflow pins); do not hardcode a second copy.
- Files containing externally sourced code must retain the original license
  notices and attribution. Do not add unrelated third-party copyright notices
  to original files.

## Plugin boundary

- Do not build custom tool, event, history, or executor infrastructure;
  delegate to the OpenHands SDK.
- Invoke sub-agents only with `task` (`TaskToolSet`). Do not use `delegate` or
  `workflow` (ADR-0001).
- A task sub-agent does not receive the parent's conversation history. The
  parent summarizes the subject in `context.md`, and bard reads the workspace
  (git log and files) itself (ADR-0001).
- The `stop` hook runs `require-records` first (VRP: bounded refusal while the
  session owes decision/impression/vision-review records; canonical shared
  hook), then `report-song-status` — advisory (`decision: allow`), reporting each
  `songs/*/song.proposal.json` render status plus any `score.png` /
  `song.contour.png` / `cues.timeline.png` lacking a sha-bound VRP vision
  review and cue sets lacking valid `cues.provenance.json`; unreadable
  proposal or provenance JSON fails closed. The `pre_tool_use` guard rejects writes to
  render projections (`song.abc`, `song.mid`, `song.mml`, `song.md`,
  `song.provenance.json`, `song.lint.json`, `score.png`, `song.contour.*`,
  `cues.*`), liaison responses (`*.ux-response.json`) and the VRP logs under
  `observations/bard/`; the `post_tool_use` hooks record
  vision calls and image observations to `observations/bard/*.jsonl`.
  The `session_start` `bard-doctor` hook is advisory too: it resolves the
  plugin root, checks the render prerequisites and plugin layout, and reports findings
  as context — it never blocks the session. Sub-agents do not inherit
  plugin hooks, so `agents/bard.md` and
  `agents/bard-critic.md` declare the guard (and bard the vision record) in
  their frontmatter.
- AgentDefinitions do not declare `skills:`; reference SKILL.md paths from the
  prompt. Resolve the plugin root in this order:
  `$BARD_PLUGIN_ROOT`,
  `$OPENHANDS_PROJECT_DIR/plugins/bard`,
  `$HOME/.agents/plugins/bard`,
  `$HOME/.openhands/plugins/installed/bard`,
  `$HOME/plugins/installed/bard`,
  `$OH_PERSISTENCE_DIR/plugins/installed/bard`.
- Shared hooks are canonical across the family; change all 9 copies together
  and update `EXPECTED` in `scripts/check_shared_hooks.py`.
  `intake_attachments.py` and `record_*` hooks are intentionally repo-specific.
- Skills use `triggers:` (`KeywordTrigger`). A `paths:` glob list makes a
  skill a path-triggered rule instead (deterministic injection when a matching
  file is touched); the two mechanisms are exclusive — keyword skills stay
  model-invocable, rules live in their own `skills/` entries.
- Development checkouts can use `plugins/bard/skills/bard-render/tools-image.json`.
  Installed copies use the public Release metadata for their exact plugin
  version. The renderer verifies the attestation before using the digest.

## Verification

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest -q
```

For Markdown-only changes, `git diff --check` and a relative-link check are
sufficient. Contributor setup and pull-request guidance are also documented
in [CONTRIBUTING.md](CONTRIBUTING.md).

The validator must include negative tests that deliberately break the judged
input and confirm that the broken proposal is rejected.

## CI/CD

- `.github/workflows/ci.yml` runs on pushes to main, pull requests, manual
  runs, and reusable calls. It verifies Python, checks the development lock,
  and checks plugin loading. Release policy changes run ShellCheck and
  the policy tests.
- `.github/workflows/release.yml` runs on human-created stable version tags.
  It resolves a gated image for the tagged commit or an ancestor with
  unchanged image and gate inputs, verifies the remote plugin install, and
  renders samples with that digest. The approved `production` publish job
  signs the image metadata and ZIPs before publishing the versioned image
  and Release. A separate protected job re-verifies the Release before
  promoting `:latest`.
- `.github/workflows/publish-bard-images.yml` builds SHA-tagged candidates.
  It attaches build provenance only after the digest passes the smoke,
  measurement, Trivy and SBOM gates. It never promotes stable image tags
  or opens digest-lock pull requests. Pull requests and `dry_run` runs rehearse
  the gates without pushing or attesting.
- `.github/workflows/locked-image-check.yml` verifies the development lock
  and renders the shipped score example.

- `.github/workflows/check-dependency-updates.yml` runs
  `scripts/check_dependency_updates.py` weekly and on `workflow_dispatch`,
  aggregating update candidates (PyPI direct/lock drift, uv pin, Python
  minor, GitHub Actions `uses:` pins including subpath actions, uvx tool
  pins, sha256-verified direct downloads in workflows such as the zizmor
  wheel and the actionlint tarball, `version:` tool inputs on pinned
  actions such as the aquasecurity trivy scans, Docker ARGs and base
  image, and `git clone --branch` pins inside workflows such as the pinned
  Lynis checkout in `container-audit.yml`) into the "Dependency update
  check report" Issue labeled
  `dependency-updates`; fetch failures are reported as unknown and keep the
  issue open until both outdated and unknown counts reach zero.
  Deferrals with reasons and re-check deadlines live in
  `scripts/dependency_update_deferrals.json`. When adding, removing, or
  moving a dependency, adding a new version ARG to a Dockerfile, or starting
  to use a new external source (other than PyPI, a different Git repository,
  apt/PPA, etc.), update the target definitions in
  `scripts/check_dependency_updates.py` and its tests in the same change, and
  run `uv run python scripts/check_dependency_updates.py` locally to confirm
  nothing is missing.
  When bumping a dependency to a newer version, review the complete
  changelog of every updated component (all releases between the pinned
  and target versions), evaluate each new feature or behavior change for
  use in this repository, adopt the useful ones in the same change, and
  record the evaluation — including reasons for non-adoption — in the PR
  or under `docs/research/`.
- `.github/workflows/main-ci-failure-issue.yml` watches completed main
  runs of CI, Container hardening audit, Dependency
  update check, Locked image check, PR branch cleanup, Publish bard images,
  Release, Scorecard, and Workflow lint (`workflow_run`), and files or
  closes a `ci-main-failure` tracking issue on failure/success; queued
  reports are keyed per triggering run so completions are not evicted.
- `.github/workflows/workflow-lint.yml` runs actionlint (structural YAML
  checks) and zizmor on every pull request, on pushes to main that touch
  `.github/**`, on
  `workflow_dispatch`, and weekly, and uploads the results to code scanning as SARIF.
  `zizmor` is a required status check, so the pull-request trigger must
  not be path-filtered. Zizmor runs from a sha256-verified wheel with
  `GH_TOKEN` online audits, `--offline` on `bot/update-image-digests-*`
  branches, and gates on the recorded SARIF results.
- CodeQL analysis is repo-managed via `.github/workflows/codeql.yml`
  (codeql-action v4, pinned).
- `.github/workflows/cache-sweep.yml` deletes stale actions caches
  monthly: `trivy-db-*` keys outside the current ISO week, `cache-trivy-*`
  daily keys older than two days, and the unbounded buildx gha
  `buildkit-blob-*`/`index-buildkit-*` entries — keeping the repo under
  the 10 GB LRU-eviction cliff.
- `.github/workflows/container-audit.yml` scans the pinned image weekly:
  Trivy SARIF to code scanning plus a full JSON report, a Docker CIS
  compliance scan that retries once on an empty result set and fails
  loudly when it still produces no results, an
  informational Lynis audit (procps/iproute2 installed so process and
  network tests run; the 3.1.7 checkout is detached onto its pinned
  commit), and a hardening report issue with a week-over-week vulnerability
  delta plus failed-CIS-check and top-fixable-CVE tables; duplicate open
  report issues are closed so the canonical one keeps updating.
- Every `uses:` entry is pinned to a 40-character SHA with a `# vX.Y.Z`
  comment. Checkout uses `persist-credentials: false`, and every job has a
  `timeout-minutes` setting.
- `dependabot.yml` groups GitHub Actions updates and monitors them weekly with
  a seven-day cooldown; Dockerfile updates are also monitored weekly with a
  seven-day cooldown under `/docker`. The uv ecosystem is intentionally
  excluded (Dependabot's bundled uv cannot satisfy `[tool.uv] required-version`),
  so Python dependency updates stay covered by the weekly
  check-dependency-updates.yml report.

SPDX SBOM generation prefers registry pulls, uses runner temporary storage,
and disables file metadata. The attested SBOM is package-level SPDX 2.3;
file entries and relationships involving files are omitted to stay below
16 MiB. The full Syft SBOM is attached to the workflow run as a 90-day
artifact.

## Git

Write commit messages in English. Do not use `git add .`, amend commits,
`--no-verify`, force push, direct pushes to main, `reset --hard`, `clean -fd`,
`checkout -- file`, or `stash drop`. Do not commit generated `out/` files,
secrets, or environment files. Use `git mv` when renaming files.

Shared workflows are canonical across the family; change all 11 copies together and update `EXPECTED` in `scripts/check_shared_workflows.py`.
