"""Read Omarchy theme colors when available, with a crisp dark fallback."""

from __future__ import annotations

import re
from pathlib import Path

_DEFAULT_THEME = {
    "bg": "#111318",
    "surface": "#181b22",
    "surface2": "#212631",
    "border": "#2d3342",
    "fg": "#e6eaf2",
    "muted": "#9aa4b8",
    "accent": "#7aa2f7",
    "accent_fg": "#0f1218",
    "warn": "#e0af68",
    "ok": "#9ece6a",
    "danger": "#f7768e",
}

_HEX_RE = re.compile(r"#[0-9a-fA-F]{6}")


def load_theme() -> dict[str, str]:
    theme = dict(_DEFAULT_THEME)
    candidates = [
        Path.home() / ".config/omarchy/current/theme/colors.toml",
        Path.home() / ".config/omarchy/themed/colors.toml",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for key, target in (
                ("background", "bg"),
                ("foreground", "fg"),
                ("accent", "accent"),
                ("color4", "accent"),
                ("color3", "warn"),
                ("color2", "ok"),
                ("color1", "danger"),
            ):
                m = re.search(rf'^\s*{key}\s*=\s*["\']?(#[0-9a-fA-F]{{6}})', text, re.M)
                if m and _HEX_RE.fullmatch(m.group(1)):
                    theme[target] = m.group(1)
            break
        except Exception:
            continue
    return theme
