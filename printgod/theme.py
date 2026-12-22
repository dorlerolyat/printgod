"""Read Omarchy theme colors when available, with a crisp dark fallback."""

from __future__ import annotations

import os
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


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _mix(a: str, b: str, amount: float) -> str:
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def _luminance(color: str) -> float:
    r, g, b = _rgb(color)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def load_theme() -> dict[str, str]:
    theme = dict(_DEFAULT_THEME)
    state_home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    candidates = [
        state_home / "omarchy/current/theme/colors.toml",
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
                ("color4", "accent"),
                ("accent", "accent"),  # last, so an explicit accent beats color4
                ("color3", "warn"),
                ("color2", "ok"),
                ("color1", "danger"),
            ):
                m = re.search(rf'^\s*{key}\s*=\s*["\']?(#[0-9a-fA-F]{{6}})', text, re.M)
                if m and _HEX_RE.fullmatch(m.group(1)):
                    theme[target] = m.group(1)
            # Derive panel shades from the theme so light themes stay readable
            for target, amount in (("surface", 0.05), ("surface2", 0.10), ("border", 0.20), ("muted", 0.65)):
                theme[target] = _mix(theme["bg"], theme["fg"], amount)
            theme["accent_fg"] = "#0f1218" if _luminance(theme["accent"]) > 0.45 else "#ffffff"
            break
        except Exception:
            continue
    return theme
