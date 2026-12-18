"""Allowlist HTML sanitizer for untrusted clipboard, web, and AI HTML."""

from __future__ import annotations

import re
from bs4 import BeautifulSoup, Comment, Tag

ALLOWED_TAGS = {
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "br", "hr", "div", "span",
    "section", "header", "footer", "article", "aside", "main", "nav",
    "ul", "ol", "li", "dl", "dt", "dd",
    "blockquote", "pre", "code", "kbd", "samp",
    "strong", "b", "em", "i", "u", "s", "del", "ins",
    "small", "sub", "sup", "mark", "abbr", "time", "cite", "q",
    "figure", "figcaption", "img",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col",
    "a", "label", "input",
}

DROP_CONTENT_TAGS = {
    "script", "style", "iframe", "frame", "frameset", "object", "embed",
    "applet", "noscript", "template", "svg", "math", "canvas", "audio",
    "video", "source", "track", "form", "button", "select", "textarea",
}

ALLOWED_ATTRS = {
    "*": {"class", "title", "dir", "lang"},
    "a": {"href"},
    "img": {"src", "alt", "width", "height"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
    "col": {"span"},
    "colgroup": {"span"},
    "ol": {"start", "type"},
    "time": {"datetime"},
    "input": {"type", "checked", "disabled"},
    "label": {"for"},
}

SAFE_STYLE_PROPS = {
    "text-align", "font-weight", "font-style", "text-decoration",
    "color", "background-color", "border", "border-left", "border-bottom",
    "border-top", "border-right", "padding", "margin", "width", "max-width",
    "column-count", "grid-template-columns", "display", "gap",
}

_SAFE_SRC_RE = re.compile(r"^(https?://|data:image/(png|jpeg|jpg|webp|gif);base64,)", re.I)
_SAFE_HREF_RE = re.compile(r"^(https?://|mailto:|#)", re.I)
_DANGEROUS_CSS_RE = re.compile(r"(expression|javascript:|vbscript:|url\s*\(|@import)", re.I)
_CLASS_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def _clean_style(raw: str) -> str:
    if not raw or _DANGEROUS_CSS_RE.search(raw):
        return ""
    kept: list[str] = []
    for part in raw.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop_l = prop.strip().lower()
        val_s = val.strip()
        if prop_l in SAFE_STYLE_PROPS and val_s and len(val_s) <= 120:
            if not _DANGEROUS_CSS_RE.search(val_s):
                kept.append(f"{prop_l}: {val_s}")
    return "; ".join(kept)


def sanitize_html(raw_html: str) -> str:
    """Return sanitized HTML fragment safe to inject into the print document."""
    if not raw_html:
        return ""

    soup = BeautifulSoup(raw_html, "lxml")

    # Remove comments and dangerous subtrees first
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()

    for tag_name in DROP_CONTENT_TAGS:
        for el in soup.find_all(tag_name):
            el.decompose()

    body = soup.body if soup.body else soup

    for el in list(body.find_all(True)):
        if not isinstance(el, Tag):
            continue
        name = el.name.lower()
        if name not in ALLOWED_TAGS:
            el.unwrap()
            continue

        # Restrict <input> strictly to checkboxes
        if name == "input":
            if str(el.get("type", "")).lower() != "checkbox":
                el.decompose()
                continue

        allowed = ALLOWED_ATTRS["*"] | ALLOWED_ATTRS.get(name, set())
        new_attrs: dict[str, object] = {}

        for attr, val in list(el.attrs.items()):
            attr_l = attr.lower()
            if attr_l.startswith("on"):
                continue
            if attr_l == "style":
                cleaned = _clean_style(str(val))
                if cleaned:
                    new_attrs["style"] = cleaned
                continue
            if attr_l not in allowed:
                continue

            if attr_l == "class":
                classes = val if isinstance(val, list) else str(val).split()
                safe_cls = [c for c in classes if _CLASS_RE.match(str(c))]
                if safe_cls:
                    new_attrs["class"] = safe_cls
            elif attr_l == "src":
                src = str(val).strip()
                if _SAFE_SRC_RE.match(src):
                    new_attrs["src"] = src
            elif attr_l == "href":
                href = str(val).strip()
                if _SAFE_HREF_RE.match(href):
                    new_attrs["href"] = href
            elif attr_l in {"checked", "disabled"}:
                new_attrs[attr_l] = attr_l
            else:
                text_val = str(val).strip()
                if len(text_val) <= 500:
                    new_attrs[attr_l] = text_val

        el.attrs = new_attrs

        # Drop <img> without a valid src
        if name == "img" and "src" not in el.attrs:
            el.decompose()

    return "".join(str(child) for child in body.contents).strip()
