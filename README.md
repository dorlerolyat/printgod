# PrintGod

An Omarchy-native quick capture and WYSIWYG print studio. Bridges the gap between raw `Ctrl+P` and opening Canva — capture a region, OCR text, paste from clipboard, fetch a recipe URL, or drop a file, style it with instant presets, auto-fill the page, and send a crisp PDF straight to CUPS.

## Features

- **Omarchy Quickshell bar plugin (`dorlerolyat.printgod`)** — zero-idle-cost printer icon with a `PopupCard` launcher (left-click for menu, right-click for instant region capture).
- **Multiple input sources** — frozen-screen region capture (`hyprpicker` + `slurp` + `grim`), long scrolling screenshots stitched as you scroll, `tesseract` OCR, smart clipboard detection (image, HTML, URL, text/Markdown), reader-mode URL fetching (with Schema.org `Recipe` JSON-LD support), and files (PNG/JPG/WebP, PDF via PyMuPDF, Markdown, TXT, HTML).
- **7 instant offline style presets** — *Clean, Recipe Card, Fun / Playful, Formal, Ink-Saver, Color Pop,* and *Bold / Sign* — built to transform plain pasted HTML (`<p>`, `<ul>`, `<ol>`, `<strong>`) with auto-title promotion, accent swatches, and system font pickers.
- **Fill-to-Page solver** — binary-searches font size, line spacing, and `Auto / 1 / 2` columns so a short 1/3-page snippet cleanly fills your target page count without overflowing.
- **Image & PDF cleanup** — auto-trim whitespace, dark-mode invert, whiteboard contrast clean, rotate, fit/fill/stretch, one-click **Extract & Reflow (OCR)**, and PDF page-range / text extraction.
- **Smart CUPS printer awareness** — reads `lpstat` / `lpoptions` live for color vs. B&W, duplex, paper sizes, and borderless support; nudges you to switch when using a colorful preset on a B&W printer, and auto-sends `ColorModel=Gray` for *Ink-Saver*.
- **Optional AI Zhuzh** — off-thread redesign using local `claude`, `gemini`, `codex`, or `ollama` (strictly opt-in, HTML-sanitized). You pick the model and effort; see [AI models](#ai-models).
- **Global Undo / Redo** — `Ctrl+Z` / `Ctrl+Shift+Z` (up to 35 snapshots).

## Requirements

Python 3.11+ with:
- **Python packages:** `PyQt6`, `PyQt6-WebEngine`, `Pillow`, `pymupdf`, `beautifulsoup4`, `lxml`, `markdown`, `requests`
- **System tools:** `cups` (`lp`, `lpstat`, `lpoptions`), `grim`, `slurp`, `wl-paste`, `tesseract`, `fontconfig` (`fc-list`), optional `hyprpicker`
- **Optional AI CLIs:** `claude`, `gemini`, `codex`, and/or `ollama`

## Install

```bash
git clone git@github.com:dorlerolyat/printgod.git
cd printgod
./install.sh
```

Then add the widget to your Omarchy bar and optionally reload plugins:

```bash
omarchy bar put dorlerolyat.printgod --section left
omarchy-shell shell reloadPlugins
```

### Optional Hyprland Keybinds (`~/.config/hypr/bindings.lua`)

```lua
o.bind("SUPER + SHIFT + P", "PrintGod (Studio / Clipboard)", "printgod")
o.bind("SHIFT + PRINT", "PrintGod (Capture Region)", "printgod --region")
```

## CLI Usage

```bash
printgod                # Open Studio (auto-loads clipboard)
printgod --region       # Capture a screen region as an image
printgod --scroll       # Stitch a long scrolling screenshot
printgod --ocr          # Capture a screen region and extract editable text
printgod --clipboard    # Load from clipboard
printgod --url <url>    # Fetch a URL in reader / recipe mode
printgod --ai-info      # Show which AI model and effort each backend will use
printgod <file>         # Open PNG/JPG/WebP, PDF, MD, TXT, or HTML
```

## AI models

The AI panel always shows the backend, model, and effort for the next run, and what the last run used and how long it took. `printgod --ai-info` prints the same choices. They are saved in `~/.config/printgod/settings.json`.

| Backend | Default model | Effort |
| --- | --- | --- |
| `claude` | Sonnet (newest release; the exact version is reported after each run) | low to max |
| `gemini` | The model selected in `agy` | Depends on the model |
| `codex` | `model` from `~/.codex/config.toml` | Depends on the model |
| `ollama` | First model in `ollama list` | On/off for thinking models only |

Effort defaults to `medium`. Your CLI's own effort setting is not used.

Web pages and clipboard text are untrusted, so every backend runs with its shell and file tools blocked. Embedded images stay on your machine: the model only sees placeholders. Documents over 100,000 characters are refused rather than cut short.

## Tests

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```
