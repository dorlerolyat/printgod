"""Scrolling screenshot capture and numpy overlap stitcher for Wayland/Hyprland."""

from __future__ import annotations

import base64
import io
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from .capture import DocumentPayload


def _to_small_gray(rgb: np.ndarray, max_w: int = 260) -> np.ndarray:
    h, w = rgb.shape[:2]
    step_x = max(1, w // max_w)
    sub = rgb[:, ::step_x, :]
    # Fast luminance approximation
    return (
        0.299 * sub[:, :, 0].astype(np.float32)
        + 0.587 * sub[:, :, 1].astype(np.float32)
        + 0.114 * sub[:, :, 2].astype(np.float32)
    )


@dataclass
class MatchResult:
    status: str  # "ok" | "unchanged" | "no_overlap"
    delta_y: int = 0
    sticky_top: int = 0
    sticky_bot: int = 0
    mad: float = 999.0


def match_scroll_delta(prev_rgb: np.ndarray, curr_rgb: np.ndarray) -> MatchResult:
    """Find downward scroll offset (delta_y) between two equal-sized RGB frames,
    automatically ignoring unchanged sticky headers and footers.
    """
    if prev_rgb.shape != curr_rgb.shape:
        return MatchResult(status="no_overlap")

    h = prev_rgb.shape[0]
    if h < 60:
        return MatchResult(status="no_overlap")

    g1 = _to_small_gray(prev_rgb)
    g2 = _to_small_gray(curr_rgb)

    row_diff = np.abs(g2 - g1).mean(axis=1)
    if float(row_diff.mean()) < 1.2:
        return MatchResult(status="unchanged")

    # Detect unchanged sticky header (top) and sticky footer (bottom)
    max_top = int(h * 0.30)
    max_bot = int(h * 0.25)

    sticky_top = 0
    while sticky_top < max_top and row_diff[sticky_top] < 2.2:
        sticky_top += 1

    sticky_bot = 0
    while sticky_bot < max_bot and row_diff[h - 1 - sticky_bot] < 2.2:
        sticky_bot += 1

    # Ignore tiny 1-4px border matches
    if sticky_top < 6:
        sticky_top = 0
    if sticky_bot < 6:
        sticky_bot = 0

    a = g1[sticky_top : h - sticky_bot]
    b = g2[sticky_top : h - sticky_bot]
    m = a.shape[0]
    if m < 60:
        return MatchResult(status="no_overlap")

    min_d = max(12, int(m * 0.03))
    min_ov = max(36, int(m * 0.12))
    max_d = m - min_ov
    if max_d <= min_d:
        return MatchResult(status="no_overlap")

    def score_offset(d: int) -> tuple[float, float]:
        ov_a = a[d:m]
        ov_b = b[0 : m - d]
        mad = float(np.abs(ov_a - ov_b).mean())
        std_a = float(ov_a.std())
        std_b = float(ov_b.std())
        if std_a < 3.0 or std_b < 3.0:
            return mad + 30.0, 0.0
        va = ov_a - ov_a.mean()
        vb = ov_b - ov_b.mean()
        corr = float((va * vb).mean() / (std_a * std_b + 1e-6))
        # Combined cost: low MAD and high correlation win
        cost = mad + (1.0 - max(0.0, corr)) * 40.0
        return cost, corr

    # Coarse search
    step = 4 if (max_d - min_d) > 80 else 2
    coarse: list[tuple[float, int]] = []
    for d in range(min_d, max_d + 1, step):
        cost, _ = score_offset(d)
        coarse.append((cost, d))
    coarse.sort(key=lambda x: x[0])

    # Fine 1px refinement around top 3 coarse candidates
    best_cost = 999.0
    best_corr = 0.0
    best_d = 0
    checked: set[int] = set()
    for _, cand_d in coarse[:3]:
        lo = max(min_d, cand_d - step - 2)
        hi = min(max_d, cand_d + step + 2)
        for d in range(lo, hi + 1):
            if d in checked:
                continue
            checked.add(d)
            cost, corr = score_offset(d)
            if cost < best_cost:
                best_cost = cost
                best_corr = corr
                best_d = d

    if best_corr < 0.85 or best_cost > 14.0 or best_d < min_d:
        return MatchResult(status="no_overlap", mad=best_cost)

    return MatchResult(
        status="ok",
        delta_y=best_d,
        sticky_top=sticky_top,
        sticky_bot=sticky_bot,
        mad=best_cost,
    )


class ScrollStitcher:
    """Incrementally stitches scrolled viewport frames with undo support."""

    def __init__(self) -> None:
        self._frames: list[np.ndarray] = []
        self._steps: list[MatchResult] = []  # len == max(0, len(_frames) - 1)

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def last_frame(self) -> np.ndarray | None:
        return self._frames[-1] if self._frames else None

    def add_frame(self, img: Image.Image) -> dict[str, Any]:
        rgb = np.asarray(img.convert("RGB"))
        if not self._frames:
            self._frames.append(rgb)
            return {
                "ok": True,
                "status": "first",
                "frames": 1,
                "width": rgb.shape[1],
                "height": rgb.shape[0],
            }

        res = match_scroll_delta(self._frames[-1], rgb)
        if res.status == "unchanged":
            return {"ok": False, "status": "unchanged"}
        if res.status != "ok":
            return {"ok": False, "status": "no_overlap", "mad": res.mad}

        self._frames.append(rgb)
        self._steps.append(res)
        w, h = self.dimensions()
        return {
            "ok": True,
            "status": "stitched",
            "delta_y": res.delta_y,
            "frames": len(self._frames),
            "width": w,
            "height": h,
        }

    def undo_last(self) -> bool:
        if len(self._frames) <= 1:
            return False
        self._frames.pop()
        self._steps.pop()
        return True

    def dimensions(self) -> tuple[int, int]:
        if not self._frames:
            return 0, 0
        h0, w0 = self._frames[0].shape[:2]
        total_h = h0 + sum(s.delta_y for s in self._steps)
        return int(w0), int(total_h)

    def build_image(self) -> Image.Image | None:
        if not self._frames:
            return None
        if len(self._frames) == 1:
            return Image.fromarray(self._frames[0], mode="RGB")

        h = self._frames[0].shape[0]
        # Use max sticky_top / sticky_bot observed across steps for clean seams
        st = max((s.sticky_top for s in self._steps), default=0)
        sb = max((s.sticky_bot for s in self._steps), default=0)
        if st + sb >= h - 20:
            st, sb = 0, 0

        strips: list[np.ndarray] = []
        # Top sticky header once (from first frame)
        if st > 0:
            strips.append(self._frames[0][:st])
        # Full scrollable body of first frame
        strips.append(self._frames[0][st : h - sb])

        # Newly revealed bottom slice from each subsequent frame
        for frame, step in zip(self._frames[1:], self._steps):
            body_end = h - sb
            slice_start = max(st, body_end - step.delta_y)
            if slice_start < body_end:
                strips.append(frame[slice_start:body_end])

        # Bottom sticky footer once (from last frame)
        if sb > 0:
            strips.append(self._frames[-1][h - sb :])

        combined = np.concatenate(strips, axis=0)
        return Image.fromarray(combined, mode="RGB")


def select_region_geometry() -> tuple[str, tuple[int, int, int, int]] | None:
    """Prompt the user with slurp and return (geom_str, (x, y, w, h))."""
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
    try:
        pos, size = geom.split(" ")
        x, y = (int(v) for v in pos.split(","))
        w, h = (int(v) for v in size.split("x"))
        return geom, (x, y, w, h)
    except Exception:
        return None


def grab_region_pil(geom: str) -> Image.Image | None:
    proc = subprocess.run(
        ["grim", "-g", geom, "-"],
        capture_output=True,
        timeout=8,
        shell=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        return None
    return Image.open(io.BytesIO(proc.stdout)).convert("RGB")


def copy_pil_to_clipboard(img: Image.Image) -> bool:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    try:
        proc = subprocess.run(
            ["wl-copy", "--type", "image/png"],
            input=buf.getvalue(),
            timeout=5,
            shell=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


class ScrollCaptureHUD(QWidget):
    """Floating always-on-top HUD bar that auto-stitches while you scroll."""

    finished = pyqtSignal(object)  # emits DocumentPayload | None

    def __init__(self, geom: str, rect: tuple[int, int, int, int]):
        super().__init__()
        self._geom = geom
        self._rect = rect
        self._stitcher = ScrollStitcher()
        self._prev_poll_gray: np.ndarray | None = None
        self._pending_img: Image.Image | None = None
        self._result: DocumentPayload | None = None

        # Place HUD at bottom of monitor if the captured region starts near the top
        self.setWindowTitle(
            "PrintGod Scroll Capture (Bottom)" if rect[1] < 110 else "PrintGod Scroll Capture"
        )
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._build_ui()
        self.setFixedSize(self.sizeHint())
        self._position_outside_region()

        # Grab initial frame right away
        first = grab_region_pil(self._geom)
        if first is not None:
            self._stitcher.add_frame(first)
            self._update_status()

        self._timer = QTimer(self)
        self._timer.setInterval(260)
        self._timer.timeout.connect(self._poll_tick)
        self._timer.start()

    def _build_ui(self) -> None:
        self.setStyleSheet("""
            QWidget {
                background: #181b22;
                color: #e6eaf2;
                font-family: "Inter", "Noto Sans", sans-serif;
                font-size: 12px;
            }
            QWidget#hudFrame {
                border: 1px solid #3b4252;
                border-radius: 10px;
            }
            QPushButton {
                background: #242936;
                border: 1px solid #353c4d;
                border-radius: 6px;
                padding: 5px 10px;
                color: #e6eaf2;
            }
            QPushButton:hover { border-color: #7aa2f7; }
            QPushButton#primary {
                background: #7aa2f7;
                color: #0f1218;
                border-color: #7aa2f7;
                font-weight: 700;
            }
            QPushButton#cancel {
                color: #f7768e;
                padding: 5px 8px;
            }
            QLabel#warn { color: #e0af68; font-weight: 600; }
            QLabel#ok { color: #9ece6a; font-weight: 600; }
        """)
        self.setObjectName("hudFrame")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(7)

        self._status = QLabel("Scroll to capture...")
        self._status.setObjectName("ok")
        lay.addWidget(self._status)

        self._auto_chk = QCheckBox("Auto")
        self._auto_chk.setChecked(True)
        lay.addWidget(self._auto_chk)

        btn_snap = QPushButton("+ Snap")
        btn_snap.clicked.connect(self._manual_snap)
        lay.addWidget(btn_snap)

        self._btn_undo = QPushButton("Undo")
        self._btn_undo.setEnabled(False)
        self._btn_undo.clicked.connect(self._undo)
        lay.addWidget(self._btn_undo)

        btn_copy = QPushButton("Copy")
        btn_copy.clicked.connect(self._copy_and_close)
        lay.addWidget(btn_copy)

        btn_save = QPushButton("Save")
        btn_save.clicked.connect(self._save_and_close)
        lay.addWidget(btn_save)

        btn_done = QPushButton("→ Studio")
        btn_done.setObjectName("primary")
        btn_done.clicked.connect(self._finish_to_studio)
        lay.addWidget(btn_done)

        btn_cancel = QPushButton("✕")
        btn_cancel.setObjectName("cancel")
        btn_cancel.clicked.connect(self._cancel)
        lay.addWidget(btn_cancel)

        self.adjustSize()

    def _position_outside_region(self) -> None:
        rx, ry, rw, rh = self._rect
        hud_w = max(540, self.sizeHint().width())
        hud_h = max(42, self.sizeHint().height())
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None

        x = rx + (rw - hud_w) // 2
        if geo:
            x = max(geo.left() + 12, min(x, geo.right() - hud_w - 12))
            if ry - hud_h - 14 >= geo.top() + 8:
                y = ry - hud_h - 14
            elif ry + rh + hud_h + 14 <= geo.bottom() - 8:
                y = ry + rh + 14
            else:
                y = geo.top() + 14
        else:
            y = max(14, ry - hud_h - 14)
        self.move(x, y)

    def _update_status(self, warning: str = "") -> None:
        w, h = self._stitcher.dimensions()
        n = self._stitcher.frame_count
        self._btn_undo.setEnabled(n > 1)
        if warning:
            self._status.setObjectName("warn")
            self._status.setText(f"{n}f · {warning}")
        else:
            self._status.setObjectName("ok")
            self._status.setText(f"{n} {'frame' if n == 1 else 'frames'} · {w}×{h}px")
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    def _poll_tick(self) -> None:
        if not self._auto_chk.isChecked():
            return
        img = grab_region_pil(self._geom)
        if img is None:
            return
        rgb = np.asarray(img)
        gray = _to_small_gray(rgb)

        if self._prev_poll_gray is None:
            self._prev_poll_gray = gray
            return

        # Wait for scrolling motion to settle (two consecutive polls nearly identical)
        poll_diff = float(np.abs(gray - self._prev_poll_gray).mean())
        self._prev_poll_gray = gray
        if poll_diff > 1.8:
            self._pending_img = img
            return

        # Settled — check against last stitched frame
        res = self._stitcher.add_frame(img)
        if res["ok"]:
            self._update_status()
        elif res.get("status") == "no_overlap":
            self._update_status("Scrolled too far — scroll back slightly")
        elif res.get("status") == "unchanged":
            # Clear any transient warning once settled back on a valid frame
            if self._status.objectName() == "warn":
                self._update_status()

    def _manual_snap(self) -> None:
        img = grab_region_pil(self._geom)
        if img is None:
            return
        res = self._stitcher.add_frame(img)
        if res["ok"]:
            self._update_status()
        elif res.get("status") == "no_overlap":
            self._update_status("No overlap — scroll back slightly")
        elif res.get("status") == "unchanged":
            self._update_status("Same view — scroll down first")

    def _undo(self) -> None:
        if self._stitcher.undo_last():
            self._update_status()

    def _make_payload(self, img: Image.Image) -> DocumentPayload:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return DocumentPayload(
            kind="image",
            title="Scrolling Screenshot",
            image_b64=base64.b64encode(buf.getvalue()).decode("ascii"),
            source="scroll",
            meta={"width": img.width, "height": img.height, "frames": self._stitcher.frame_count},
        )

    def _copy_and_close(self) -> None:
        self._timer.stop()
        img = self._stitcher.build_image()
        if img is not None:
            copy_pil_to_clipboard(img)
            subprocess.run(
                ["omarchy-notification-send", "PrintGod", f"Copied scrolling screenshot ({img.width}×{img.height}px)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
        self._result = None
        self.close()
        self.finished.emit(None)

    def _save_and_close(self) -> None:
        self._timer.stop()
        img = self._stitcher.build_image()
        if img is not None:
            dest, _ = QFileDialog.getSaveFileName(
                self,
                "Save Scrolling Screenshot",
                str(Path.home() / "Pictures" / "scrollshot.png"),
                "PNG Image (*.png)",
            )
            if dest:
                if not dest.lower().endswith(".png"):
                    dest += ".png"
                img.save(dest, format="PNG")
                copy_pil_to_clipboard(img)
        self._result = None
        self.close()
        self.finished.emit(None)

    def _finish_to_studio(self) -> None:
        self._timer.stop()
        img = self._stitcher.build_image()
        self._result = self._make_payload(img) if img is not None else None
        self.close()
        self.finished.emit(self._result)

    def _cancel(self) -> None:
        self._timer.stop()
        self._result = None
        self.close()
        self.finished.emit(None)


def run_scroll_capture_blocking() -> DocumentPayload | None:
    """Standalone entry for `printgod --scroll`: select region, run HUD, return payload (or None if copied/saved/cancelled)."""
    sel = select_region_geometry()
    if sel is None:
        return None
    geom, rect = sel

    app = QApplication.instance() or QApplication([])
    result_box: dict[str, DocumentPayload | None] = {"payload": None}
    hud = ScrollCaptureHUD(geom, rect)

    def _on_done(payload) -> None:
        result_box["payload"] = payload
        app.quit()

    hud.finished.connect(_on_done)
    hud.show()
    app.exec()
    return result_box["payload"]
