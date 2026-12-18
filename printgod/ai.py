"""Optional AI Zhuzh runner using installed local CLIs (claude, gemini, codex, ollama)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

from .sanitize import sanitize_html

BACKENDS = ("claude", "gemini", "codex", "ollama")

MODE_INSTRUCTIONS: dict[str, str] = {
    "recipe_card": (
        "Restructure this content into a clean, print-ready recipe card. "
        "Include a <header class='pg-recipe-header'> with <h1> title, short <p class='pg-lead'> summary if helpful, "
        "and <div class='pg-meta-row'> with <span class='pg-pill'> badges (Prep, Cook, Total, Yield). "
        "Use <section class='pg-ingredients'> with <h2>Ingredients</h2> and <ul class='pg-checklist'> using "
        "<li><label><input type='checkbox'> item</label></li>. "
        "Use <section class='pg-instructions'> with <h2>Instructions</h2> and <ol class='pg-steps'>. "
        "Preserve exact measurements, temperatures, and steps."
    ),
    "fun": (
        "Give this document a fun, lively, warm personality while keeping all facts accurate. "
        "Add tasteful emojis in headings, callout boxes (<aside class='pg-callout'>), crisp sections, "
        "and playful, easy-to-scan formatting suited for printing."
    ),
    "formal": (
        "Polish the prose and structure into a crisp, formal, executive/editorial print document. "
        "Use restrained tone, clear section headings, concise paragraphs, and balanced hierarchy. "
        "Do not use emojis."
    ),
    "colorize": (
        "Reorganize and beautify the visual hierarchy for a colorful printed sheet. "
        "Group related items into clear <section> blocks, highlight key takeaways in <aside class='pg-callout'> boxes, "
        "add <span class='pg-pill'> tags where appropriate, and convert lists of items into clean tables or checklists."
    ),
    "compact": (
        "Tighten wording and remove fluff without losing any essential information, numbers, or steps. "
        "Format densely and cleanly with short bullets or tables so it prints comfortably on minimal paper."
    ),
}

_SYSTEM_PROMPT = """You are PrintGod, an expert print layout designer.
Transform the user's input HTML/text into clean, semantic HTML ready to print on paper.

Allowed CSS helper classes (already styled by the host stylesheet):
- .pg-recipe-header, .pg-lead, .pg-meta-row, .pg-pill
- .pg-ingredients, .pg-checklist, .pg-instructions, .pg-steps
- .pg-callout (highlighted info/tip box), .pg-grid-2 (2-column side-by-side grid), .pg-card

Rules:
1. Return ONLY a valid JSON object (no markdown fences, no commentary) with keys:
   {"title": "short title", "html": "clean semantic HTML fragment", "suggested_preset": "clean|recipe|fun|formal|ink-saver|color-pop|bold", "suggested_columns": 1 or 2}
2. Never include <script>, <style>, <iframe>, or <html>/<body> wrappers.
3. Preserve all factual details, quantities, temperatures, dates, and instructions.
"""

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S | re.I)
_HTML_BLOCK_RE = re.compile(r"```html\s*(.*?)\s*```", re.S | re.I)


def detect_backends() -> list[str]:
    return [b for b in BACKENDS if shutil.which(b)]


def list_ollama_models() -> list[str]:
    if not shutil.which("ollama"):
        return []
    try:
        proc = subprocess.run(
            ["ollama", "list"],
            capture_output=True,
            text=True,
            timeout=5.0,
            shell=False,
        )
        if proc.returncode != 0:
            return []
        models: list[str] = []
        for ln in proc.stdout.splitlines()[1:]:
            parts = ln.split()
            if parts:
                models.append(parts[0])
        return models
    except Exception:
        return []


def build_prompt(mode: str, custom_prompt: str, content_html: str) -> str:
    directive = MODE_INSTRUCTIONS.get(mode, "")
    custom = (custom_prompt or "").strip()
    if custom:
        directive = f"{directive}\nAdditional user instruction: {custom}".strip()
    if not directive:
        directive = "Improve the layout, hierarchy, and readability for printing."
    return (
        f"{_SYSTEM_PROMPT}\n\n"
        f"TASK:\n{directive}\n\n"
        f"INPUT DOCUMENT:\n{content_html[:35000]}"
    )


def build_command(backend: str, ollama_model: str = "", prompt: str = "") -> tuple[list[str], bool]:
    """Return (argv, use_stdin) for the selected AI CLI backend."""
    b = backend.strip().lower()
    if b == "claude":
        if prompt:
            return ["claude", "-p", prompt, "--output-format", "text"], False
        return ["claude", "-p", "--output-format", "text"], True
    if b == "gemini":
        # On Omarchy, `gemini` may be shimmed to `agy` which requires `--print=<prompt>`
        return [
            "gemini",
            "--output-format", "text",
            "--disable-slash-commands",
            f"--print={prompt}",
        ], False
    if b == "codex":
        return ["codex", "exec", "-"], True
    if b == "ollama":
        model = ollama_model.strip()
        if not model:
            models = list_ollama_models()
            model = models[0] if models else "llama3.2:1b"
        return ["ollama", "run", model], True
    raise ValueError(f"Unsupported AI backend: {backend}")


def parse_ai_response(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if not text:
        raise ValueError("AI backend returned an empty response.")

    candidate = text
    m_json = _JSON_BLOCK_RE.search(text)
    if m_json:
        candidate = m_json.group(1)
    elif not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]

    try:
        obj = json.loads(candidate)
        if isinstance(obj, dict) and obj.get("html"):
            preset = str(obj.get("suggested_preset", "")).strip()
            if preset not in {"clean", "recipe", "fun", "formal", "ink-saver", "color-pop", "bold"}:
                preset = ""
            cols = obj.get("suggested_columns")
            cols_val = cols if cols in (1, 2) else None
            return {
                "title": str(obj.get("title", "")).strip()[:80],
                "html": sanitize_html(str(obj["html"])),
                "suggested_preset": preset,
                "suggested_columns": cols_val,
            }
    except json.JSONDecodeError:
        pass

    # Fallback: fenced HTML or raw text
    m_html = _HTML_BLOCK_RE.search(text)
    html_out = sanitize_html(m_html.group(1) if m_html else text)
    return {"title": "", "html": html_out, "suggested_preset": "", "suggested_columns": None}


def run_ai_zhuzh(
    backend: str,
    mode: str,
    custom_prompt: str,
    content_html: str,
    ollama_model: str = "",
    timeout: float = 90.0,
) -> dict[str, Any]:
    if not shutil.which(backend):
        return {"ok": False, "error": f"CLI '{backend}' is not installed or not on PATH."}
    prompt = build_prompt(mode, custom_prompt, content_html)
    argv, use_stdin = build_command(backend, ollama_model, prompt=prompt)

    env = dict(os.environ)
    env.pop("CLAUDECODE", None)

    try:
        proc = subprocess.run(
            argv,
            input=prompt if use_stdin else None,
            stdin=None if use_stdin else subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=tempfile.gettempdir(),
            env=env,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"{backend} timed out after {int(timeout)}s."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    if proc.returncode != 0 and not proc.stdout.strip():
        return {"ok": False, "error": (proc.stderr or f"{backend} exited with {proc.returncode}").strip()[:300]}

    try:
        parsed = parse_ai_response(proc.stdout)
        return {"ok": True, **parsed}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
