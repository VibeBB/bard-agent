---
name: bard-render
description: Validate a bard_song_proposal JSON and render it deterministically to ABC notation, a Standard MIDI File, bard-mml text, a Markdown song sheet and a provenance record with a standard-library-only Python script. Use after writing a song proposal, or to check why a proposal was rejected.
version: 1.2.2
license: BSD-3-Clause
triggers:
  - render song
  - song.proposal.json
  - abc notation
  - midi
  - mml
  - bard-render
  - 歌を描画
  - ABC譜
---

# Bard render

`scripts/render_song.py` is the only writer of song artifacts. It reads one proposal, validates
it against `docs/song-proposal-contract.md` (schema 0.3; 0.2 still accepted), renders every
output in memory, reads each output back and compares it with the proposal, and only then
writes files. Any failure writes nothing and exits non-zero with every reason listed.
Python 3.12+, standard library only.

## Contract in one page

Start from a complete valid example and edit it: `examples/minimal.en.json` (English,
verse-chorus) or `examples/minimal.ja.json` (Japanese with `reading`, strophic
`melody_from`). Both render in CI. You do not need to read `render_song.py`.

```json
{
  "artifact_kind": "bard_song_proposal", "schema_version": "0.3",
  "title": "1..80 chars", "mode": "chronicle|praise|lament|satire|inspire|lore",
  "language": "ja|en",
  "sources": [{"kind": "conversation_summary|agent_message|git_log|file|user_request", "ref": "path or range"}],
  "rationale": "1..2000 chars; quote lyrics only verbatim",
  "originality": {"original_lyrics": true, "original_melody": true,
                  "no_named_artist_imitation": true, "no_real_person_ridicule": true},
  "key": {"tonic": "D", "mode": "major|minor|dorian|mixolydian"},
  "meter": "4/4|3/4|6/8", "bpm": 96,
  "instruments": {"melody": 74, "accompaniment": 24},
  "vocal_range": {"low": "c4", "high": "e5"},
  "sections": [
    {"name": "verse 1", "kind": "verse", "chords": ["Dm", "C", "Am Dm", "Dm"],
     "lines": [{"text": "...", "reading": "kana, ja only", "units": ["..."],
                "notes": [{"pitch": "d4", "beats": 0.5}]}]},
    {"name": "verse 2", "kind": "verse", "melody_from": "verse 1",
     "lines": [{"text": "...", "units": ["..."]}]}
  ]
}
```

- One note per unit; `-` unit ⇔ `r` pitch; `~` unit = melisma on the previous syllable, same or
  adjacent pitch. `beats` ∈ `0.25 0.5 0.75 1 1.5 2 3 4`; a section's notes sum to
  `bars × beats-per-bar` (`6/8` = 3 beats per bar).
- Section `name` `[A-Za-z0-9 _-]{1,32}`, unique; its first word (`intro verse chorus refrain
  bridge outro`) must agree with `kind` (`refrain` → `chorus`). `intro`/`outro` may have
  `lines: []` (instrumental).
- `melody_from: "<earlier section name>"` copies that section's `chords` and every line's
  `notes`; the copying section omits `chords` and `notes`, and must have the same number of
  lines, the same unit count per line, and `-` rests in the same positions. The source may
  not itself use `melody_from`.
- Mechanical melody rules: all pitches in `vocal_range` and in the scale; the note starting
  beat 1 of each bar is a tone of that bar's first chord; leaps ≤ 12 semitones; last sung note
  is degree 1/3/5 of the tonic; last chord root is the tonic; 16+ sung notes, 4+ lyric lines;
  a line of 4+ notes uses ≥ 2 different `beats` values.
- Lyric checks: `en` units joined == `text` minus spaces/punctuation (case-insensitive);
  `ja` units joined == `reading` if present else `text`; `reading` is kana only and `ja` only.

## Run

```bash
python3 "<bard plugin root>/skills/bard-render/scripts/render_song.py" \
    --proposal <out dir>/song.proposal.json --out-dir <out dir>
```

Options:

| Flag | Meaning |
| --- | --- |
| `--proposal PATH` | proposal JSON (required) |
| `--out-dir DIR` | output directory, created if missing (required) |
| `--check` | validate and render in memory, write nothing |
| `--json` | print the result as one JSON object instead of text |

Exit codes: `0` rendered (or `--check` passed), `2` proposal rejected (validation or read-back),
`3` I/O error. On success it prints the written paths and their sha256; on rejection it prints
one `reason` per line as `<path in proposal>: <message>`, e.g.
`sections[0].lines[1].notes[3]: downbeat pitch a4 is not a chord tone of C`.

## Outputs

| File | Content |
| --- | --- |
| `song.abc` | ABC 2.1, `L:1/8`, chords as `"Dm"`, lyrics in `w:` lines |
| `song.mid` | SMF format 1, 480 ticks/beat; track 1 melody, track 2 block chords |
| `song.mml` | `bard-mml 0.1`: `;` header lines, `@melody` and `@chord1..@chordN` monophonic voices (N = max chord tones, at least 3) |
| `song.md` | Markdown song sheet for the Agent Canvas preview: lyric lines with hard breaks, one `Chords: | ... |` line per section, full ABC in a fence, rationale, sources |
| `song.provenance.json` | `artifact_kind: bard_song_provenance`, `authority: none`, sha256 of proposal, script and every output, copy of `sources` and `originality`, `license: BSD-3-Clause` |

Outputs are byte-for-byte deterministic for the same proposal, except the `generated_at`
timestamp in the provenance record.
Its `script_sha256` is the SHA-256 of the raw bytes of `render_song.py`, `song_model.py`, `song_validate.py`, `song_render.py`, and `song_readback.py`, fed sequentially in that fixed order.

## Score.png visual review (required when renderable)

`scripts/render_score_png.py` turns `song.abc` into `score.png` through `abcm2ps`
(`-g`, SVG output) + `rsvg-convert`. It is not a
deterministic render output: it is post-render advisory material for human and
vision review, and is never part of the provenance output set.

The pipeline always runs inside a digest-pinned `bard-tools` image. Installed
plugins verify image metadata for their exact Release using GitHub CLI;
development checkouts use `tools-image.json` or `BARD_TOOLS_IMAGE`. The image bundles the
exact tool versions and the IPA font. The script pulls the image and runs
`docker run` with `--network none`, `--cap-drop ALL`,
`--security-opt no-new-privileges`, a read-only root filesystem, and the ABC
directory mounted read-only; the result JSON reports the `image` ref. Missing
tools or missing or invalid Release metadata prevent rendering.

```bash
python3 "<bard plugin root>/skills/bard-render/scripts/render_score_png.py" \
    --abc <out dir>/song.abc --json
```

Exit codes: `0` rendered; `3` I/O error; `4` docker not on PATH or no usable
pinned image (skip — not an error for the song); `5` a tool
failed. `bard` stage 8 consumes
this: a vision-capable model inspects `score.png` via `file_editor view` and
writes the review to `score-review.json` (`authority: none`, shared
`vision_review` record contract — see ADR-0010). The review is **required,
never optional**: whenever `score.png` rendered and the model is
vision-capable, `score-review.json` must exist with `status: "ok"`, a typed
`detail` block, and a `summary` impression of at least 240 characters across
two or more sentences. Validate it fail-closed before finishing:

```bash
python3 "<bard plugin root>/skills/bard-render/scripts/validate_score_review.py" \
    <out dir>/score-review.json
```

The SVG stage emits every character as a UTF-8 `<text>` element, so no text is
dropped at render time. Non-Latin scripts such as Japanese need a covering font
installed (e.g. fonts-ipafont); without one the rasterizer draws fallback boxes
instead of removing the text, so missing coverage is visible in the image rather
than silent (ADR-0007).

## Optional: song.lint.json advisory lint

`scripts/lint_score.py` writes `song.lint.json` (`artifact_kind: score_lint`,
`authority: none`). It parses the emitted `song.mid` for residual
melody/accompaniment clashes (minor-9th / major-7th pitch-class offsets) and
lists the deterministic re-voicing substitutions and voice drops the renderer
applied per chord event. It is a review aid only — never a gate; `verdict:
fail` means the lint itself could not run, not that the proposal is bad.

```bash
python3 "<bard plugin root>/skills/bard-render/scripts/lint_score.py" \
    --proposal <out dir>/song.proposal.json \
    --mid <out dir>/song.mid --out <out dir>/song.lint.json
```

Exit codes: `0` lint ran (warnings are advisory); `1` the lint could not run.
`--mid` may be omitted — `song.mid` next to the proposal is used when present,
otherwise the MIDI is re-rendered in memory.

## Fixing a rejected proposal

Read every reason before editing; fix the proposal JSON, not the outputs. The common ones:

| Reason | Fix |
| --- | --- |
| `units do not match text` / `units do not match reading` | re-split the line; `en` drops spaces and `,.;:!?'"()-—`, `ja` drops spaces and `、。！？「」・…—`; a `~` or `-` unit is skipped. With a kana `reading`, `ja` units join to the reading and `text` may carry kanji |
| `reading is only for ja` / `reading must be kana` | drop `reading` on `en`; write `ja` readings in kana only |
| `line needs at least two different note lengths` | vary the rhythm: mix `beats` values, end the line on a long note or a rest |
| `notes count != units count` | one note per unit; a rest note (`r`) needs a `-` unit |
| `section beats N != bars*beats M` | add or trim notes, or change the number of chords (bars) |
| `downbeat pitch X is not a chord tone of Y` | move the note or change the bar's chord |
| `pitch X not in scale` / `outside vocal range` | choose a scale tone inside `vocal_range` |
| `chord root X not in scale` | pick a diatonic chord (see `../bard-songcraft/SKILL.md` §3) |
| `final chord root != tonic` / `final pitch not degree 1/3/5` | end on the tonic chord and a chord tone |
| `originality.* must be true` | only set the flags after re-checking the song; do not set them to pass |
| `name "…" implies kind …` | section names starting `intro`/`verse`/`chorus`/`refrain`/`bridge`/`outro` must use the matching `kind` (`refrain` → `chorus`) |
| `quoted lyric "…" does not appear` | a lyric quoted in `rationale` after `refrain`/`chorus`/`verse`/`サビ`/`リフレイン` must match the final `text`/`title`; fix the quote after revising lyrics |
| `melody_from references unknown/later section` | point at a section that appears earlier in `sections` |
| `melody_from source uses melody_from` | copy from the section that holds the notes, not from another copy |
| `melody_from section must omit chords/notes` | remove `chords` from the section and `notes` from its lines |
| `line count N != source M` / `units count N != source M` / `rest positions differ` | rewrite the copying line to the source line's unit count and rest placement, or change the source |
| `schema_version must be 0.2 or 0.3` / `melody_from requires schema_version 0.3` | write `"schema_version": "0.3"` |

The renderer judges the proposal text only. Whether the song is good, and whether the work it
sings about succeeded, are outside its scope.

## Terminal tool notes

The terminal tool runs **one command per call**: a payload carrying several commands is bounced
as "Cannot execute multiple commands at once". Chain with `&&` inside a single command when you
need two steps, and write files with `file_editor` rather than multi-line heredocs.

## Contract source of truth

`docs/song-proposal-contract.md` in the bard-agent repository. The script embeds the same rules
as code; when they disagree, the document wins and the script has a bug.

## Product sound cues

`scripts/render_cues.py` is the only writer of product cue artifacts. It validates a
`bard_cue_set` 0.1 (`docs/cue-set-contract.md` in the bard repository), renders every cue with
the same MIDI/MML primitives as `render_song.py`, reads each output back, and only then writes
`cue-<id>.mid`, `cue-<id>.mml`, `cues.json` (firmware tone table, `system: bard`), `cues.md`
and `cues.provenance.json`. Start from `examples/smart-kettle.cues.json`.

```json
{
  "artifact_kind": "bard_cue_set", "schema_version": "0.1",
  "product": "1..80 chars", "device": "piezo|speaker",
  "sources": [{"kind": "ux_request|conversation_summary|agent_message|git_log|file|user_request", "ref": "path"}],
  "rationale": "1..2000 chars",
  "originality": {"original_melody": true, "no_trademark_sound_imitation": true},
  "cues": [{"id": "boot", "purpose": "startup", "ux_feedback": "optional UX feedback id",
            "bpm": 60, "program": 80, "loop": false,
            "notes": [{"pitch": "c6", "beats": 0.25}, {"pitch": "r", "beats": 0.125}]}]
}
```

```bash
python3 scripts/render_cues.py --cues cues/<slug>/cues.proposal.json --out-dir cues/<slug> [--check] [--json]
```

Exit `0` ok, `2` rejected (every reason listed, nothing written), `3` I/O error.

## Records you must leave

Rendering is bard's evidence stage: after `render_song.py`/`render_cues.py` write their
projections, rasterize `song.contour.svg`/`cues.timeline.svg` with
`render_score_png.py --svg` (pinned image only; exit 4 means docker/pin missing — skip
advisory), **view the PNGs**, and record a `vision-review` bound to each image's sha256
(checklists `melody-contour`, `cue-timeline`, `score-engraving`) plus a stage impression —
via `python3 <plugin root>/scripts/bard_cli.py record <kind> --json <file|->`. Records are
advisory evidence, never a gate.
