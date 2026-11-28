# bard-tools image

`bard-tools.Dockerfile` packages the score-render toolchain — `abcm2ps`,
`abcmidi`, `rsvg-convert`, and `fonts-ipafont` — as the single execution
environment for `score.png`. The image is published to
`ghcr.io/vibebb/bard-tools` and consumed by
`plugins/bard/skills/bard-render/scripts/render_score_png.py`: the script
pulls the digest-pinned image authenticated by the installed version's
Release metadata, or recorded for development in
[`plugins/bard/skills/bard-render/tools-image.json`](../plugins/bard/skills/bard-render/tools-image.json)
and runs the render pipeline inside the container with `--network none` and
a read-only root filesystem. The song directory is the only bind mount. The
host needs Docker and, for installed releases, GitHub CLI to verify the
metadata signature. Host installs of `abcm2ps`/`rsvg-convert` are never consulted.

## Publishing

`.github/workflows/publish-bard-images.yml` builds and pushes
`ghcr.io/<owner>/bard-tools:<sha>-tools` candidates and attests provenance
only after the published digest passes the gates. It does not open lock PRs
or promote stable tags. The approved tag release promotes the verified
digest and publishes its signed per-version metadata.

To republish after a Dockerfile or workflow change, merge the change to
`main` (the push trigger publishes automatically) or dispatch the workflow
manually.
