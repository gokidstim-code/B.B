---
name: brand-style-analyzer
description: Analyze 1-3 reference videos for personal-brand editing style and generate evidence-backed observations, a comparison report, and a draft brand_style.json. Trigger when users ask to analyze video editing styles, extract brand video specifications, or compare reference videos.
---
# Brand Style Analyzer

## Goal
Analyze up to three user-provided MP4/MOV videos and produce evidence-grounded brand editing specifications. Do not invent precision or claim an animation/music property was measured without the corresponding analysis.

## Inputs
- One to three local reference videos (MP4/MOV).
- Optional desired audience, platform, and brand adjectives.
- Optional brand color/font constraints.

## Workflow
1. Run `python scripts/setup.py --check` and inspect the results. If a required dependency is missing, ask the user for explicit approval before `python scripts/setup.py --install`. Never silently install, use sudo, or bypass platform permissions. If install is unsupported, explain manual steps. Verify again with `--check`.
2. Run `python scripts/analyze.py --input <video1> [<video2> <video3>] --output <output_dir>` from this skill directory. This creates `metrics.json`, sampled frames, `observations.csv`, and `analysis_prompt.md`.
3. Inspect sampled frames visually, identify subtitles (position, approximate size, style, color), graphics, and evidence of recurring design patterns. The script's palette reflects the entire frame, not necessarily brand colors.
4. Use `metrics.json` for measured dimensions, duration, candidate scene cuts, silence intervals, and sample-frame colors. Scene cuts are candidates, not verified edits. Silence is not necessarily a deliberate pause.
5. For motion, analyze dense consecutive frames around relevant moments if needed; sparse samples alone cannot determine animation duration.
6. For music, analyze actual audio and preferably separate speech/music; if unavailable, label genre, loudness balance, and mood as unverified. Never infer music from still images.
7. Produce a three-video comparison, commonalities/conflicts, evidence notes with confidence labels, and `brand_style_draft.json` following `references/schema-example.json`.
8. Ask the user to confirm disputed brand decisions before promoting the draft to `brand_style.json`.

## Output contract
- `observations.csv`: one row per video and feature, with value, evidence, confidence, and verification status.
- `style_analysis_report.md`: comparison, common patterns, conflicts, recommended defaults, and unresolved items.
- `brand_style_draft.json`: recommended brand settings; distinguish measured values from design defaults in a separate `evidence` section.
- `metrics.json` and sampled frames: measurement evidence.

## Guardrails
- Never claim an exact font family, source project animation curve, or isolated music level was recovered from compressed footage.
- Distinguish scene changes from camera cuts; scene detection can produce false positives.
- Treat detected silence as an acoustic interval, not proof of removable filler.
- Include `unknown` and `requires_review` where evidence is missing.
- Use only videos the user has permission to analyze; do not reproduce another creator's unique branding wholesale.

## Example invocation
`python scripts/analyze.py --input references/ref_01.mp4 references/ref_02.mp4 references/ref_03.mp4 --output output`

## Dependencies
Python 3.10+, FFmpeg, FFprobe. Optional: Pillow for frame color extraction; without Pillow, palette is left unmeasured. This starter does not automatically call Claude or an OCR model. The AI assistant running this skill should perform visual interpretation after measurement.

## Dependency management and trust
- **Required:** Python >=3.10 (preinstalled manually), FFmpeg and FFprobe. **Optional:** Pillow (frame palettes). No Node, OpenCV, Whisper, OCR, Claude API or Remotion is required for this starter. Do not claim they were installed.
- **Preflight:** `python scripts/setup.py --check` prints actual executable paths and version lines, returning exit code 2 if a required tool is absent.
- **Explicit install only:** `python scripts/setup.py --install` installs missing FFmpeg via Homebrew (macOS), winget (Windows), or apt-get (Linux **only if already running as root**); otherwise instructs the user to perform the privileged action themselves. Creates isolated `.venv` and installs Pillow there. Never auto-installs Python, a package manager, or elevates permissions.
- Package installs depend on OS/package repositories/network and can fail; do not claim installation succeeded unless the postflight check passes. Package manager packages may require their own license/security review.
- For offline/restricted environments, provide manual steps and continue only with supported features; do not execute fetched scripts or `curl | bash`.
- **Use the venv interpreter** for analysis when Pillow was installed into `.venv`: `.venv/bin/python scripts/analyze.py ...` (macOS/Linux) or `.venv\Scripts\python.exe scripts/analyze.py ...` (Windows).
- Do not automatically install extra tools inferred from user intent; request permission and update dependency manifest first.
