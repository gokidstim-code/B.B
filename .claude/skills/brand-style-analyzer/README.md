# Brand Style Analyzer Skill (Starter)

This is a portable agent Skill folder, not a deployed one-click app. It performs local video measurements and prepares evidence for an AI assistant to generate the style comparison and draft JSON.

## Preflight and opt-in installation

```bash
python scripts/setup.py --check
# Only after reviewing and approving installation:
python scripts/setup.py --install
python scripts/setup.py --check
```

`--check` never installs anything. `--install` may install FFmpeg with Homebrew/winget/apt-get and creates `.venv` for Pillow. Linux apt requires running with administrator privileges; the script will not invoke sudo. Python >=3.10 must already be installed. Network and package manager availability are required for installation.

After installation, use `.venv/bin/python` (macOS/Linux) or `.venv\Scripts\python.exe` (Windows) for analysis.

## Run

```bash
python scripts/analyze.py --input /path/ref_01.mp4 /path/ref_02.mp4 /path/ref_03.mp4 --output output
```

Requires Python 3.10+, FFmpeg, FFprobe. Optional: `pip install Pillow` for dominant frame colors.

Then ask your AI assistant to follow `SKILL.md`, inspect `output/frames/`, read `output/metrics.json` and `output/analysis_prompt.md`, and create `style_analysis_report.md` and `brand_style_draft.json`.

## Scope
Automated: metadata, sample frames, candidate cuts, acoustic silence, approximate frame palettes, preliminary CSV.
AI/manual follow-up: subtitle recognition, brand-color interpretation, animation/musical-style judgments, final JSON.
