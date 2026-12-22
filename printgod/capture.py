"""Input capture (region, OCR, clipboard, URL reader, files) and image cleanup."""

from __future__ import annotations

import base64
import html
import io
import json
import mimetypes
import os
import re
import subprocess
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import markdown as md_lib
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

from .sanitize import sanitize_html

_URL_RE = re.compile(r"^https?://\S+$", re.I)
_MAX_FETCH_BYTES = 5 * 1024 * 1024
_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) PrintGod/0.1 (Desktop Reader)"
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif"}
_MD_EXTS = {".md", ".markdown", ".mdown"}
_HTML_EXTS = {".html", ".htm"}


@dataclass
class DocumentPayload:
    kind: str = "empty"  # "html" | "image" | "pdf" | "empty"
    title: str = "Untitled"
    html: str = ""
    raw_text: str = ""
    image_b64: str = ""
    source: str = ""
    source_path: str = ""
    suggested_preset: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _img_to_b64(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    if fmt.upper() == "JPEG" and img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _b64_to_img(b64: str) -> Image.Image:
    if "," in b64 and b64.startswith("data:"):
        b64 = b64.split(",", 1)[1]
    data = base64.b64decode(b64)
    return Image.open(io.BytesIO(data))


def _text_to_html(text: str) -> str:
    """Convert plain text or Markdown into clean sanitized HTML."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return ""
    rendered = md_lib.markdown(
        text,
        extensions=["extra", "tables", "sane_lists", "nl2br"],
    )
    return sanitize_html(rendered)


def capture_region_bytes() -> bytes | None:
    """Freeze screen with hyprpicker, select with slurp, capture PNG via grim."""
    picker: subprocess.Popen[bytes] | None = None
    try:
        try:
            picker = subprocess.Popen(
                ["hyprpicker", "-r", "-z"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            time.sleep(0.1)
        except FileNotFoundError:
            picker = None

        sel = subprocess.run(
            ["slurp"],
            capture_output=True,
            text=True,
            timeout=120,
            shell=False,
        )
        geom = sel.stdout.strip()
        if sel.returncode != 0 or not geom:
            return None

        shot = subprocess.run(
            ["grim", "-g", geom, "-"],
            capture_output=True,
            timeout=15,
            shell=False,
        )
        if shot.returncode != 0 or not shot.stdout:
            return None
        return shot.stdout
    finally:
        if picker is not None:
            picker.terminate()
            try:
                picker.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                picker.kill()


def ocr_image_bytes(png_bytes: bytes) -> str:
    """Run tesseract OCR on PNG bytes using Omarchy's language setting."""
    lang = os.environ.get("OMARCHY_OCR_LANGS", "eng")
    proc = subprocess.run(
        [
            "tesseract", "stdin", "stdout",
            "--oem", "1", "--psm", "6",
            "-l", lang, "--dpi", "300",
            "-c", "preserve_interword_spaces=1",
        ],
        input=png_bytes,
        capture_output=True,
        timeout=30,
        shell=False,
    )
    if proc.returncode != 0:
        return ""
    return proc.stdout.decode("utf-8", errors="replace").strip()


def capture_region(ocr_mode: bool = False) -> DocumentPayload | None:
    png = capture_region_bytes()
    if not png:
        return None
    if ocr_mode:
        text = ocr_image_bytes(png)
        if not text:
            return DocumentPayload(
                kind="image",
                title="Captured Region (no text found)",
                image_b64=base64.b64encode(png).decode("ascii"),
                source="region",
            )
        return DocumentPayload(
            kind="html",
            title="Captured Text",
            html=_text_to_html(text),
            raw_text=text,
            source="ocr",
        )
    img = Image.open(io.BytesIO(png))
    return DocumentPayload(
        kind="image",
        title="Captured Region",
        image_b64=base64.b64encode(png).decode("ascii"),
        source="region",
        meta={"width": img.width, "height": img.height},
    )


def _wl_paste_types() -> list[str]:
    try:
        proc = subprocess.run(
            ["wl-paste", "--list-types"],
            capture_output=True,
            text=True,
            timeout=2.0,
            shell=False,
        )
        if proc.returncode != 0:
            return []
        return [t.strip() for t in proc.stdout.splitlines() if t.strip()]
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []


def _wl_paste(mime: str) -> bytes:
    proc = subprocess.run(
        ["wl-paste", "--no-newline", "--type", mime],
        capture_output=True,
        timeout=4.0,
        shell=False,
    )
    return proc.stdout if proc.returncode == 0 else b""


def capture_clipboard() -> DocumentPayload:
    """Smart-detect clipboard contents: image, HTML, URL, or plain text/Markdown."""
    types = _wl_paste_types()
    if not types:
        return DocumentPayload(kind="empty", title="Empty Canvas")

    for mime in ("image/png", "image/jpeg", "image/webp"):
        if mime in types:
            raw = _wl_paste(mime)
            if raw:
                img = Image.open(io.BytesIO(raw))
                return DocumentPayload(
                    kind="image",
                    title="Clipboard Image",
                    image_b64=_img_to_b64(img, "PNG"),
                    source="clipboard",
                    meta={"width": img.width, "height": img.height},
                )

    if "text/html" in types:
        raw_html = _wl_paste("text/html").decode("utf-8", errors="replace").strip()
        if raw_html:
            cleaned = sanitize_html(raw_html)
            if cleaned:
                plain = BeautifulSoup(cleaned, "lxml").get_text("\n").strip()
                first_line = next((ln.strip() for ln in plain.splitlines() if ln.strip()), "Clipboard")
                return DocumentPayload(
                    kind="html",
                    title=first_line[:60],
                    html=cleaned,
                    raw_text=plain,
                    source="clipboard",
                )

    for mime in ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING"):
        if mime in types:
            text = _wl_paste(mime).decode("utf-8", errors="replace").strip()
            if not text:
                continue
            if _URL_RE.match(text):
                try:
                    return fetch_url(text)
                except Exception:
                    pass
            first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "Clipboard")
            return DocumentPayload(
                kind="html",
                title=first_line.lstrip("# ").strip()[:60],
                html=_text_to_html(text),
                raw_text=text,
                source="clipboard",
            )

    return DocumentPayload(kind="empty", title="Empty Canvas")


def _format_iso_duration(val: str) -> str:
    """Convert ISO-8601 duration like PT1H15M to '1 hr 15 min'."""
    if not val:
        return ""
    m = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?$", str(val).strip(), re.I)
    if not m:
        return str(val).strip()
    parts = []
    if m.group(1):
        parts.append(f"{m.group(1)}d")
    if m.group(2):
        parts.append(f"{m.group(2)} hr")
    if m.group(3):
        parts.append(f"{m.group(3)} min")
    return " ".join(parts)


def _find_recipe_jsonld(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        for item in data:
            found = _find_recipe_jsonld(item)
            if found:
                return found
        return None
    if not isinstance(data, dict):
        return None
    t = data.get("@type")
    if isinstance(t, list) and any(str(x).lower() == "recipe" for x in t):
        return data
    if isinstance(t, str) and t.lower() == "recipe":
        return data
    if "@graph" in data:
        return _find_recipe_jsonld(data["@graph"])
    return None


def _flatten_instructions(raw: Any) -> list[str]:
    steps: list[str] = []
    if isinstance(raw, str):
        for ln in raw.splitlines():
            ln = ln.strip()
            if ln:
                steps.append(ln)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                steps.append(item.strip())
            elif isinstance(item, dict):
                itype = str(item.get("@type", "")).lower()
                if itype == "howtosection":
                    name = str(item.get("name", "")).strip()
                    if name:
                        steps.append(f"__SECTION__:{name}")
                    steps.extend(_flatten_instructions(item.get("itemListElement", [])))
                else:
                    txt = str(item.get("text") or item.get("name") or "").strip()
                    if txt:
                        steps.append(html.unescape(txt))
    return steps


def extract_recipe_from_soup(soup: BeautifulSoup) -> tuple[str, str] | None:
    """Return (title, semantic_html) if Schema.org Recipe JSON-LD is present."""
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        try:
            payload = json.loads(script.string or "")
        except Exception:
            continue
        rec = _find_recipe_jsonld(payload)
        if not rec:
            continue

        title = html.unescape(str(rec.get("name", "Recipe")).strip())
        desc = html.unescape(str(rec.get("description", "")).strip())

        meta_pills: list[str] = []
        for label, key in (
            ("Prep", "prepTime"),
            ("Cook", "cookTime"),
            ("Total", "totalTime"),
        ):
            dur = _format_iso_duration(str(rec.get(key, "")))
            if dur:
                meta_pills.append(f"<span class='pg-pill'><strong>{label}:</strong> {html.escape(dur)}</span>")

        ryield = rec.get("recipeYield")
        if isinstance(ryield, list) and ryield:
            ryield = ryield[0]
        if ryield:
            meta_pills.append(f"<span class='pg-pill'><strong>Yield:</strong> {html.escape(str(ryield))}</span>")

        ingredients = rec.get("recipeIngredient") or []
        if isinstance(ingredients, str):
            ingredients = [ingredients]

        steps = _flatten_instructions(rec.get("recipeInstructions"))

        parts = [f"<header class='pg-recipe-header'><h1>{html.escape(title)}</h1>"]
        if desc:
            parts.append(f"<p class='pg-lead'>{html.escape(desc)}</p>")
        if meta_pills:
            parts.append(f"<div class='pg-meta-row'>{''.join(meta_pills)}</div>")
        parts.append("</header>")

        if ingredients:
            parts.append("<section class='pg-ingredients'><h2>Ingredients</h2><ul class='pg-checklist'>")
            for ing in ingredients:
                clean_ing = html.unescape(str(ing).strip())
                if clean_ing:
                    parts.append(f"<li><label><input type='checkbox'> {html.escape(clean_ing)}</label></li>")
            parts.append("</ul></section>")

        if steps:
            parts.append("<section class='pg-instructions'><h2>Instructions</h2><ol class='pg-steps'>")
            for step in steps:
                if step.startswith("__SECTION__:"):
                    sec_name = step.split(":", 1)[1]
                    parts.append(f"</ol><h3>{html.escape(sec_name)}</h3><ol class='pg-steps'>")
                else:
                    parts.append(f"<li>{html.escape(step)}</li>")
            parts.append("</ol></section>")

        return title, sanitize_html("\n".join(parts))
    return None


_AUTH_WALL_DOMAINS = {
    "gemini.google.com",
    "chatgpt.com",
    "chat.openai.com",
    "claude.ai",
    "docs.google.com",
    "sheets.google.com",
    "slides.google.com",
    "mail.google.com",
    "notion.so",
    "www.notion.so",
}


def absolutize_urls(soup: BeautifulSoup, base_url: str) -> None:
    """Resolve relative links and lazy-loaded images, which the sanitizer would otherwise drop."""
    for img in soup.find_all("img"):
        src = str(img.get("src") or "")
        lazy = next((str(img[a]) for a in ("data-src", "data-lazy-src", "data-original") if img.get(a)), "")
        if lazy and (not src or src.startswith("data:")):
            src = lazy
        if src and not src.startswith("data:"):
            src = urljoin(base_url, src)
        img["src"] = src
    for a in soup.find_all("a", href=True):
        a["href"] = urljoin(base_url, str(a["href"]))


_CLUTTER_RE = re.compile(
    r"\b(comment|sidebar|cookie|banner|popup|modal|share|social|newsletter|promo|advert|ad-)\b", re.I
)


def drop_clutter(soup: BeautifulSoup) -> None:
    """Remove obvious ad/comment/share containers."""
    for el in soup.find_all(True):
        # Children of a removed container are already gone; page wrappers often carry classes like "has-sidebar"
        if el.decomposed or el.name in ("html", "body", "main", "article"):
            continue
        if _CLUTTER_RE.search(" ".join(el.get("class") or []) + " " + str(el.get("id", ""))):
            el.decompose()


def fetch_url(url: str) -> DocumentPayload:
    """Fetch a web page and extract clean reader-mode content (recipe-aware)."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// URLs are supported.")

    host = (parsed.hostname or "").lower()
    if host in _AUTH_WALL_DOMAINS:
        raise ValueError(
            f"{host} requires login/JavaScript. Copy the text directly (Ctrl+C) and click Clipboard, or use Region / OCR."
        )

    resp = requests.get(
        url,
        headers={"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        timeout=12,
        stream=True,
    )
    resp.raise_for_status()
    ctype = resp.headers.get("Content-Type", "").lower()
    if ctype and not any(kind in ctype for kind in ("html", "xml", "text/")):
        raise ValueError(f"That link is a {ctype.split(';')[0]} file, not a web page. Download it and use File instead.")

    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        total += len(chunk)
        if total > _MAX_FETCH_BYTES:
            break
        chunks.append(chunk)
    # Without an explicit charset, requests assumes Latin-1 and garbles UTF-8 pages; let the parser detect it
    charset = resp.encoding if "charset=" in ctype else None
    soup = BeautifulSoup(b"".join(chunks), "lxml", from_encoding=charset)
    absolutize_urls(soup, resp.url)

    # 1. Prefer Schema.org Recipe JSON-LD
    recipe = extract_recipe_from_soup(soup)
    if recipe:
        title, rec_html = recipe
        plain = BeautifulSoup(rec_html, "lxml").get_text("\n").strip()
        return DocumentPayload(
            kind="html",
            title=title[:80],
            html=rec_html,
            raw_text=plain,
            source=url,
            suggested_preset="recipe",
        )

    # 2. Fallback: reader-mode strip & main/article extraction
    page_title = (soup.title.string.strip() if soup.title and soup.title.string else parsed.netloc)
    for tag in soup.find_all(["script", "style", "nav", "footer", "aside", "noscript", "iframe", "form", "header"]):
        tag.decompose()

    drop_clutter(soup)

    container = soup.find("article") or soup.find("main") or soup.body or soup
    cleaned = sanitize_html(str(container))
    if not cleaned.strip():
        cleaned = f"<p>{html.escape(soup.get_text(' ').strip())}</p>"
    if "<h1" not in cleaned.lower():
        cleaned = f"<h1>{html.escape(page_title)}</h1>\n{cleaned}"

    plain = BeautifulSoup(cleaned, "lxml").get_text("\n").strip()
    if len(plain) < 160 and re.search(r"\b(sign in|log in|enable javascript|access denied)\b", plain, re.I):
        raise ValueError(
            "This page appears to require login or JavaScript. Copy the text directly (Ctrl+C) and click Clipboard, or use Region / OCR."
        )
    return DocumentPayload(
        kind="html",
        title=page_title[:80],
        html=cleaned,
        raw_text=plain,
        source=url,
    )


def parse_page_spec(spec: str, total_pages: int) -> list[int]:
    """Parse '1, 3-5' into sorted 0-based page indices within [0, total_pages)."""
    if total_pages <= 0:
        return []
    spec = (spec or "").strip()
    if not spec or spec.lower() == "all":
        return list(range(total_pages))
    indices: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            try:
                a = max(1, int(a_s.strip())) if a_s.strip() else 1
                b = min(total_pages, int(b_s.strip())) if b_s.strip() else total_pages
                for p in range(a, b + 1):
                    indices.add(p - 1)
            except ValueError:
                continue
        else:
            try:
                p = int(part)
                if 1 <= p <= total_pages:
                    indices.add(p - 1)
            except ValueError:
                continue
    return sorted(indices) if indices else [0]


def render_pdf_pages(path: str, page_spec: str = "all", dpi: int = 150) -> list[dict[str, Any]]:
    """Render selected PDF pages to base64 PNGs using pymupdf."""
    import pymupdf

    pages_out: list[dict[str, Any]] = []
    with pymupdf.open(path) as doc:
        indices = parse_page_spec(page_spec, len(doc))
        mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
        for idx in indices:
            page = doc[idx]
            pix = page.get_pixmap(matrix=mat, alpha=False)
            b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
            pages_out.append({
                "page_num": idx + 1,
                "width": pix.width,
                "height": pix.height,
                "b64": b64,
            })
    return pages_out


def extract_pdf_text_html(path: str, page_spec: str = "all") -> tuple[str, str]:
    """Extract readable text from a PDF as (html, raw_text)."""
    import pymupdf

    chunks: list[str] = []
    with pymupdf.open(path) as doc:
        indices = parse_page_spec(page_spec, len(doc))
        for idx in indices:
            chunks.append(doc[idx].get_text("text").strip())
    raw = "\n\n".join(c for c in chunks if c)
    return _text_to_html(raw), raw


def load_file(path_str: str) -> DocumentPayload:
    """Load an image, PDF, Markdown, TXT, or HTML file into a DocumentPayload."""
    p = Path(path_str).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")

    ext = p.suffix.lower()
    if ext in _IMAGE_EXTS:
        img = Image.open(p)
        img = ImageOps.exif_transpose(img)
        return DocumentPayload(
            kind="image",
            title=p.stem[:80],
            image_b64=_img_to_b64(img, "PNG"),
            source="file",
            source_path=str(p),
            meta={"width": img.width, "height": img.height},
        )

    if ext == ".pdf":
        import pymupdf

        with pymupdf.open(str(p)) as doc:
            total = len(doc)
        pages = render_pdf_pages(str(p), "all" if total <= 8 else "1-8")
        return DocumentPayload(
            kind="pdf",
            title=p.stem[:80],
            source="file",
            source_path=str(p),
            meta={
                "total_pages": total,
                "page_spec": "all" if total <= 8 else "1-8",
                "pages": pages,
            },
        )

    if ext in _HTML_EXTS:
        raw = p.read_text(encoding="utf-8", errors="replace")
        cleaned = sanitize_html(raw)
        plain = BeautifulSoup(cleaned, "lxml").get_text("\n").strip()
        return DocumentPayload(
            kind="html",
            title=p.stem[:80],
            html=cleaned,
            raw_text=plain,
            source="file",
            source_path=str(p),
        )

    # Markdown or plain text fallback
    raw = p.read_text(encoding="utf-8", errors="replace")
    if ext in _MD_EXTS:
        rendered = sanitize_html(md_lib.markdown(raw, extensions=["extra", "tables", "sane_lists"]))
    else:
        rendered = _text_to_html(raw)
    return DocumentPayload(
        kind="html",
        title=p.stem[:80],
        html=rendered,
        raw_text=raw,
        source="file",
        source_path=str(p),
    )


def auto_trim(img: Image.Image, tolerance: int = 16) -> Image.Image:
    """Crop uniform outer border matching the top-left corner pixel."""
    rgb = img.convert("RGB")
    bg_color = rgb.getpixel((0, 0))
    bg = Image.new("RGB", rgb.size, bg_color)
    diff = ImageChops.difference(rgb, bg).convert("L")
    mask = diff.point(lambda x: 255 if x > tolerance else 0)
    bbox = mask.getbbox()
    if not bbox:
        return img
    # Keep a tiny 4px breathing pad
    pad = 4
    left = max(0, bbox[0] - pad)
    top = max(0, bbox[1] - pad)
    right = min(img.width, bbox[2] + pad)
    bottom = min(img.height, bbox[3] + pad)
    return img.crop((left, top, right, bottom))


def invert_dark_mode(img: Image.Image) -> Image.Image:
    """Invert RGB channels (preserving alpha) so dark-mode screenshots print cleanly."""
    if img.mode == "RGBA":
        r, g, b, a = img.split()
        inv = ImageOps.invert(Image.merge("RGB", (r, g, b)))
        return Image.merge("RGBA", (*inv.split(), a))
    return ImageOps.invert(img.convert("RGB"))


def whiteboard_clean(img: Image.Image) -> Image.Image:
    """Brighten gray/off-white backgrounds and boost text crispness for ink saving."""
    rgb = img.convert("RGB")
    rgb = ImageOps.autocontrast(rgb, cutoff=1)
    rgb = ImageEnhance.Brightness(rgb).enhance(1.12)
    rgb = ImageEnhance.Contrast(rgb).enhance(1.38)
    rgb = rgb.filter(ImageFilter.SHARPEN)
    # Snap near-white pixels to pure white
    def _snap(v: int) -> int:
        return 255 if v > 232 else v
    return rgb.point(_snap)


def transform_image_b64(b64: str, ops: dict[str, Any]) -> dict[str, Any]:
    """Apply requested Pillow cleanup operations to a base64 image."""
    img = _b64_to_img(b64)
    if ops.get("trim"):
        img = auto_trim(img)
    if ops.get("invert"):
        img = invert_dark_mode(img)
    if ops.get("whiteboard"):
        img = whiteboard_clean(img)
    rotate = int(ops.get("rotate", 0) or 0) % 360
    if rotate:
        img = img.rotate(-rotate, expand=True)
    return {
        "image_b64": _img_to_b64(img, "PNG"),
        "width": img.width,
        "height": img.height,
    }
