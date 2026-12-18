"""CLI entrypoint for PrintGod."""

from __future__ import annotations

import argparse
import sys

from .capture import (
    DocumentPayload,
    capture_clipboard,
    capture_region,
    fetch_url,
    load_file,
)
from .studio import launch_studio


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="printgod",
        description="Omarchy-native quick capture and WYSIWYG print studio",
    )
    p.add_argument("file", nargs="?", help="Image, PDF, Markdown, TXT, or HTML file to open")
    p.add_argument("--region", action="store_true", help="Capture a screen region as an image")
    p.add_argument("--ocr", action="store_true", help="Capture a screen region and extract text via OCR")
    p.add_argument("--clipboard", action="store_true", help="Load content from the clipboard")
    p.add_argument("--url", help="Fetch a URL in reader mode (recipe-aware)")
    p.add_argument("--empty", action="store_true", help="Open an empty canvas without checking clipboard")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    payload: DocumentPayload | None = None
    startup_error = ""

    try:
        if args.region or args.ocr:
            payload = capture_region(ocr_mode=bool(args.ocr))
            if payload is None:
                return 0  # User cancelled slurp
        elif args.url:
            payload = fetch_url(args.url)
        elif args.file:
            payload = load_file(args.file)
        elif args.clipboard:
            payload = capture_clipboard()
        elif args.empty:
            payload = DocumentPayload(kind="empty", title="Empty Canvas")
        else:
            payload = capture_clipboard()
    except Exception as exc:
        startup_error = str(exc)
        payload = DocumentPayload(kind="empty", title="Empty Canvas")

    return launch_studio(payload, startup_error=startup_error)


if __name__ == "__main__":
    raise SystemExit(main())
