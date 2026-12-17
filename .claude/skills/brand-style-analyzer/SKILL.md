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
   For subtitle OCR, also ask before `python scripts/setup.py --install --ocr` (adds `rapidocr-onnxruntime`, ~100 MB, into `.venv`).
2. Run `python scripts/analyze.py --input <video1> [<video2> <video3>] --output <output_dir>` from this skill directory (use `.venv/bin/python` when dependencies were installed there). This creates `metrics.json`, sampled frames, `observations.csv`, `analysis_prompt.md` and, when OCR is available, `ocr/`.
3. **Subtitle OCR (when `metrics.json` → `ocr.status` is not `not_run`):** open `ocr/ref_XX_annotated_*.jpg` first and check the role boxes (blue `caption`, yellow `emphasis_or_title`, grey `persistent_overlay`, pink `numeric_or_ui`). If the caption track was picked wrongly, say so and fall back to visual judgment. Then cite `ocr.caption` (position, alignment, bottom margin, text-height ratio, text colours, coverage, segments/min, chars/segment), `emphasis_or_title` and `persistent_overlays`, and use `ref_XX_captions.srt` for wording and caption rhythm. OCR text may be misread and Traditional Chinese may come back partly Simplified: quote it as OCR output, never as a verified transcript.
4. Inspect sampled frames visually, identify subtitle style (weight, outline/shadow, box, font category), graphics, and evidence of recurring design patterns. The script's palette reflects the entire frame, not necessarily brand colors.
5. Use `metrics.json` for measured dimensions, duration, candidate scene cuts, silence intervals, and sample-frame colors. Scene cuts are candidates, not verified edits. Silence is not necessarily a deliberate pause.
6. For motion, analyze dense consecutive frames around relevant moments if needed; sparse samples alone cannot determine animation duration.
7. For music, analyze actual audio and preferably separate speech/music; if unavailable, label genre, loudness balance, and mood as unverified. Never infer music from still images.
8. Produce a three-video comparison, commonalities/conflicts, evidence notes with confidence labels, and `brand_style_draft.json` following `references/schema-example.json`.
9. Ask the user to confirm disputed brand decisions before promoting the draft to `brand_style.json`.

## Output contract
- `observations.csv`: one row per video and feature, with value, evidence, confidence, and verification status.
- `style_analysis_report.md`: comparison, common patterns, conflicts, recommended defaults, and unresolved items.
- `brand_style_draft.json`: recommended brand settings; distinguish measured values from design defaults in a separate `evidence` section.
- `metrics.json` and sampled frames: measurement evidence.
- `ocr/` (optional): `ref_XX_ocr.json` (every text box with time, box, confidence, role, colour), `ref_XX_captions.srt` (merged caption track), `ref_XX_annotated_*.jpg` (evidence frames with role boxes).

## Guardrails
- OCR measures text boxes, not fonts: box height is a proxy for font size, colour is estimated from compressed pixels, and outline/shadow style is not measured. Caption-track selection is heuristic; check the annotated frames.
- Never claim an exact font family, source project animation curve, or isolated music level was recovered from compressed footage.
- Distinguish scene changes from camera cuts; scene detection can produce false positives.
- Treat detected silence as an acoustic interval, not proof of removable filler.
- Include `unknown` and `requires_review` where evidence is missing.
- Use only videos the user has permission to analyze; do not reproduce another creator's unique branding wholesale.

## Example invocation
`python scripts/analyze.py --input references/ref_01.mp4 references/ref_02.mp4 references/ref_03.mp4 --output output`

OCR options: `--ocr auto` (default: runs when `rapidocr-onnxruntime` is installed), `--ocr on` (fail if missing), `--ocr off`; `--ocr-interval 1.0` seconds between OCR samples (auto-widened to cap at 600 frames); `--ocr-min-confidence 0.6`.

## Dependencies
Python 3.10+, FFmpeg, FFprobe. Optional: Pillow for frame color extraction; without Pillow, palette is left unmeasured. Optional: `rapidocr-onnxruntime` (Apache-2.0; PP-OCR models bundled in the wheel, runs offline) for subtitle OCR; without it, subtitle fields stay `requires_review`. This starter does not call Claude or any cloud OCR API. The AI assistant running this skill should perform visual interpretation after measurement.

## Dependency management and trust
- **Required:** Python >=3.10 (preinstalled manually), FFmpeg and FFprobe. **Optional:** Pillow (frame palettes); `rapidocr-onnxruntime` (subtitle OCR; pulls in onnxruntime and opencv-python). No Node, Whisper, Claude API or Remotion is required for this starter. Do not claim they were installed.
- **Preflight:** `python scripts/setup.py --check` prints actual executable paths and version lines, returning exit code 2 if a required tool is absent.
- **Explicit install only:** `python scripts/setup.py --install` installs missing FFmpeg via Homebrew (macOS), winget (Windows), or apt-get (Linux **only if already running as root**); otherwise instructs the user to perform the privileged action themselves. Creates isolated `.venv` and installs Pillow there; `--install --ocr` also installs `rapidocr-onnxruntime` there. Never auto-installs Python, a package manager, or elevates permissions.
- Package installs depend on OS/package repositories/network and can fail; do not claim installation succeeded unless the postflight check passes. Package manager packages may require their own license/security review.
- For offline/restricted environments, provide manual steps and continue only with supported features; do not execute fetched scripts or `curl | bash`.
- **Use the venv interpreter** for analysis when Pillow was installed into `.venv`: `.venv/bin/python scripts/analyze.py ...` (macOS/Linux) or `.venv\Scripts\python.exe scripts/analyze.py ...` (Windows).
- Do not automatically install extra tools inferred from user intent; request permission and update dependency manifest first.
