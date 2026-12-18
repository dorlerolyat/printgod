/**
 * Fill-to-Page solver for PrintGod.
 * Binary-searches font size (and optionally tests 1 vs 2 columns) so a short
 * document cleanly fills ~92% of the target page count without overflowing.
 */

window.PrintGodAutoFit = (function () {
  const MIN_PT = 7.5;
  const MAX_PT = 32.0;
  const SAFETY_RATIO = 0.94; // Leave ~6% headroom so Chromium PDF never spills an orphan line

  function measureOverflow(docEl, cols, fontPt, usableW, targetH) {
    const lineHeight = fontPt <= 10 ? 1.28 : fontPt >= 18 ? 1.44 : 1.38;
    const spaceEm = fontPt <= 9.5 ? 0.72 : fontPt >= 18 ? 1.08 : 0.95;

    docEl.style.setProperty("--pg-cols", String(cols));
    docEl.style.setProperty("--pg-font-size", `${fontPt.toFixed(2)}pt`);
    docEl.style.setProperty("--pg-line-height", lineHeight.toFixed(2));
    docEl.style.setProperty("--pg-space", `${spaceEm.toFixed(2)}em`);
    docEl.style.width = `${usableW}px`;
    docEl.style.height = cols > 1 ? "auto" : "auto";

    // Force synchronous reflow
    const rect = docEl.getBoundingClientRect();
    const scrollH = Math.max(docEl.scrollHeight, rect.height);
    const scrollW = docEl.scrollWidth;
    const fits = scrollH <= targetH * SAFETY_RATIO && scrollW <= usableW + 2;
    const fillRatio = Math.min(1.5, scrollH / targetH);
    return { fits, scrollH, fillRatio, lineHeight, spaceEm };
  }

  function solveForCols(docEl, cols, usableW, targetH) {
    let lo = MIN_PT;
    let hi = MAX_PT;
    let best = null;

    for (let i = 0; i < 16; i++) {
      const mid = (lo + hi) / 2;
      const m = measureOverflow(docEl, cols, mid, usableW, targetH);
      if (m.fits) {
        best = { cols, fontPt: mid, ...m };
        lo = mid;
      } else {
        hi = mid;
      }
    }

    if (!best) {
      const fallback = measureOverflow(docEl, cols, MIN_PT, usableW, targetH);
      best = { cols, fontPt: MIN_PT, ...fallback };
    }
    return best;
  }

  function scoreCandidate(cand) {
    // Prefer readable font sizes (10pt-22pt) and high fill ratio
    let score = cand.fillRatio * 100;
    if (cand.fontPt >= 10 && cand.fontPt <= 20) score += 18;
    else if (cand.fontPt > 20) score += 10;
    else score -= (10 - cand.fontPt) * 6;
    if (cand.cols === 2 && cand.fontPt >= 9.5 && cand.fontPt <= 16) score += 6;
    if (cand.cols === 2 && cand.fontPt > 19) score -= 12; // 2 cols looks awkward with huge type
    if (!cand.fits) score -= 100;
    return score;
  }

  function solve(docEl, opts) {
    const { usableW, usableH, targetPages = 1, columns = "auto" } = opts;
    if (!docEl || usableW <= 50 || usableH <= 50) return null;

    const targetH = usableH * Math.max(1, targetPages);
    const colChoices = columns === "auto" ? [1, 2] : [Number(columns) || 1];

    let winner = null;
    for (const c of colChoices) {
      const cand = solveForCols(docEl, c, usableW, targetH);
      if (!winner || scoreCandidate(cand) > scoreCandidate(winner)) {
        winner = cand;
      }
    }

    // Apply winning styles cleanly
    measureOverflow(docEl, winner.cols, winner.fontPt, usableW, targetH);
    return {
      cols: winner.cols,
      fontPt: Number(winner.fontPt.toFixed(1)),
      lineHeight: winner.lineHeight,
      fillPct: Math.min(100, Math.round(winner.fillRatio * 100)),
      fits: winner.fits,
    };
  }

  return { solve };
})();
