"""CUPS printer discovery and safe PDF submission via lp."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Any

# Common human-friendly paper size dimensions in inches (width, height) portrait
PAPER_DIMENSIONS_IN: dict[str, tuple[float, float]] = {
    "Letter": (8.5, 11.0),
    "Legal": (8.5, 14.0),
    "A4": (8.27, 11.69),
    "A5": (5.83, 8.27),
    "A6": (4.13, 5.83),
    "B5": (6.93, 9.84),
    "Executive": (7.25, 10.5),
    "Statement": (5.5, 8.5),
    "4x6": (4.0, 6.0),
    "5x7": (5.0, 7.0),
    "5x8": (5.0, 8.0),
    "8x10": (8.0, 10.0),
    "3.5x5": (3.5, 5.0),
    "Postcard": (3.94, 5.83),
    "Oficio": (8.5, 13.4),
    "Env10": (4.125, 9.5),
    "EnvDL": (4.33, 8.66),
}

_COLOR_MODEL_KEYWORDS = ("rgb", "cmyk", "color", "srgb", "adobergb")
_PRINTER_LINE_RE = re.compile(r"^printer\s+(\S+)\s+(is\s+\w+|now\s+printing|disabled)", re.I)
_DEFAULT_LINE_RE = re.compile(r"^system default destination:\s*(\S+)", re.I)
_JOB_ID_RE = re.compile(r"request id is\s+(\S+)", re.I)


@dataclass
class PrinterInfo:
    name: str
    is_default: bool = False
    state: str = "idle"
    supports_color: bool = False
    color_modes: list[str] = field(default_factory=list)
    default_color: str = "Gray"
    paper_sizes: list[str] = field(default_factory=list)
    borderless_sizes: list[str] = field(default_factory=list)
    default_paper: str = "Letter"
    duplex_modes: list[str] = field(default_factory=list)
    default_duplex: str = "None"
    media_types: list[str] = field(default_factory=list)
    default_media_type: str = ""
    input_slots: list[str] = field(default_factory=list)
    default_input_slot: str = ""
    quality_modes: list[str] = field(default_factory=list)
    default_quality: str = ""
    quality_option_key: str = "cupsPrintQuality"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _run_cmd(argv: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def parse_lpstat_pd(output: str) -> list[tuple[str, str, bool]]:
    """Parse `lpstat -p -d` stdout into [(name, state, is_default), ...]."""
    printers: list[tuple[str, str]] = []
    default_name = ""
    for line in output.splitlines():
        line = line.strip()
        m_p = _PRINTER_LINE_RE.match(line)
        if m_p:
            name = m_p.group(1)
            raw_state = m_p.group(2).lower()
            if "printing" in raw_state:
                state = "printing"
            elif "disabled" in raw_state:
                state = "disabled"
            else:
                state = "idle"
            printers.append((name, state))
            continue
        m_d = _DEFAULT_LINE_RE.match(line)
        if m_d:
            default_name = m_d.group(1)
    return [(n, s, n == default_name) for n, s in printers]


def parse_lpoptions_l(output: str, info: PrinterInfo) -> PrinterInfo:
    """Populate a PrinterInfo instance from `lpoptions -p <name> -l` output."""
    for line in output.splitlines():
        if ":" not in line:
            continue
        key_part, vals_part = line.split(":", 1)
        key = key_part.split("/", 1)[0].strip()
        tokens = vals_part.strip().split()
        if not tokens:
            continue

        default_val = ""
        cleaned: list[str] = []
        for tok in tokens:
            if tok.startswith("*"):
                val = tok[1:]
                default_val = val
            else:
                val = tok
            cleaned.append(val)

        if key == "ColorModel":
            info.color_modes = cleaned
            info.default_color = default_val or (cleaned[0] if cleaned else "Gray")
            info.supports_color = any(
                any(kw in mode.lower() for kw in _COLOR_MODEL_KEYWORDS)
                for mode in cleaned
            )
        elif key == "PageSize":
            base_sizes: list[str] = []
            borderless: list[str] = []
            for val in cleaned:
                if val.startswith("Custom."):
                    continue
                if val.endswith(".Borderless"):
                    base = val[: -len(".Borderless")]
                    borderless.append(base)
                    if base not in base_sizes:
                        base_sizes.append(base)
                else:
                    if val not in base_sizes:
                        base_sizes.append(val)
            info.paper_sizes = base_sizes
            info.borderless_sizes = borderless
            if default_val:
                info.default_paper = default_val.replace(".Borderless", "")
        elif key == "Duplex":
            info.duplex_modes = cleaned
            info.default_duplex = default_val or "None"
        elif key == "MediaType":
            info.media_types = cleaned
            info.default_media_type = default_val
        elif key == "InputSlot":
            info.input_slots = cleaned
            info.default_input_slot = default_val
        elif key in ("cupsPrintQuality", "PrintQuality"):
            info.quality_modes = cleaned
            info.default_quality = default_val or (cleaned[0] if cleaned else "")
            info.quality_option_key = key

    return info


def list_printers() -> list[PrinterInfo]:
    """Query CUPS for all configured printers and their capabilities."""
    rc, out, _ = _run_cmd(["lpstat", "-p", "-d"])
    if rc != 0 and not out:
        return []
    entries = parse_lpstat_pd(out)
    result: list[PrinterInfo] = []
    for name, state, is_default in entries:
        info = PrinterInfo(name=name, state=state, is_default=is_default)
        rc_opt, opt_out, _ = _run_cmd(["lpoptions", "-p", name, "-l"])
        if rc_opt == 0 or opt_out:
            parse_lpoptions_l(opt_out, info)
        result.append(info)
    # Sort default printer first
    result.sort(key=lambda p: (not p.is_default, p.name.lower()))
    return result


def get_queue_count(printer: str | None = None) -> int:
    argv = ["lpstat", "-o"]
    if printer:
        argv.append(printer)
    rc, out, _ = _run_cmd(argv)
    if rc != 0 or not out.strip():
        return 0
    return len([ln for ln in out.splitlines() if ln.strip()])


def build_lp_command(pdf_path: str, options: dict[str, Any]) -> list[str]:
    """Build a safe argv list for `lp` without shell interpolation."""
    argv = ["lp"]

    printer = str(options.get("printer", "")).strip()
    if printer:
        argv.extend(["-d", printer])

    title = str(options.get("title", "PrintGod")).strip()[:120]
    if title:
        argv.extend(["-t", title])

    copies = int(options.get("copies", 1) or 1)
    copies = max(1, min(copies, 99))
    if copies > 1:
        argv.extend(["-n", str(copies)])

    paper = str(options.get("paper_size", "Letter")).strip()
    borderless = bool(options.get("borderless", False))
    if paper:
        media = f"{paper}.Borderless" if borderless else paper
        argv.extend(["-o", f"media={media}"])

    duplex = str(options.get("duplex", "None")).strip()
    sides_map = {
        "None": "one-sided",
        "one-sided": "one-sided",
        "DuplexNoTumble": "two-sided-long-edge",
        "two-sided-long-edge": "two-sided-long-edge",
        "DuplexTumble": "two-sided-short-edge",
        "two-sided-short-edge": "two-sided-short-edge",
    }
    sides = sides_map.get(duplex)
    if sides:
        argv.extend(["-o", f"sides={sides}"])

    color_mode = str(options.get("color_mode", "")).strip()
    if color_mode:
        argv.extend(["-o", f"ColorModel={color_mode}"])
    elif options.get("grayscale"):
        argv.extend(["-o", "print-color-mode=monochrome"])

    media_type = str(options.get("media_type", "")).strip()
    if media_type:
        argv.extend(["-o", f"MediaType={media_type}"])

    input_slot = str(options.get("input_slot", "")).strip()
    if input_slot:
        argv.extend(["-o", f"InputSlot={input_slot}"])

    quality = str(options.get("print_quality", "")).strip()
    if quality:
        quality_key = str(options.get("quality_option_key", "cupsPrintQuality")).strip()
        if quality_key not in ("cupsPrintQuality", "PrintQuality", "print-quality"):
            quality_key = "cupsPrintQuality"
        if quality_key == "print-quality":
            ipp_map = {"draft": "3", "normal": "4", "high": "5"}
            ipp_val = ipp_map.get(quality.lower(), quality)
            argv.extend(["-o", f"print-quality={ipp_val}"])
        else:
            argv.extend(["-o", f"{quality_key}={quality}"])

    if options.get("fit_to_page"):
        argv.extend(["-o", "fit-to-page"])

    argv.append(str(pdf_path))
    return argv


def print_pdf(pdf_path: str, options: dict[str, Any]) -> dict[str, Any]:
    """Submit a rendered PDF to CUPS via `lp`."""
    argv = build_lp_command(pdf_path, options)
    rc, out, err = _run_cmd(argv, timeout=15.0)
    if rc != 0:
        return {"ok": False, "error": (err or out or "lp command failed").strip()}
    m = _JOB_ID_RE.search(out)
    job_id = m.group(1) if m else out.strip()
    return {"ok": True, "job_id": job_id, "message": out.strip()}
