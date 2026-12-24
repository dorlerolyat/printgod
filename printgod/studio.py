"""PyQt6 + QtWebEngine WYSIWYG PrintGod Studio window."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PyQt6.QtCore import (
    QMarginsF,
    QObject,
    QSizeF,
    QThread,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QIcon, QPageLayout, QPageSize
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QFileDialog, QMainWindow

from .ai import AiRun, detect_backends, list_models, run_ai_zhuzh
from .capture import (
    DocumentPayload,
    capture_clipboard,
    capture_region,
    extract_pdf_text_html,
    fetch_url,
    load_file,
    ocr_image_bytes,
    render_pdf_pages,
    transform_image_b64,
    _text_to_html,
)
from .printers import PAPER_DIMENSIONS_IN, list_printers, print_pdf
from .scroll import ScrollCaptureHUD, copy_pil_to_clipboard, select_region_geometry
from .settings import load_settings, save_settings
from .theme import load_theme

WEB_DIR = Path(__file__).resolve().parent / "web"


def list_system_fonts() -> list[str]:
    try:
        proc = subprocess.run(
            ["fc-list", ":", "family"],
            capture_output=True,
            text=True,
            timeout=3.0,
            shell=False,
        )
        if proc.returncode != 0:
            return []
        seen: set[str] = set()
        for line in proc.stdout.splitlines():
            for fam in line.split(","):
                f = fam.strip()
                if f:
                    seen.add(f)
        return sorted(seen, key=str.lower)
    except Exception:
        return []


def build_page_layout(options: dict[str, Any]) -> QPageLayout:
    paper = str(options.get("paper_size", "Letter")).strip()
    w_in, h_in = PAPER_DIMENSIONS_IN.get(paper, (8.5, 11.0))
    orientation_str = str(options.get("orientation", "portrait")).lower()
    orientation = (
        QPageLayout.Orientation.Landscape
        if orientation_str == "landscape"
        else QPageLayout.Orientation.Portrait
    )
    page_size = QPageSize(QSizeF(w_in, h_in), QPageSize.Unit.Inch, paper)
    margin_in = 0.0 if options.get("borderless") else max(0.0, float(options.get("margin_in", 0.5) if options.get("margin_in") is not None else 0.5))
    margins = QMarginsF(margin_in, margin_in, margin_in, margin_in)
    layout = QPageLayout(page_size, orientation, margins, QPageLayout.Unit.Inch)
    layout.setMode(QPageLayout.Mode.StandardMode if margin_in > 0 else QPageLayout.Mode.FullPageMode)
    return layout


class _Worker(QThread):
    done = pyqtSignal(dict)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            res = self._fn(*self._args, **self._kwargs)
            if isinstance(res, dict):
                self.done.emit(res)
            else:
                self.done.emit({"ok": True, "data": res})
        except Exception as exc:
            self.done.emit({"ok": False, "error": str(exc)})


class StudioBridge(QObject):
    aiFinished = pyqtSignal(str)
    aiModelsReady = pyqtSignal(str)
    urlFinished = pyqtSignal(str)
    regionFinished = pyqtSignal(str)
    scrollFinished = pyqtSignal(str)
    exportFinished = pyqtSignal(str)
    fileDropped = pyqtSignal(str)

    def __init__(self, window: "PrintGodWindow", payload: DocumentPayload, startup_error: str = ""):
        super().__init__(window)
        self._win = window
        self._payload = payload
        self._startup_error = startup_error
        self._workers: list[_Worker] = []
        self._ai_run: AiRun | None = None
        self._pdf_page: QWebEnginePage | None = None
        self._pdf_tmp_html: str | None = None
        self._scroll_hud: ScrollCaptureHUD | None = None
        self._presets_css = (WEB_DIR / "presets.css").read_text(encoding="utf-8")

    def _spawn(self, fn, callback, *args, **kwargs) -> None:
        w = _Worker(fn, *args, **kwargs)
        self._workers.append(w)

        def _cleanup() -> None:
            if w in self._workers:
                self._workers.remove(w)
            w.deleteLater()

        w.done.connect(callback)
        w.finished.connect(_cleanup)  # not `done`: the thread is still running when that fires
        w.start()

    def _cleanup_pdf_tmp(self) -> None:
        if self._pdf_tmp_html:
            try:
                os.unlink(self._pdf_tmp_html)
            except OSError:
                pass
            self._pdf_tmp_html = None

    def shutdown(self) -> None:
        """Stop background work so closing the window never leaves an AI process behind."""
        self._cleanup_pdf_tmp()
        if self._ai_run is not None:
            self._ai_run.cancel()
            self._ai_run = None
        for w in list(self._workers):
            w.done.disconnect()
            w.finished.disconnect()
            if not w.wait(1500):
                w.terminate()
                w.wait(500)

    @pyqtSlot(result=str)
    def getInitialState(self) -> str:
        printers = [p.to_dict() for p in list_printers()]
        backends = detect_backends()
        settings = load_settings()
        saved_backend = (settings.get("ai") or {}).get("backend", "")
        default_backend = saved_backend if saved_backend in backends else (backends[0] if backends else "")
        state = {
            "payload": self._payload.to_dict(),
            "startupError": self._startup_error,
            "printers": printers,
            "paperDimensions": PAPER_DIMENSIONS_IN,
            "fonts": list_system_fonts(),
            "aiBackends": backends,
            "defaultAiBackend": default_backend,
            "settings": settings,
            "theme": load_theme(),
            "presetsCss": self._presets_css,
        }
        return json.dumps(state)

    @pyqtSlot(result=str)
    def refreshPrinters(self) -> str:
        return json.dumps([p.to_dict() for p in list_printers()])

    @pyqtSlot(str)
    def getAiModels(self, backend: str) -> None:
        """List models off-thread (the Gemini CLI fetches its list over the network)."""
        self._spawn(
            list_models,
            lambda res: self.aiModelsReady.emit(json.dumps({**res, "backend": backend})),
            backend,
        )

    @pyqtSlot(str)
    def saveSettings(self, patch_json: str) -> None:
        try:
            save_settings(json.loads(patch_json))
        except (OSError, ValueError) as exc:
            print(f"printgod: could not save settings: {exc}", file=sys.stderr)

    @pyqtSlot(bool)
    def captureRegion(self, ocr_mode: bool) -> None:
        # Hide studio briefly so slurp/grim captures the desktop underneath
        self._win.hide()

        def _do_capture() -> None:
            try:
                res = capture_region(ocr_mode=ocr_mode)
            except Exception as exc:
                res = None
                err = str(exc)
            else:
                err = ""
            self._win.show()
            self._win.raise_()
            self._win.activateWindow()
            if res is not None:
                self._payload = res
                self.regionFinished.emit(json.dumps({"ok": True, "payload": res.to_dict()}))
            elif err:
                self.regionFinished.emit(json.dumps({"ok": False, "error": err}))
            else:
                self.regionFinished.emit(json.dumps({"ok": False, "cancelled": True}))

        QTimer.singleShot(220, _do_capture)

    @pyqtSlot()
    def captureScroll(self) -> None:
        self._win.hide()

        def _start_scroll() -> None:
            sel = select_region_geometry()
            if sel is None:
                self._win.show()
                self._win.raise_()
                self._win.activateWindow()
                self.scrollFinished.emit(json.dumps({"ok": False, "cancelled": True}))
                return
            geom, rect = sel
            hud = ScrollCaptureHUD(geom, rect)
            self._scroll_hud = hud

            def _on_done(payload) -> None:
                self._scroll_hud = None
                self._win.show()
                self._win.raise_()
                self._win.activateWindow()
                if payload is not None:
                    self._payload = payload
                    self.scrollFinished.emit(json.dumps({"ok": True, "payload": payload.to_dict()}))
                else:
                    self.scrollFinished.emit(json.dumps({"ok": False, "cancelled": True}))

            hud.finished.connect(_on_done)
            hud.show()

        QTimer.singleShot(220, _start_scroll)

    @pyqtSlot(str, result=str)
    def copyImagePng(self, b64: str) -> str:
        from .capture import _b64_to_img

        try:
            img = _b64_to_img(b64)
            ok = copy_pil_to_clipboard(img)
            return json.dumps({"ok": ok, "error": "" if ok else "wl-copy failed"})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str, str, result=str)
    def saveImagePng(self, b64: str, title: str) -> str:
        from .capture import _b64_to_img

        try:
            safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in (title or "screenshot")).strip() or "screenshot"
            dest, _ = QFileDialog.getSaveFileName(
                self._win,
                "Save PNG",
                str(Path.home() / "Pictures" / f"{safe}.png"),
                "PNG Image (*.png)",
            )
            if not dest:
                return json.dumps({"ok": False, "cancelled": True})
            if not dest.lower().endswith(".png"):
                dest += ".png"
            img = _b64_to_img(b64)
            img.save(dest, format="PNG")
            return json.dumps({"ok": True, "path": dest})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(result=str)
    def loadClipboard(self) -> str:
        try:
            res = capture_clipboard()
            self._payload = res
            return json.dumps({"ok": True, "payload": res.to_dict()})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str)
    def fetchUrl(self, url: str) -> None:
        def _run() -> dict[str, Any]:
            res = fetch_url(url)
            return {"ok": True, "payload": res.to_dict()}

        def _done(data: dict[str, Any]) -> None:
            self.urlFinished.emit(json.dumps(data))

        self._spawn(_run, _done)

    @pyqtSlot(result=str)
    def openFileDialog(self) -> str:
        path, _ = QFileDialog.getOpenFileName(
            self._win,
            "Open File to Print",
            str(Path.home()),
            "Supported Files (*.png *.jpg *.jpeg *.webp *.bmp *.pdf *.md *.markdown *.txt *.html *.htm);;All Files (*)",
        )
        if not path:
            return json.dumps({"ok": False, "cancelled": True})
        return self.openFilePath(path)

    @pyqtSlot(str, result=str)
    def openFilePath(self, path: str) -> str:
        try:
            clean = path.strip()
            if clean.startswith("file://"):
                clean = QUrl(clean).toLocalFile()
            res = load_file(clean)
            self._payload = res
            return json.dumps({"ok": True, "payload": res.to_dict()})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str, str, result=str)
    def transformImage(self, b64: str, ops_json: str) -> str:
        try:
            ops = json.loads(ops_json) if ops_json else {}
            out = transform_image_b64(b64, ops)
            return json.dumps({"ok": True, **out})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str, result=str)
    def ocrImage(self, b64: str) -> str:
        import base64

        try:
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64)
            text = ocr_image_bytes(raw)
            if not text:
                return json.dumps({"ok": False, "error": "No readable text detected in image."})
            return json.dumps({"ok": True, "html": _text_to_html(text), "raw_text": text})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str, str, result=str)
    def setPdfPages(self, path: str, page_spec: str) -> str:
        try:
            pages = render_pdf_pages(path, page_spec)
            return json.dumps({"ok": True, "pages": pages, "page_spec": page_spec})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str, str, result=str)
    def extractPdfText(self, path: str, page_spec: str) -> str:
        try:
            html_out, raw = extract_pdf_text_html(path, page_spec)
            if not raw.strip():
                return json.dumps({"ok": False, "error": "No selectable text found in PDF."})
            return json.dumps({"ok": True, "html": html_out, "raw_text": raw})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    @pyqtSlot(str)
    def runAiZhuzh(self, request_json: str) -> None:
        req = json.loads(request_json)
        run = AiRun()
        self._ai_run = run

        def _done(res: dict[str, Any]) -> None:
            if self._ai_run is run:  # otherwise it was cancelled and already reported
                self._ai_run = None
                self.aiFinished.emit(json.dumps(res))

        self._spawn(
            run_ai_zhuzh,
            _done,
            req["backend"],
            req.get("mode", ""),
            req.get("custom", ""),
            req.get("html", ""),
            model=req.get("model", ""),
            effort=req.get("effort", ""),
            run=run,
        )

    @pyqtSlot()
    def cancelAi(self) -> None:
        if self._ai_run is not None:
            self._ai_run.cancel()
            self._ai_run = None
            self.aiFinished.emit(json.dumps({"ok": False, "cancelled": True}))

    def _render_pdf(self, print_html: str, options: dict[str, Any], out_path: str, on_done) -> None:
        if self._pdf_page is not None:
            self._pdf_page.deleteLater()
        self._cleanup_pdf_tmp()

        page = QWebEnginePage(self._win)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.PrintElementBackgrounds, True)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        self._pdf_page = page

        # Write HTML to a temp file and load via file:// URL so large embedded images
        # do not hit QtWebEngine/Chromium's 2 MB data-URL limit in setHtml().
        fd, tmp_html = tempfile.mkstemp(prefix="printgod-render-", suffix=".html")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(print_html)
        except OSError:
            try:
                os.unlink(tmp_html)
            except OSError:
                pass
            on_done(out_path, False)
            return
        self._pdf_tmp_html = tmp_html

        layout = build_page_layout(options)
        finished = {"done": False}

        def _finish(file_path: str, success: bool) -> None:
            if finished["done"]:
                return
            finished["done"] = True
            self._cleanup_pdf_tmp()
            on_done(file_path, success)

        def _on_pdf_written(file_path: str, success: bool) -> None:
            _finish(file_path, success)

        def _on_loaded(ok: bool) -> None:
            if not ok:
                _finish(out_path, False)
                return
            # Give layout/fonts one tick to settle
            QTimer.singleShot(80, lambda: page.printToPdf(out_path, layout))

        page.pdfPrintingFinished.connect(_on_pdf_written)
        page.loadFinished.connect(_on_loaded)
        page.setUrl(QUrl.fromLocalFile(tmp_html))

    @pyqtSlot(str, str)
    def printDocument(self, print_html: str, options_json: str) -> None:
        options = json.loads(options_json) if options_json else {}
        fd, tmp_path = tempfile.mkstemp(prefix="printgod-", suffix=".pdf")
        os.close(fd)

        def _done(file_path: str, success: bool) -> None:
            try:
                if not success:
                    self.exportFinished.emit(json.dumps({"ok": False, "action": "print", "error": "Failed to render PDF."}))
                    return
                res = print_pdf(file_path, options)
                self.exportFinished.emit(json.dumps({"action": "print", **res}))
            finally:
                try:
                    os.unlink(file_path)
                except OSError:
                    pass

        self._render_pdf(print_html, options, tmp_path, _done)

    @pyqtSlot(str, str)
    def savePdf(self, print_html: str, options_json: str) -> None:
        options = json.loads(options_json) if options_json else {}
        safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in str(options.get("title", "printgod"))).strip() or "printgod"
        dest, _ = QFileDialog.getSaveFileName(
            self._win,
            "Save PDF",
            str(Path.home() / f"{safe_title}.pdf"),
            "PDF Document (*.pdf)",
        )
        if not dest:
            self.exportFinished.emit(json.dumps({"ok": False, "action": "save", "cancelled": True}))
            return
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"

        def _done(file_path: str, success: bool) -> None:
            if success:
                self.exportFinished.emit(json.dumps({"ok": True, "action": "save", "path": file_path}))
            else:
                self.exportFinished.emit(json.dumps({"ok": False, "action": "save", "error": "Failed to save PDF."}))

        self._render_pdf(print_html, options, dest, _done)


class _StudioPage(QWebEnginePage):
    """Block accidental navigation away from studio.html when clicking links in scraped content."""

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if is_main_frame and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            return False
        if is_main_frame and url.scheme() not in ("file", "data", "about"):
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class PrintGodWindow(QMainWindow):
    def __init__(self, payload: DocumentPayload, startup_error: str = ""):
        super().__init__()
        self.setWindowTitle("PrintGod")
        self.setWindowIcon(QIcon.fromTheme("printer"))
        self.resize(1340, 880)
        self.setAcceptDrops(True)

        self.view = QWebEngineView(self)
        self.view.setPage(_StudioPage(self.view))
        self.view.setAcceptDrops(False)  # Let QMainWindow handle file drops reliably
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)

        self.bridge = StudioBridge(self, payload, startup_error=startup_error)
        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("printgod", self.bridge)
        self.view.page().setWebChannel(self.channel)

        self.setCentralWidget(self.view)
        self.view.setUrl(QUrl.fromLocalFile(str(WEB_DIR / "studio.html")))

    def closeEvent(self, event) -> None:
        self.bridge.shutdown()
        super().closeEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local:
                self.bridge.fileDropped.emit(local)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


def launch_studio(payload: DocumentPayload, startup_error: str = "") -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PrintGod")
    app.setDesktopFileName("printgod")
    win = PrintGodWindow(payload, startup_error=startup_error)
    win.show()
    return app.exec()
