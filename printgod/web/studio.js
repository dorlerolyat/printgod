/* PrintGod Studio frontend controller */
(function () {
  const DPI = 96;
  const PRESETS = [
    { id: "clean", label: "Clean", dot: "#2563eb", color: false },
    { id: "recipe", label: "Recipe Card", dot: "#c2410c", color: true },
    { id: "fun", label: "Fun / Playful", dot: "#7c3aed", color: true },
    { id: "formal", label: "Formal", dot: "#1e293b", color: false },
    { id: "ink-saver", label: "Ink-Saver", dot: "#111111", color: false },
    { id: "color-pop", label: "Color Pop", dot: "#0d9488", color: true },
    { id: "bold", label: "Bold / Sign", dot: "#dc2626", color: true },
  ];
  const SWATCHES = ["#2563eb", "#c2410c", "#7c3aed", "#0d9488", "#dc2626", "#16a34a", "#d97706", "#1e293b", "#111111"];
  const PRIORITY_PAPERS = ["Letter", "Legal", "4x6", "5x7", "8x10", "A4", "A5", "Statement", "Postcard", "Env10"];

  const state = {
    bridge: null,
    payload: { kind: "empty", title: "Untitled", html: "" },
    origImageB64: "",
    imgOps: { trim: false, invert: false, whiteboard: false, rotate: 0 },
    printers: [],
    paperDims: { Letter: [8.5, 11] },
    presetsCss: "",
    preset: "clean",
    accent: "#2563eb",
    fontBody: "",
    fontHeading: "",
    fontSize: 11.0,
    lineHeight: 1.4,
    cols: "1",
    marginIn: 0.5,
    paperSize: "Letter",
    orientation: "portrait",
    borderless: false,
    grayscale: false,
    printQuality: "",
    imgFit: "contain",
    imgScale: 100,
    imgWIn: 4.0,
    imgHIn: 6.0,
    imgNatW: 0,
    imgNatH: 0,
    imgAlignX: "center",
    imgAlignY: "center",
    imgCutBorder: false,
    imgRepeat: 1,
    zoom: "fit",
    showGuides: true,
    editMode: false,
    history: [],
    future: [],
    busy: false,
    docId: 0, // changes whenever a different document is loaded
    ai: { catalog: {}, prefs: { models: {}, efforts: {}, resolved: {} }, lastRun: null, docId: 0, timer: null },
  };

  const $ = (id) => document.getElementById(id);

  function captureSnapshot() {
    return {
      docId: state.docId,
      payload: { ...state.payload, meta: { ...(state.payload.meta || {}) } },
      kind: state.payload.kind,
      title: $("doc-title").value,
      html: state.payload.kind === "html" ? $("doc-root").innerHTML : "",
      image_b64: state.payload.kind === "image" ? state.payload.image_b64 : "",
      origImageB64: state.origImageB64,
      imgOps: { ...state.imgOps },
      preset: state.preset,
      accent: state.accent,
      fontBody: state.fontBody,
      fontHeading: state.fontHeading,
      fontSize: state.fontSize,
      lineHeight: state.lineHeight,
      cols: state.cols,
      marginIn: state.marginIn,
      imgFit: state.imgFit,
      imgScale: state.imgScale,
      imgWIn: state.imgWIn,
      imgHIn: state.imgHIn,
      imgAlignX: state.imgAlignX,
      imgAlignY: state.imgAlignY,
      imgCutBorder: state.imgCutBorder,
      imgRepeat: state.imgRepeat,
      imgNatW: state.imgNatW,
      imgNatH: state.imgNatH,
      space: $("doc-root").style.getPropertyValue("--pg-space"),
    };
  }

  function updateUndoButtons() {
    const u = $("btn-undo");
    const r = $("btn-redo");
    if (u) u.disabled = state.history.length === 0;
    if (r) r.disabled = state.future.length === 0;
  }

  function pushHistory() {
    if (state.payload.kind === "empty") return;
    state.history.push(captureSnapshot());
    if (state.history.length > 35) state.history.shift();
    state.future = [];
    updateUndoButtons();
  }

  function restoreSnapshot(snap) {
    if (!snap) return;
    if (snap.docId !== state.docId || snap.kind !== state.payload.kind) {
      renderPayload(snap.payload, false);
      state.docId = snap.docId;
    } else {
      state.payload = snap.payload;
      if (snap.kind === "pdf") rebuildPdfDom();
    }
    state.origImageB64 = snap.origImageB64;
    state.imgNatW = snap.imgNatW;
    state.imgNatH = snap.imgNatH;
    state.preset = snap.preset;
    state.accent = snap.accent;
    state.fontBody = snap.fontBody;
    state.fontHeading = snap.fontHeading;
    state.fontSize = snap.fontSize;
    state.lineHeight = snap.lineHeight;
    state.cols = snap.cols;
    state.marginIn = snap.marginIn;
    state.imgFit = snap.imgFit;
    state.imgScale = snap.imgScale ?? 100;
    state.imgWIn = snap.imgWIn ?? 4.0;
    state.imgHIn = snap.imgHIn ?? 6.0;
    state.imgAlignX = snap.imgAlignX ?? "center";
    state.imgAlignY = snap.imgAlignY ?? "center";
    state.imgCutBorder = !!snap.imgCutBorder;
    state.imgRepeat = snap.imgRepeat ?? 1;
    state.imgOps = { ...snap.imgOps };

    $("doc-title").value = snap.title;
    $("font-body").value = snap.fontBody;
    $("font-heading").value = snap.fontHeading;
    $("font-size-slider").value = String(snap.fontSize);
    $("font-size-val").textContent = `${snap.fontSize.toFixed(1)} pt`;
    $("line-height-slider").value = String(snap.lineHeight);
    $("line-height-val").textContent = snap.lineHeight.toFixed(2);
    $("margin-slider").value = String(snap.marginIn);
    $("margin-val").textContent = `${snap.marginIn.toFixed(2)} in`;
    $("cols-select").value = snap.cols;
    syncImageControls();
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.id === snap.preset));
    document.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("active", s.dataset.c === snap.accent));

    if (snap.kind === "html") {
      $("doc-root").innerHTML = snap.html;
    } else if (snap.kind === "image") {
      state.payload.image_b64 = snap.image_b64;
      rebuildImageDom();
      $("btn-img-trim").classList.toggle("active", !!snap.imgOps.trim);
      $("btn-img-invert").classList.toggle("active", !!snap.imgOps.invert);
      $("btn-img-wb").classList.toggle("active", !!snap.imgOps.whiteboard);
    }

    if (snap.space) $("doc-root").style.setProperty("--pg-space", snap.space);
    else $("doc-root").style.removeProperty("--pg-space");
    applyDocStyles();
    updateUndoButtons();
  }

  function undo() {
    if (!state.history.length) return;
    state.future.push(captureSnapshot());
    restoreSnapshot(state.history.pop());
    toast("Undone");
  }

  function redo() {
    if (!state.future.length) return;
    state.history.push(captureSnapshot());
    restoreSnapshot(state.future.pop());
    toast("Redone");
  }

  function setAiBusy(busy) {
    state.busy = busy;
    document.querySelectorAll(".ai-pill, #btn-ai-run, #ai-backend, #ai-model, #ai-effort").forEach((el) => {
      el.disabled = busy;
    });
    $("btn-ai-cancel").classList.toggle("hidden", !busy);
    const st = $("ai-status");
    st.classList.toggle("hidden", !busy);
    clearInterval(state.ai.timer);
    if (busy) {
      const started = Date.now();
      const tick = () => { st.textContent = `Working ${Math.round((Date.now() - started) / 1000)}s`; };
      tick();
      state.ai.timer = setInterval(tick, 1000);
    } else {
      updateAiEffort();
    }
  }

  function fillSelect(sel, options, value) {
    sel.innerHTML = "";
    options.forEach(([v, label]) => {
      const o = document.createElement("option");
      o.value = v; o.textContent = label;
      sel.appendChild(o);
    });
    if (value !== undefined) sel.value = value;
  }

  function savePrefs(patch) {
    if (state.bridge) state.bridge.saveSettings(JSON.stringify(patch));
  }

  // --- AI model picker: always shows exactly what the next run will use ---
  function loadAiModels() {
    const backend = $("ai-backend").value;
    if (!backend || !state.bridge) return;
    if (state.ai.catalog[backend]) { renderAiModels(); return; }
    fillSelect($("ai-model"), [["", "Loading models..."]]);
    fillSelect($("ai-effort"), [["", "..."]]);
    $("ai-info").textContent = "";
    state.bridge.getAiModels(backend);
  }

  function renderAiModels() {
    const backend = $("ai-backend").value;
    const cat = state.ai.catalog[backend];
    if (!cat) return;
    const saved = state.ai.prefs.models[backend];
    const model = cat.models.some((m) => m.id === saved) ? saved : cat.default_model;
    fillSelect($("ai-model"), cat.models.map((m) => [m.id, m.label]), model);
    updateAiEffort();
  }

  function updateAiEffort() {
    const backend = $("ai-backend").value;
    const cat = state.ai.catalog[backend];
    if (!cat) return;
    const model = cat.models.find((m) => m.id === $("ai-model").value);
    const efforts = (model && model.efforts) || [];
    const saved = state.ai.prefs.efforts[backend];
    const effort = efforts.includes(saved) ? saved : efforts.includes("medium") ? "medium" : efforts[0];
    if (efforts.length) fillSelect($("ai-effort"), efforts.map((e) => [e, e]), effort);
    else fillSelect($("ai-effort"), [["", "Not adjustable"]]);
    $("ai-effort").disabled = state.busy || !efforts.length;
    updateAiInfo();
  }

  function updateAiInfo() {
    const backend = $("ai-backend").value;
    const model = $("ai-model").value;
    const effort = $("ai-effort").value;
    const box = $("ai-info");
    box.innerHTML = "";
    if (!model) return;
    const line = (label, value) => {
      const div = document.createElement("div");
      const strong = document.createElement("strong");
      strong.textContent = value;
      div.append(`${label}: `, strong);
      box.appendChild(div);
    };
    const seen = state.ai.prefs.resolved[`${backend}/${model}`];
    const exact = seen && seen !== model ? ` (${seen} on last run)` : "";
    line("Next run", `${model}${exact}${effort ? ` · ${effort} effort` : ""}`);
    const r = state.ai.lastRun;
    if (r) line("Last run", `${r.model}${r.effort ? ` · ${r.effort} effort` : ""} · ${r.seconds}s`);
  }

  function setExporting(on) {
    $("btn-print").disabled = on;
    $("btn-save-pdf").disabled = on;
  }

  function toast(msg, kind = "") {
    const el = $("toast");
    el.textContent = msg;
    el.className = "toast show" + (kind ? ` ${kind}` : "");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 3200);
  }

  function applyTheme(theme) {
    if (!theme) return;
    const r = document.documentElement.style;
    for (const [k, v] of Object.entries(theme)) {
      r.setProperty(`--${k.replace(/_/g, "-")}`, v);
    }
  }

  function getPaperIn() {
    const [w, h] = state.paperDims[state.paperSize] || [8.5, 11.0];
    return state.orientation === "landscape" ? [h, w] : [w, h];
  }

  function getSelectedPrinter() {
    const name = $("printer-select").value;
    return state.printers.find((p) => p.name === name) || state.printers[0] || null;
  }

  function updatePrinterNudge() {
    const p = getSelectedPrinter();
    const presetObj = PRESETS.find((x) => x.id === state.preset);
    const isColorStyle = state.payload.kind === "html" && presetObj && presetObj.color;
    const colorPrinter = state.printers.find((x) => x.supports_color);
    const show = p && !p.supports_color && isColorStyle && colorPrinter;
    $("printer-nudge").classList.toggle("hidden", !show);
    if (show) {
      $("btn-switch-color").textContent = `Use ${colorPrinter.name.replace(/_/g, " ")}`;
      $("btn-switch-color").dataset.target = colorPrinter.name;
    }
  }

  function populatePrinterControls(printer) {
    const cap = $("printer-cap");
    if (!printer) {
      cap.textContent = "None";
      cap.className = "printer-pill bw";
      return;
    }
    cap.textContent = printer.supports_color ? "Color" : "B&W";
    cap.className = "printer-pill " + (printer.supports_color ? "color" : "bw");

    // Paper sizes (prioritize common ones)
    const sizes = printer.paper_sizes && printer.paper_sizes.length ? printer.paper_sizes : ["Letter", "A4"];
    const ordered = [
      ...PRIORITY_PAPERS.filter((s) => sizes.includes(s)),
      ...sizes.filter((s) => !PRIORITY_PAPERS.includes(s) && state.paperDims[s]),
    ];
    const finalSizes = ordered.length ? ordered : ["Letter"];
    const sel = $("paper-select");
    const prev = state.paperSize;
    sel.innerHTML = "";
    for (const s of finalSizes) {
      const opt = document.createElement("option");
      opt.value = s;
      opt.textContent = s;
      sel.appendChild(opt);
    }
    state.paperSize = finalSizes.includes(prev) ? prev : (printer.default_paper && finalSizes.includes(printer.default_paper) ? printer.default_paper : finalSizes[0]);
    sel.value = state.paperSize;

    // Borderless availability
    const canBorderless = (printer.borderless_sizes || []).includes(state.paperSize);
    $("borderless-wrap").classList.toggle("hidden", !canBorderless);
    if (!canBorderless) {
      state.borderless = false;
      $("borderless-chk").checked = false;
    }

    // Grayscale toggle (only for color printers)
    $("grayscale-wrap").classList.toggle("hidden", !printer.supports_color);
    if (!printer.supports_color) {
      state.grayscale = false;
      $("grayscale-chk").checked = false;
    }

    // Duplex
    const hasDuplex = (printer.duplex_modes || []).some((d) => d !== "None");
    $("duplex-select").disabled = !hasDuplex;
    if (!hasDuplex) $("duplex-select").value = "None";

    // Print Quality
    const qSel = $("quality-select");
    const modes = (printer.quality_modes && printer.quality_modes.length)
      ? printer.quality_modes
      : ["Draft", "Normal", "High"];
    qSel.innerHTML = "";
    for (const m of modes) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = `Quality: ${m}`;
      qSel.appendChild(opt);
    }
    const prevQ = state.printQuality;
    const defQ = printer.default_quality && modes.includes(printer.default_quality)
      ? printer.default_quality
      : (modes.includes("Normal") ? "Normal" : modes[0]);
    state.printQuality = modes.includes(prevQ) ? prevQ : defQ;
    qSel.value = state.printQuality;

    updatePrinterNudge();
  }

  function updatePaperGeometry() {
    const [wIn, hIn] = getPaperIn();
    const wPx = Math.round(wIn * DPI);
    const hPx = Math.round(hIn * DPI);
    const mPx = Math.round((state.borderless ? 0 : state.marginIn) * DPI);

    const sheet = $("paper-sheet");
    sheet.style.width = `${wPx}px`;
    sheet.style.minHeight = `${hPx}px`;
    sheet.style.padding = `${mPx}px`;

    const inner = $("paper-inner");
    inner.style.minHeight = `${hPx - mPx * 2}px`;
    inner.classList.toggle("show-guides", state.showGuides);

    if (state.payload.kind === "image") {
      sheet.style.height = `${hPx}px`;
      inner.style.height = `${hPx - mPx * 2}px`;
    } else {
      sheet.style.height = "auto";
      inner.style.height = "auto";
    }

    updateZoom(wPx);
    updatePageBreaks(hPx - mPx * 2);
  }

  function updateZoom(sheetWPx) {
    const wrap = $("canvas-wrap");
    let scale = 1;
    if (state.zoom === "fit") {
      const avail = Math.max(320, wrap.clientWidth - 64);
      scale = Math.min(1.05, avail / sheetWPx);
    } else {
      scale = Number(state.zoom) || 1;
    }
    $("sheet-stage").style.transform = `scale(${scale.toFixed(3)})`;
    // Keep vertical scroll height accurate when scaled
    const rect = $("paper-sheet").getBoundingClientRect();
    $("sheet-stage").style.height = `${Math.ceil(rect.height)}px`;
  }

  function updatePageBreaks(usableH) {
    const container = $("break-lines");
    container.innerHTML = "";
    const doc = $("doc-root");
    if (state.payload.kind === "image") {
      $("page-badge").textContent = "1 pg";
      return;
    }
    if (state.payload.kind === "pdf") {
      const count = (state.payload.meta && state.payload.meta.pages) ? state.payload.meta.pages.length : 1;
      $("page-badge").textContent = `${count} pg`;
      return;
    }
    if (state.payload.kind !== "html" || usableH <= 0) {
      $("page-badge").textContent = "1 pg";
      return;
    }
    const contentH = doc.scrollHeight;
    const pages = Math.max(1, Math.ceil(contentH / usableH));
    $("page-badge").textContent = `${pages} pg`;

    const mPx = Math.round((state.borderless ? 0 : state.marginIn) * DPI);
    for (let i = 1; i < pages; i++) {
      const line = document.createElement("div");
      line.className = "page-break-line";
      line.style.top = `${mPx + i * usableH}px`;
      line.textContent = `Page ${i + 1}`;
      container.appendChild(line);
    }
  }

  function computeImageBoxIn() {
    const [pw, ph] = getPaperIn();
    const m = state.borderless ? 0 : state.marginIn;
    const uw = Math.max(0.5, pw - m * 2);
    const uh = Math.max(0.5, ph - m * 2);
    const ratio = (state.imgNatW > 0 && state.imgNatH > 0) ? (state.imgNatW / state.imgNatH) : (uw / uh);

    if (state.imgFit === "exact") {
      return { wIn: state.imgWIn, hIn: state.imgHIn, fit: "contain" };
    }
    const s = Math.max(0.1, Math.min(2.0, (state.imgScale || 100) / 100));
    if (state.imgFit === "contain") {
      // Fit inside usable box keeping aspect ratio, then apply scale
      let bw = uw;
      let bh = uw / ratio;
      if (bh > uh) {
        bh = uh;
        bw = uh * ratio;
      }
      return { wIn: bw * s, hIn: bh * s, fit: "contain" };
    }
    // cover or fill
    return { wIn: uw * s, hIn: uh * s, fit: state.imgFit };
  }

  function syncImageControls() {
    $("img-fit").value = state.imgFit;
    $("img-scale-slider").value = String(state.imgScale);
    $("img-scale-val").textContent = `${state.imgScale}%`;
    $("img-scale-wrap").classList.toggle("hidden", state.imgFit === "exact");
    $("img-w-in").value = Number(state.imgWIn).toFixed(2).replace(/\.00$/, "");
    $("img-h-in").value = Number(state.imgHIn).toFixed(2).replace(/\.00$/, "");
    $("img-cut-border").checked = state.imgCutBorder;
    $("btn-img-tile").textContent = `Repeat: ${state.imgRepeat}×`;
    document.querySelectorAll(".align-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.x === state.imgAlignX && b.dataset.y === state.imgAlignY);
    });
  }

  function rebuildPdfDom() {
    const pages = (state.payload.meta && state.payload.meta.pages) || [];
    const [, hIn] = getPaperIn();
    const usableH = Math.round((hIn - (state.borderless ? 0 : state.marginIn) * 2) * DPI);
    $("doc-root").innerHTML = pages
      .map((pg) => `<div class="pg-pdf-page" style="height:${usableH}px;"><img src="data:image/png;base64,${pg.b64}" alt="Page ${pg.page_num}"></div>`)
      .join("");
  }

  // Call after paper, orientation, margin or borderless changes
  function relayout() {
    if (state.payload.kind === "pdf") rebuildPdfDom();
    if (state.payload.kind === "image") applyDocStyles();
    else updatePaperGeometry();
  }

  function setEditMode(on) {
    if (on && !state.editMode) pushHistory();
    state.editMode = on;
    $("btn-edit").classList.toggle("active", on);
    $("doc-root").contentEditable = on ? "true" : "false";
  }

  function rebuildImageDom() {
    if (state.payload.kind !== "image") return;
    const doc = $("doc-root");
    const src = `data:image/png;base64,${state.payload.image_b64 || state.origImageB64}`;
    const count = Math.max(1, state.imgRepeat || 1);
    doc.innerHTML = Array.from({ length: count }, () => `<img class="pg-main-img" src="${src}" alt="Captured image">`).join("");
    const firstImg = doc.querySelector("img.pg-main-img");
    if (firstImg && (!state.imgNatW || !state.imgNatH)) {
      firstImg.addEventListener("load", () => {
        if (firstImg.naturalWidth && firstImg.naturalHeight) {
          state.imgNatW = firstImg.naturalWidth;
          state.imgNatH = firstImg.naturalHeight;
          applyDocStyles();
        }
      }, { once: true });
    }
  }

  function imgObjectPosition() {
    const xMap = { "flex-start": "left", center: "center", "flex-end": "right" };
    const yMap = { "flex-start": "top", center: "center", "flex-end": "bottom" };
    return `${xMap[state.imgAlignX] || "center"} ${yMap[state.imgAlignY] || "center"}`;
  }

  function applyDocStyles() {
    const doc = $("doc-root");
    doc.className = `pg-doc preset-${state.preset}`;
    if (state.payload.kind === "image") {
      doc.classList.add("mode-image");
      if (state.imgCutBorder) doc.classList.add("cut-border");
    }
    if (state.payload.kind === "pdf") doc.classList.add("mode-pdf");
    if (state.grayscale) doc.classList.add("pg-grayscale");

    doc.style.setProperty("--pg-accent", state.accent);
    if (state.fontBody) doc.style.setProperty("--pg-font-body", `"${state.fontBody}", sans-serif`);
    else doc.style.removeProperty("--pg-font-body");
    if (state.fontHeading) doc.style.setProperty("--pg-font-heading", `"${state.fontHeading}", serif`);
    else doc.style.removeProperty("--pg-font-heading");
    doc.style.setProperty("--pg-font-size", `${state.fontSize}pt`);
    doc.style.setProperty("--pg-line-height", String(state.lineHeight));
    doc.style.setProperty("--pg-cols", state.cols === "auto" ? "1" : state.cols);

    if (state.payload.kind === "image") {
      const box = computeImageBoxIn();
      doc.style.setProperty("--pg-img-fit", box.fit);
      doc.style.setProperty("--pg-img-pos", imgObjectPosition());
      doc.style.setProperty("--pg-img-w", `${box.wIn.toFixed(3)}in`);
      doc.style.setProperty("--pg-img-h", `${box.hIn.toFixed(3)}in`);
      doc.style.setProperty("--pg-img-ax", state.imgAlignX);
      doc.style.setProperty("--pg-img-ay", state.imgAlignY);
      $("img-dim-badge").textContent = `${box.wIn.toFixed(1)}" × ${box.hIn.toFixed(1)}"`;
      if (state.imgFit !== "exact") {
        state.imgWIn = Number(box.wIn.toFixed(2));
        state.imgHIn = Number(box.hIn.toFixed(2));
        $("img-w-in").value = box.wIn.toFixed(2).replace(/\.00$/, "");
        $("img-h-in").value = box.hIn.toFixed(2).replace(/\.00$/, "");
      }
    }
    doc.style.width = "";

    updatePaperGeometry();
    updatePrinterNudge();
  }

  function enhanceStructure(docEl) {
    // If pasted/scraped content has no <h1>, promote a leading short heading or bold title paragraph
    if (!docEl.querySelector("h1")) {
      const first = docEl.firstElementChild;
      if (first) {
        const tag = first.tagName.toLowerCase();
        const text = (first.textContent || "").trim();
        const isBoldPara = tag === "p" && text.length > 0 && text.length <= 100 && first.children.length === 1 && ["strong", "b"].includes(first.children[0].tagName.toLowerCase());
        const isSubHeading = ["h2", "h3", "h4"].includes(tag) && text.length > 0 && text.length <= 110;
        if (isBoldPara || isSubHeading) {
          const h1 = document.createElement("h1");
          h1.textContent = text;
          first.replaceWith(h1);
        }
      }
    }
  }

  function renderPayload(payload, recordHistory = false) {
    if (recordHistory) pushHistory();
    state.payload = payload || { kind: "empty", title: "Empty Canvas" };
    state.docId = ++renderPayload._seq;
    if (state.payload.kind !== "html") setEditMode(false);
    $("doc-title").value = state.payload.title || "Untitled";
    const doc = $("doc-root");
    $("fill-badge").classList.add("hidden");

    const isHtml = state.payload.kind === "html";
    const isImg = state.payload.kind === "image";
    const isPdf = state.payload.kind === "pdf";

    $("sec-style").classList.toggle("hidden", !isHtml);
    $("text-sliders").classList.toggle("hidden", !isHtml);
    $("btn-fill-page").parentElement.classList.toggle("hidden", !isHtml);
    $("sec-ai").classList.toggle("hidden", !isHtml);
    $("sec-image").classList.toggle("hidden", !isImg);
    $("sec-pdf").classList.toggle("hidden", !isPdf);
    $("btn-edit").classList.toggle("hidden", !isHtml);

    if (isHtml) {
      doc.innerHTML = state.payload.html || "<p></p>";
      enhanceStructure(doc);
      if (state.payload.suggested_preset) {
        selectPreset(state.payload.suggested_preset, false);
      }
    } else if (isImg) {
      state.origImageB64 = state.payload.image_b64 || "";
      state.imgNatW = (state.payload.meta && state.payload.meta.width) || 0;
      state.imgNatH = (state.payload.meta && state.payload.meta.height) || 0;
      state.imgOps = { trim: false, invert: false, whiteboard: false, rotate: 0 };
      state.imgFit = "contain";
      state.imgScale = 100;
      state.imgAlignX = "center";
      state.imgAlignY = "center";
      state.imgRepeat = 1;
      rebuildImageDom();
      syncImageControls();
    } else if (isPdf) {
      $("pdf-pages").value = (state.payload.meta && state.payload.meta.page_spec) || "all";
      rebuildPdfDom();
    } else {
      doc.innerHTML = `
        <div class="empty-state">
          <h2>Ready to Print</h2>
          <p>Capture a screen region, grab your clipboard, paste a recipe URL, or drop a PDF/image/Markdown file anywhere here.</p>
          <div class="empty-actions">
            <button data-act="region">Capture Region</button>
            <button data-act="scroll">Scroll Capture</button>
            <button data-act="ocr">Capture Text (OCR)</button>
            <button data-act="clipboard">Load Clipboard</button>
            <button data-act="url">Fetch URL</button>
            <button data-act="file">Open File</button>
          </div>
        </div>`;
      doc.querySelectorAll("[data-act]").forEach((btn) => {
        btn.addEventListener("click", () => $(`btn-${btn.dataset.act}`).click());
      });
    }

    applyDocStyles();
  }

  renderPayload._seq = 0;

  function selectPreset(id, setDefaultAccent = true, recordHistory = false) {
    const obj = PRESETS.find((p) => p.id === id);
    if (!obj) return;
    if (recordHistory) pushHistory();
    state.preset = id;
    if (setDefaultAccent) {
      state.accent = obj.dot;
      document.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("active", s.dataset.c === state.accent));
    }
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.id === id));
    applyDocStyles();
  }

  function runAutoFit() {
    if (state.payload.kind !== "html") return;
    pushHistory();
    const [wIn, hIn] = getPaperIn();
    const m = state.borderless ? 0 : state.marginIn;
    const usableW = (wIn - m * 2) * DPI;
    const usableH = (hIn - m * 2) * DPI;
    const targetPages = Number($("target-pages").value) || 1;
    const columns = $("cols-select").value;

    const res = window.PrintGodAutoFit.solve($("doc-root"), { usableW, usableH, targetPages, columns });
    if (!res) return;

    state.fontSize = res.fontPt;
    state.lineHeight = res.lineHeight;
    state.cols = String(res.cols);
    $("font-size-slider").value = String(res.fontPt);
    $("font-size-val").textContent = `${res.fontPt.toFixed(1)} pt`;
    $("line-height-slider").value = String(res.lineHeight);
    $("line-height-val").textContent = res.lineHeight.toFixed(2);
    $("fill-badge").textContent = `${res.fillPct}% · ${res.cols} col`;
    $("fill-badge").classList.remove("hidden");
    updatePaperGeometry();
  }

  function buildPrintHtml() {
    const [wIn, hIn] = getPaperIn();
    const m = state.borderless ? 0 : state.marginIn;
    const doc = $("doc-root");
    const bodyHtml = state.payload.kind === "pdf"
      ? ((state.payload.meta && state.payload.meta.pages) || [])
          .map((pg) => `<div class="pg-pdf-page" style="height:${(hIn - m * 2).toFixed(3)}in;"><img src="data:image/png;base64,${pg.b64}"></div>`)
          .join("")
      : doc.innerHTML;

    const inlineVars = [
      `--pg-accent:${state.accent}`,
      `--pg-font-size:${state.fontSize}pt`,
      `--pg-line-height:${state.lineHeight}`,
      `--pg-cols:${state.cols === "auto" ? 1 : state.cols}`,
    ];
    if (state.payload.kind === "image") {
      const box = computeImageBoxIn();
      inlineVars.push(
        `--pg-img-fit:${box.fit}`,
        `--pg-img-pos:${imgObjectPosition()}`,
        `--pg-img-w:${box.wIn.toFixed(3)}in`,
        `--pg-img-h:${box.hIn.toFixed(3)}in`,
        `--pg-img-ax:${state.imgAlignX}`,
        `--pg-img-ay:${state.imgAlignY}`
      );
    }
    const spaceVar = doc.style.getPropertyValue("--pg-space");
    if (spaceVar) inlineVars.push(`--pg-space:${spaceVar}`);
    if (state.fontBody) inlineVars.push(`--pg-font-body:"${state.fontBody}", sans-serif`);
    if (state.fontHeading) inlineVars.push(`--pg-font-heading:"${state.fontHeading}", serif`);

    const imgExtra = state.payload.kind === "image"
      ? `html,body{width:100%;height:100%;margin:0;padding:0;} .pg-doc.mode-image{width:100%;height:${(hIn - m * 2).toFixed(3)}in;}`
      : "";

    return `<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
@page { size: ${wIn}in ${hIn}in; margin: 0; }
html, body { margin: 0; padding: 0; background: #ffffff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
${state.presetsCss}
${imgExtra}
</style>
</head>
<body>
<div class="${doc.className}" style="${inlineVars.join(";")}">${bodyHtml}</div>
</body>
</html>`;
  }

  function pickGrayscaleColorMode(printer) {
    const modes = (printer && printer.color_modes) || [];
    for (const pref of ["Gray", "Grayscale", "DeviceGray", "KGray", "Black"]) {
      const hit = modes.find((m) => m.toLowerCase() === pref.toLowerCase());
      if (hit) return hit;
    }
    return modes.find((m) => /gray|mono|black/i.test(m)) || "";
  }

  function currentPrintOptions() {
    const p = getSelectedPrinter();
    const wantGray = state.grayscale || state.preset === "ink-saver";
    const opts = {
      printer: p ? p.name : "",
      title: $("doc-title").value || "PrintGod",
      paper_size: state.paperSize,
      orientation: state.orientation,
      borderless: state.borderless,
      grayscale: wantGray,
      margin_in: state.borderless ? 0 : state.marginIn,
      duplex: $("duplex-select").value,
      print_quality: $("quality-select").value,
      quality_option_key: (p && p.quality_modes && p.quality_modes.length)
        ? (p.quality_option_key || "cupsPrintQuality")
        : "print-quality",
      copies: Number($("copies-input").value) || 1,
    };
    if (wantGray && p) {
      const grayMode = pickGrayscaleColorMode(p);
      if (grayMode) opts.color_mode = grayMode;
    }
    return opts;
  }

  function buildStaticUi() {
    const grid = $("preset-grid");
    PRESETS.forEach((p) => {
      const btn = document.createElement("button");
      btn.className = "preset-btn" + (p.id === state.preset ? " active" : "");
      btn.dataset.id = p.id;
      btn.innerHTML = `<span class="preset-dot" style="background:${p.dot}"></span><span>${p.label}</span>`;
      btn.addEventListener("click", () => selectPreset(p.id, true, true));
      grid.appendChild(btn);
    });

    const sw = $("swatch-row");
    SWATCHES.forEach((c) => {
      const btn = document.createElement("button");
      btn.className = "swatch" + (c === state.accent ? " active" : "");
      btn.dataset.c = c;
      btn.style.background = c;
      btn.addEventListener("click", () => {
        pushHistory();
        state.accent = c;
        document.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("active", s.dataset.c === c));
        applyDocStyles();
      });
      sw.appendChild(btn);
    });
  }

  function wireEvents() {
    window.addEventListener("resize", updatePaperGeometry);

    // Never navigate away when clicking links inside scraped/pasted content
    $("doc-root").addEventListener("click", (e) => {
      const a = e.target.closest && e.target.closest("a");
      if (a) e.preventDefault();
    });

    $("btn-undo").addEventListener("click", undo);
    $("btn-redo").addEventListener("click", redo);

    $("btn-region").addEventListener("click", () => state.bridge && state.bridge.captureRegion(false));
    $("btn-scroll").addEventListener("click", () => state.bridge && state.bridge.captureScroll());
    $("btn-ocr").addEventListener("click", () => state.bridge && state.bridge.captureRegion(true));
    $("btn-clipboard").addEventListener("click", () => {
      if (!state.bridge) return;
      state.bridge.loadClipboard((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) { renderPayload(res.payload, true); toast("Loaded from clipboard", "ok"); }
        else toast(res.error || "Clipboard empty", "err");
      });
    });

    $("btn-url").addEventListener("click", () => {
      $("url-modal").classList.add("open");
      $("url-input").focus();
      $("url-input").select();
    });
    $("url-cancel").addEventListener("click", () => $("url-modal").classList.remove("open"));
    $("url-go").addEventListener("click", () => {
      const u = $("url-input").value.trim();
      if (!u || !state.bridge) return;
      $("url-modal").classList.remove("open");
      toast("Fetching URL...");
      state.bridge.fetchUrl(u);
    });
    $("url-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("url-go").click();
      if (e.key === "Escape") $("url-cancel").click();
    });

    $("btn-file").addEventListener("click", () => {
      if (!state.bridge) return;
      state.bridge.openFileDialog((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) renderPayload(res.payload, true);
        else if (!res.cancelled) toast(res.error || "Could not open file", "err");
      });
    });

    $("btn-edit").addEventListener("click", () => {
      setEditMode(!state.editMode);
    });
    $("doc-root").addEventListener("input", () => {
      clearTimeout(wireEvents._t);
      wireEvents._t = setTimeout(updatePaperGeometry, 150);
    });
    $("btn-guides").addEventListener("click", () => {
      state.showGuides = !state.showGuides;
      $("btn-guides").classList.toggle("active", state.showGuides);
      $("paper-inner").classList.toggle("show-guides", state.showGuides);
    });
    $("zoom-select").addEventListener("change", (e) => { state.zoom = e.target.value; updatePaperGeometry(); });

    $("font-body").addEventListener("change", (e) => { pushHistory(); state.fontBody = e.target.value; applyDocStyles(); });
    $("font-heading").addEventListener("change", (e) => { pushHistory(); state.fontHeading = e.target.value; applyDocStyles(); });

    $("margin-slider").addEventListener("pointerdown", () => pushHistory());
    $("margin-slider").addEventListener("input", (e) => {
      state.marginIn = Number(e.target.value);
      $("margin-val").textContent = `${state.marginIn.toFixed(2)} in`;
      relayout();
    });
    document.querySelectorAll(".margin-preset").forEach((b) => {
      b.addEventListener("click", () => {
        pushHistory();
        const m = Number(b.dataset.m);
        state.marginIn = m;
        $("margin-slider").value = String(m);
        $("margin-val").textContent = `${m.toFixed(2)} in`;
        relayout();
      });
    });

    $("font-size-slider").addEventListener("pointerdown", () => pushHistory());
    $("font-size-slider").addEventListener("input", (e) => {
      state.fontSize = Number(e.target.value);
      $("font-size-val").textContent = `${state.fontSize.toFixed(1)} pt`;
      applyDocStyles();
    });
    $("line-height-slider").addEventListener("pointerdown", () => pushHistory());
    $("line-height-slider").addEventListener("input", (e) => {
      state.lineHeight = Number(e.target.value);
      $("line-height-val").textContent = state.lineHeight.toFixed(2);
      applyDocStyles();
    });
    $("cols-select").addEventListener("change", (e) => {
      if (e.target.value !== "auto") {
        pushHistory();
        state.cols = e.target.value;
        applyDocStyles();
      }
    });
    $("btn-fill-page").addEventListener("click", runAutoFit);

    // Image ops
    function applyImgOps() {
      if (!state.bridge || !state.origImageB64) return;
      state.bridge.transformImage(state.origImageB64, JSON.stringify(state.imgOps), (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) {
          state.payload.image_b64 = res.image_b64;
          state.imgNatW = res.width || state.imgNatW;
          state.imgNatH = res.height || state.imgNatH;
          rebuildImageDom();
          applyDocStyles();
        }
      });
    }
    $("img-fit").addEventListener("change", (e) => {
      pushHistory();
      state.imgFit = e.target.value;
      syncImageControls();
      applyDocStyles();
    });
    $("img-scale-slider").addEventListener("pointerdown", () => pushHistory());
    $("img-scale-slider").addEventListener("input", (e) => {
      state.imgScale = Number(e.target.value);
      $("img-scale-val").textContent = `${state.imgScale}%`;
      if (state.imgFit === "exact") {
        state.imgFit = "contain";
        $("img-fit").value = "contain";
      }
      applyDocStyles();
    });
    $("btn-img-fit-page").addEventListener("click", () => {
      pushHistory();
      state.imgFit = "contain";
      state.imgScale = 100;
      state.imgAlignX = "center";
      state.imgAlignY = "center";
      if (state.imgRepeat !== 1) {
        state.imgRepeat = 1;
        rebuildImageDom();
      }
      syncImageControls();
      applyDocStyles();
    });
    $("btn-img-fill-page").addEventListener("click", () => {
      pushHistory();
      state.imgFit = "cover";
      state.imgScale = 100;
      state.imgAlignX = "center";
      state.imgAlignY = "center";
      if (state.imgRepeat !== 1) {
        state.imgRepeat = 1;
        rebuildImageDom();
      }
      syncImageControls();
      applyDocStyles();
    });
    document.querySelectorAll(".img-scale-preset").forEach((b) => {
      b.addEventListener("click", () => {
        pushHistory();
        state.imgFit = "contain";
        state.imgScale = Number(b.dataset.s);
        syncImageControls();
        applyDocStyles();
      });
    });
    document.querySelectorAll(".img-size-preset").forEach((b) => {
      b.addEventListener("click", () => {
        pushHistory();
        state.imgFit = "exact";
        state.imgWIn = Number(b.dataset.w);
        state.imgHIn = Number(b.dataset.h);
        syncImageControls();
        applyDocStyles();
      });
    });
    $("img-w-in").addEventListener("change", (e) => {
      const w = Math.max(0.5, Math.min(20, Number(e.target.value) || 4));
      pushHistory();
      state.imgFit = "exact";
      state.imgWIn = w;
      if ($("img-lock-ratio").checked && state.imgNatW > 0 && state.imgNatH > 0) {
        state.imgHIn = Number((w / (state.imgNatW / state.imgNatH)).toFixed(2));
      }
      syncImageControls();
      applyDocStyles();
    });
    $("img-h-in").addEventListener("change", (e) => {
      const h = Math.max(0.5, Math.min(20, Number(e.target.value) || 6));
      pushHistory();
      state.imgFit = "exact";
      state.imgHIn = h;
      if ($("img-lock-ratio").checked && state.imgNatW > 0 && state.imgNatH > 0) {
        state.imgWIn = Number((h * (state.imgNatW / state.imgNatH)).toFixed(2));
      }
      syncImageControls();
      applyDocStyles();
    });
    document.querySelectorAll(".align-btn").forEach((b) => {
      b.addEventListener("click", () => {
        pushHistory();
        state.imgAlignX = b.dataset.x;
        state.imgAlignY = b.dataset.y;
        syncImageControls();
        applyDocStyles();
      });
    });
    $("img-cut-border").addEventListener("change", (e) => {
      pushHistory();
      state.imgCutBorder = e.target.checked;
      applyDocStyles();
    });
    $("btn-img-tile").addEventListener("click", () => {
      pushHistory();
      state.imgRepeat = state.imgRepeat === 1 ? 2 : state.imgRepeat === 2 ? 4 : 1;
      rebuildImageDom();
      syncImageControls();
      applyDocStyles();
    });
    $("btn-img-trim").addEventListener("click", () => { pushHistory(); state.imgOps.trim = !state.imgOps.trim; $("btn-img-trim").classList.toggle("active", state.imgOps.trim); applyImgOps(); });
    $("btn-img-invert").addEventListener("click", () => { pushHistory(); state.imgOps.invert = !state.imgOps.invert; $("btn-img-invert").classList.toggle("active", state.imgOps.invert); applyImgOps(); });
    $("btn-img-wb").addEventListener("click", () => { pushHistory(); state.imgOps.whiteboard = !state.imgOps.whiteboard; $("btn-img-wb").classList.toggle("active", state.imgOps.whiteboard); applyImgOps(); });
    $("btn-img-rot").addEventListener("click", () => { pushHistory(); state.imgOps.rotate = (state.imgOps.rotate + 90) % 360; applyImgOps(); });
    $("btn-img-reset").addEventListener("click", () => {
      pushHistory();
      state.imgOps = { trim: false, invert: false, whiteboard: false, rotate: 0 };
      state.imgFit = "contain";
      state.imgScale = 100;
      state.imgAlignX = "center";
      state.imgAlignY = "center";
      state.imgCutBorder = false;
      state.imgRepeat = 1;
      ["btn-img-trim", "btn-img-invert", "btn-img-wb"].forEach((id) => $(id).classList.remove("active"));
      syncImageControls();
      applyImgOps();
    });
    $("btn-img-copy").addEventListener("click", () => {
      if (!state.bridge || !state.payload.image_b64) return;
      state.bridge.copyImagePng(state.payload.image_b64, (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) toast("Copied PNG to clipboard", "ok");
        else toast(res.error || "Copy failed", "err");
      });
    });
    $("btn-img-save").addEventListener("click", () => {
      if (!state.bridge || !state.payload.image_b64) return;
      state.bridge.saveImagePng(state.payload.image_b64, $("doc-title").value, (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) toast(`Saved PNG to ${res.path}`, "ok");
        else if (!res.cancelled) toast(res.error || "Save failed", "err");
      });
    });
    $("btn-img-ocr").addEventListener("click", () => {
      if (!state.bridge || !state.payload.image_b64) return;
      toast("Running OCR...");
      state.bridge.ocrImage(state.payload.image_b64, (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) {
          renderPayload({ kind: "html", title: state.payload.title, html: res.html, raw_text: res.raw_text }, true);
          toast("Converted screenshot to editable text!", "ok");
        } else toast(res.error || "OCR failed", "err");
      });
    });

    // PDF ops
    $("btn-pdf-apply").addEventListener("click", () => {
      if (!state.bridge || !state.payload.source_path) return;
      const spec = $("pdf-pages").value.trim() || "all";
      state.bridge.setPdfPages(state.payload.source_path, spec, (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) {
          pushHistory();
          state.payload.meta.pages = res.pages;
          state.payload.meta.page_spec = res.page_spec;
          rebuildPdfDom();
          updatePaperGeometry();
        } else toast(res.error || "Failed to load PDF pages", "err");
      });
    });
    $("btn-pdf-extract").addEventListener("click", () => {
      if (!state.bridge || !state.payload.source_path) return;
      const spec = $("pdf-pages").value.trim() || "all";
      state.bridge.extractPdfText(state.payload.source_path, spec, (raw) => {
        const res = JSON.parse(raw);
        if (res.ok) {
          renderPayload({ kind: "html", title: state.payload.title, html: res.html, raw_text: res.raw_text }, true);
          toast("Extracted PDF text for reflow!", "ok");
        } else toast(res.error || "No selectable text found", "err");
      });
    });

    // AI Zhuzh
    function triggerAi(mode, custom = "") {
      if (!state.bridge || state.busy || state.payload.kind !== "html") return;
      const backend = $("ai-backend").value;
      const model = $("ai-model").value;
      const effort = $("ai-effort").value;
      if (!backend) { toast("No AI CLI found", "err"); return; }
      if (!model) { toast("No model selected for this backend", "err"); return; }
      setAiBusy(true);
      state.ai.docId = state.docId;
      state.bridge.runAiZhuzh(JSON.stringify({ backend, model, effort, mode, custom, html: $("doc-root").innerHTML }));
    }
    $("btn-ai-cancel").addEventListener("click", () => state.bridge && state.bridge.cancelAi());
    document.querySelectorAll(".ai-pill").forEach((b) => {
      b.addEventListener("click", () => triggerAi(b.dataset.mode, $("ai-custom").value));
    });
    $("btn-ai-run").addEventListener("click", () => triggerAi("custom", $("ai-custom").value));
    $("ai-backend").addEventListener("change", (e) => {
      savePrefs({ ai: { backend: e.target.value } });
      loadAiModels();
    });
    $("ai-model").addEventListener("change", (e) => {
      const backend = $("ai-backend").value;
      state.ai.prefs.models[backend] = e.target.value;
      savePrefs({ ai: { models: { [backend]: e.target.value } } });
      updateAiEffort();
    });
    $("ai-effort").addEventListener("change", (e) => {
      const backend = $("ai-backend").value;
      state.ai.prefs.efforts[backend] = e.target.value;
      savePrefs({ ai: { efforts: { [backend]: e.target.value } } });
      updateAiInfo();
    });

    // Printer controls
    $("printer-select").addEventListener("change", (e) => {
      populatePrinterControls(getSelectedPrinter());
      relayout();
      savePrefs({ printer: e.target.value });
    });
    $("paper-select").addEventListener("change", (e) => {
      state.paperSize = e.target.value;
      const p = getSelectedPrinter();
      const canB = p && (p.borderless_sizes || []).includes(state.paperSize);
      $("borderless-wrap").classList.toggle("hidden", !canB);
      if (!canB) { state.borderless = false; $("borderless-chk").checked = false; }
      relayout();
      savePrefs({ paper: state.paperSize });
    });
    $("orient-select").addEventListener("change", (e) => {
      state.orientation = e.target.value;
      relayout();
    });
    $("quality-select").addEventListener("change", (e) => {
      state.printQuality = e.target.value;
      savePrefs({ quality: state.printQuality });
    });
    $("grayscale-chk").addEventListener("change", (e) => {
      state.grayscale = e.target.checked;
      applyDocStyles();
    });
    $("borderless-chk").addEventListener("change", (e) => { state.borderless = e.target.checked; relayout(); });
    $("btn-switch-color").addEventListener("click", (e) => {
      const target = e.target.dataset.target;
      if (target) {
        $("printer-select").value = target;
        populatePrinterControls(getSelectedPrinter());
        relayout();
        toast(`Switched to ${target.replace(/_/g, " ")}`, "ok");
      }
    });

    // Print & Save PDF
    $("btn-print").addEventListener("click", () => {
      if (!state.bridge || state.payload.kind === "empty") return;
      setExporting(true); // a second click mid-render would cancel this job
      toast("Rendering & sending to printer...");
      state.bridge.printDocument(buildPrintHtml(), JSON.stringify(currentPrintOptions()));
    });
    $("btn-save-pdf").addEventListener("click", () => {
      if (!state.bridge || state.payload.kind === "empty") return;
      setExporting(true);
      state.bridge.savePdf(buildPrintHtml(), JSON.stringify(currentPrintOptions()));
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      const inEditable = e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.isContentEditable);
      if (e.ctrlKey && e.key.toLowerCase() === "p") { e.preventDefault(); $("btn-print").click(); }
      if (e.ctrlKey && e.key.toLowerCase() === "s") { e.preventDefault(); $("btn-save-pdf").click(); }
      if (!inEditable && e.ctrlKey && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
      if (!inEditable && ((e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "z") || (e.ctrlKey && e.key.toLowerCase() === "y"))) { e.preventDefault(); redo(); }
    });
  }

  function init() {
    buildStaticUi();
    wireEvents();

    new QWebChannel(qt.webChannelTransport, (channel) => {
      const bridge = channel.objects.printgod;
      state.bridge = bridge;

      bridge.regionFinished.connect((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) renderPayload(res.payload, true);
        else if (res.error) toast(res.error, "err");
      });
      bridge.scrollFinished.connect((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) {
          renderPayload(res.payload, true);
          const frames = res.payload.meta && res.payload.meta.frames;
          toast(frames ? `Stitched ${frames} frames!` : "Scroll capture loaded", "ok");
        } else if (res.error) toast(res.error, "err");
      });
      bridge.urlFinished.connect((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) { renderPayload(res.payload, true); toast("Loaded webpage", "ok"); }
        else toast(res.error || "Failed to fetch URL", "err");
      });
      bridge.fileDropped.connect((path) => {
        bridge.openFilePath(path, (raw) => {
          const res = JSON.parse(raw);
          if (res.ok) renderPayload(res.payload, true);
          else toast(res.error || "Could not open file", "err");
        });
      });
      bridge.aiModelsReady.connect((raw) => {
        const res = JSON.parse(raw);
        if (res.ok) state.ai.catalog[res.backend] = res;
        if (res.backend !== $("ai-backend").value) return;
        if (res.ok) { renderAiModels(); return; }
        fillSelect($("ai-model"), [["", "Unavailable"]]);
        fillSelect($("ai-effort"), [["", "-"]]);
        const err = document.createElement("span");
        err.className = "err";
        err.textContent = res.error || "Could not list models";
        $("ai-info").replaceChildren(err);
      });
      bridge.aiFinished.connect((raw) => {
        const res = JSON.parse(raw);
        if (res.run) {
          state.ai.lastRun = res.run;
          const key = `${res.run.backend}/${res.run.requested_model}`;
          state.ai.prefs.resolved[key] = res.run.model;
          savePrefs({ ai: { resolved: { [key]: res.run.model } } });
        }
        setAiBusy(false);
        if (res.cancelled) { toast("AI Zhuzh cancelled"); return; }
        if (res.ok && state.ai.docId !== state.docId) {
          toast("AI result discarded: you opened a different document", "err");
          return;
        }
        if (res.ok && res.html) {
          pushHistory();
          $("doc-root").innerHTML = res.html;
          if (res.title) $("doc-title").value = res.title;
          if (res.suggested_preset) selectPreset(res.suggested_preset, true, false);
          if (res.suggested_columns) { state.cols = String(res.suggested_columns); $("cols-select").value = state.cols; }
          applyDocStyles();
          toast(`Applied with ${res.run.model}${res.run.effort ? `, ${res.run.effort} effort` : ""} (Ctrl+Z to undo)`, "ok");
        } else {
          toast(res.error || "AI request failed", "err");
        }
      });
      bridge.exportFinished.connect((raw) => {
        setExporting(false);
        const res = JSON.parse(raw);
        if (res.cancelled) return;
        if (res.ok) {
          if (res.action === "print") toast(`Sent to printer (${res.job_id})`, "ok");
          else toast(`Saved PDF to ${res.path}`, "ok");
        } else {
          toast(res.error || "Export failed", "err");
        }
      });

      bridge.getInitialState((raw) => {
        const initData = JSON.parse(raw);
        applyTheme(initData.theme);
        state.presetsCss = initData.presetsCss || "";
        state.paperDims = initData.paperDimensions || state.paperDims;
        state.printers = initData.printers || [];
        const saved = initData.settings || {};
        for (const k of ["models", "efforts", "resolved"]) {
          state.ai.prefs[k] = { ...((saved.ai && saved.ai[k]) || {}) };
        }
        if (saved.paper) state.paperSize = saved.paper;
        if (saved.quality) state.printQuality = saved.quality;

        // Printers
        const psel = $("printer-select");
        psel.innerHTML = "";
        if (state.printers.length) {
          state.printers.forEach((p) => {
            const o = document.createElement("option");
            o.value = p.name;
            o.textContent = p.name.replace(/_/g, " ") + (p.is_default ? " ★" : "");
            psel.appendChild(o);
          });
          if (state.printers.some((p) => p.name === saved.printer)) psel.value = saved.printer;
          populatePrinterControls(getSelectedPrinter());
        } else {
          const o = document.createElement("option");
          o.value = ""; o.textContent = "No printers found";
          psel.appendChild(o);
        }

        // Fonts
        const fonts = initData.fonts || [];
        for (const selId of ["font-body", "font-heading"]) {
          const sel = $(selId);
          sel.innerHTML = "";
          const def = document.createElement("option");
          def.value = ""; def.textContent = "Preset default";
          sel.appendChild(def);
          fonts.forEach((f) => {
            const o = document.createElement("option");
            o.value = f; o.textContent = f;
            sel.appendChild(o);
          });
        }

        // AI backends
        const asel = $("ai-backend");
        asel.innerHTML = "";
        const backends = initData.aiBackends || [];
        if (backends.length) {
          backends.forEach((b) => {
            const o = document.createElement("option");
            o.value = b; o.textContent = b;
            asel.appendChild(o);
          });
          asel.value = initData.defaultAiBackend || backends[0];
          loadAiModels();
        } else {
          const o = document.createElement("option");
          o.value = ""; o.textContent = "None installed";
          asel.appendChild(o);
        }

        renderPayload(initData.payload);
        if (initData.startupError) toast(initData.startupError, "err");
      });
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
