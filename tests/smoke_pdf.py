"""Offscreen smoke test: render a styled recipe HTML to a 1-page Letter PDF via QtWebEngine."""

import sys
from pathlib import Path
from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from printgod.studio import build_page_layout  # noqa: E402

OUT_PDF = "/tmp/printgod-smoke.pdf"
PRESETS_CSS = (ROOT / "printgod/web/presets.css").read_text(encoding="utf-8")

HTML = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
@page {{ size: 8.5in 11in; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
{PRESETS_CSS}
</style></head>
<body>
<div class="pg-doc preset-recipe" style="--pg-font-size: 16pt; --pg-line-height: 1.42; --pg-cols: 1;">
  <header class="pg-recipe-header">
    <h1>Quick Garlic Pasta</h1>
    <div class="pg-meta-row">
      <span class="pg-pill"><strong>Prep:</strong> 5 min</span>
      <span class="pg-pill"><strong>Cook:</strong> 15 min</span>
      <span class="pg-pill"><strong>Yield:</strong> 4 servings</span>
    </div>
  </header>
  <section class="pg-ingredients">
    <h2>Ingredients</h2>
    <ul class="pg-checklist">
      <li><label><input type="checkbox"> 1 lb spaghetti</label></li>
      <li><label><input type="checkbox"> 4 cloves garlic, thinly sliced</label></li>
      <li><label><input type="checkbox"> 3 tbsp olive oil</label></li>
    </ul>
  </section>
  <section class="pg-instructions">
    <h2>Instructions</h2>
    <ol class="pg-steps">
      <li>Boil salted water and cook spaghetti until al dente.</li>
      <li>Saute garlic gently in olive oil until fragrant.</li>
      <li>Toss pasta with garlic oil and a splash of pasta water.</li>
    </ol>
  </section>
</div>
</body></html>"""


def main() -> int:
    app = QApplication(sys.argv)
    page = QWebEnginePage()
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.PrintElementBackgrounds, True)
    layout = build_page_layout({"paper_size": "Letter", "orientation": "portrait", "margin_in": 0.5})
    result = {"ok": False}

    def on_pdf(path: str, ok: bool) -> None:
        result["ok"] = ok
        print(f"PDF written: {path} ok={ok}")
        app.quit()

    def on_load(ok: bool) -> None:
        if not ok:
            print("loadFinished=False")
            app.quit()
            return
        QTimer.singleShot(80, lambda: page.printToPdf(OUT_PDF, layout))

    page.pdfPrintingFinished.connect(on_pdf)
    page.loadFinished.connect(on_load)
    QTimer.singleShot(15000, app.quit)
    page.setHtml(HTML, QUrl("https://printgod.local/"))
    app.exec()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
