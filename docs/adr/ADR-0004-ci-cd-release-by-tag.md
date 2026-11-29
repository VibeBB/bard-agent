# ADR-0004: CI/CD and tag-based releases

> Status: Accepted
> Date: 2026-09-20

## Current release procedure

The original workflow-dispatch decision below is historical. Maintainers
now update the version files in a PR and push a new stable `vX.Y.Z` tag
from `main` history. The workflow validates the tag and the gated tools
image candidate. After `production` approval, it verifies the signed
image metadata and publishes the ZIPs and metadata to a new Release.
The workflow never creates tags or edits existing Releases. See
[operations](../operations.md) for the current procedure.

## Original context and decision

Bard needed an installation and release procedure. The plugin under
`plugins/bard` could be installed directly from a Git tag without a separate
PyPI or Docker distribution. The original install reference was
`github:VibeBB/bard-agent/plugins/bard#v<version>`.

Originally, maintainers started a release with `workflow_dispatch` on
`main`. The `check-version` job required the input version to match
`pyproject.toml` and `plugins/bard/.plugin/plugin.json`, and rejected existing
tags. A successful run created the tag and a Release with plugin and score
sample ZIPs; a failed version check created neither.

The original CI design also:

- Reused the `verify` job via `workflow_call` for PRs, pushes, and release
  checks. The independent check used abcm2ps and abc2midi and made skipping
  an error with `BARD_REQUIRE_ABCM2PS=1`. ADR-0007 later moved score PNG
  rendering to SVG and rsvg-convert.
- Tested plugin loading through the SDK in the `sdk-check` dependency group.
  At the time that group pinned `openhands-sdk==1.49.4`; the SDK was a CI-only
  dependency.
- Pinned GitHub Actions to full commit SHAs. Required zizmor ran on every
  pull request, weekly, and on pushes changing `.github/**`. Dependabot
  monitored GitHub Actions and Docker weekly with a seven-day cooldown.
