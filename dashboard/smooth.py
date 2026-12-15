"""A Plotly chart that stays on the page between Streamlit reruns and animates changes.

st.plotly_chart redraws from scratch on every widget change. This component keeps the chart
alive and works out what changed:

- ``replay`` changed (e.g. a new measure or grouping): every visible series grows from zero.
- a series was added: only that series grows in; the rest stay put.
- a series was removed: it fades out (lines) or shrinks away (bars).
- ``focus`` changed: line widths and tones ease to the new highlight.

Plotly.js is served locally from dashboard/static (copied from the installed plotly package),
so nothing is fetched from the internet.
"""
import hashlib
import json
import math
import shutil
from pathlib import Path

import numpy as np
import plotly
import streamlit as st

STATIC = Path(__file__).parent / "static"


def _ensure_plotly_js():
    target = STATIC / "plotly.min.js"
    if not target.is_file():
        STATIC.mkdir(exist_ok=True)
        shutil.copy(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", target)


JS = r"""
function loadPlotly() {
  if (window.Plotly) return Promise.resolve();
  if (!window.__plotlyLoading) {
    window.__plotlyLoading = new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = "app/static/plotly.min.js";
      s.onload = ok; s.onerror = fail;
      document.head.appendChild(s);
    });
  }
  return window.__plotlyLoading;
}

const ease = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function tween(s, ms, step, chan = "main") {
  // one animation per channel: a newer change on the same channel supersedes the old one
  s.tokens = s.tokens || {};
  const token = (s.tokens[chan] = (s.tokens[chan] || 0) + 1);
  return new Promise(done => {
    const t0 = performance.now();
    function f(now) {
      if (token !== s.tokens[chan]) return done(false);
      const t = Math.min(1, (now - t0) / ms);
      step(ease(t));
      if (t < 1) requestAnimationFrame(f); else done(true);
    }
    requestAnimationFrame(f);
  });
}

const isSel = (d, i) => !d.ids || d.selected.includes(d.ids[i]);
const isArr = v => Array.isArray(v) || ArrayBuffer.isView(v);
const zeroLike = v => (isArr(v) ? Array.from(v, zeroLike) : (v == null ? null : 0));
// mode "pin" (scatter dots): a value appearing holds its place instead of travelling from 0.
// mode "fade" (bars, heatmap tiles): a value vanishing eases down to 0 before it clears.
function lerp(a, b, p, mode) {
  if (isArr(b)) return Array.from(b, (bi, i) => lerp(isArr(a) ? a[i] : null, bi, p, mode));
  const an = typeof a === "number", pin = mode === "pin";
  if (b == null) return an && p < 1 && mode === "fade" ? a * (1 - p) : null;
  if (typeof b !== "number") return b;
  const a0 = an ? a : (pin ? b : 0);
  return a0 + (b - a0) * p;
}

// ---------------------------------------------------------------- lines (vintage curves)

function lineStyle(d, i) {
  const id = d.ids[i], on = isSel(d, i);
  const dim = d.focus !== null && d.focus !== id && d.focus !== d.base_of[i];
  const hi = d.focus !== null && (d.focus === id || d.focus === d.base_of[i]);
  return {width: hi ? 3.6 : 2.2, opacity: on ? (dim ? 0.2 : 1) : 0};
}

const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function labelText(d, x) {
  if (typeof x === "string") {               // calendar date "YYYY-MM-DD"
    const [y, m] = x.split("-");
    return `${MONTHS[+m - 1]} ${y}`;
  }
  return d.label.replace("{year}", Math.max(1, Math.ceil(x / 12))).replace("{mob}", x);
}

function growLines(s, d, idx, ms) {
  const maxLen = Math.max(...idx.map(i => cutLen(s, s.full[i])));
  return tween(s, ms, p => {
    const n = Math.max(1, Math.round(p * maxLen));
    const xs = [], ys = [], cs = [];
    let last = null, lastLen = 0;
    idx.forEach(i => {
      const f = s.full[i], k = Math.min(n, cutLen(s, f));
      xs.push(f.x.slice(0, k)); ys.push(f.y.slice(0, k));
      cs.push(f.customdata ? f.customdata.slice(0, k) : null);
      if (k >= lastLen) { lastLen = k; last = f.x[k - 1]; }
    });
    Plotly.restyle(s.gd, {x: xs, y: ys, customdata: cs}, idx);
    if (s.label && last !== null) s.label.innerHTML = labelText(d, last);
    if (s.cut === null && last !== null) setSlider(s, last);   // the thumb rides along as lines grow
  });
}

// ---- time slider under line charts: scrub through months on book (or calendar months) by hand
function cutLen(s, f) {
  if (s.cut === null || s.cut === undefined) return f.x.length;
  let k = 0;
  while (k < f.x.length && f.x[k] <= s.cut) k++;
  return k;                                   // 0: this vintage hasn't started yet (calendar axis)
}
function setSlider(s, x) {
  if (!s.slider || !s.steps) return;
  const i = s.steps.indexOf(x);
  if (i >= 0) s.slider.value = i;
}
function buildSlider(s, d) {
  const all = new Set();
  d.figure.data.forEach(t => (t.x || []).forEach(v => all.add(v)));
  s.steps = [...all].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  s.cut = null;
  s.slider.max = s.steps.length - 1;
  s.slider.value = 0;
}
function applyCut(s, d) {
  const idx = d.ids.map((_, i) => i);
  const ks = idx.map(i => cutLen(s, s.full[i]));
  Plotly.restyle(s.gd, {
    x: idx.map((i, j) => s.full[i].x.slice(0, ks[j])),
    y: idx.map((i, j) => s.full[i].y.slice(0, ks[j])),
    customdata: idx.map((i, j) => (s.full[i].customdata || []).slice(0, ks[j])),
  }, idx);
  s.label.innerHTML = labelText(d, s.cut === null ? s.steps[s.steps.length - 1] : s.cut);
}

function styleLines(s, d, ms) {
  const gd = s.gd, idx = d.ids.map((_, i) => i);
  const from = idx.map(i => ({width: gd.data[i].line.width, opacity: gd.data[i].opacity}));
  const to = idx.map(i => lineStyle(d, i));
  Plotly.restyle(gd, {hoverinfo: idx.map(i => (isSel(d, i) ? "all" : "skip"))}, idx);
  const t0 = performance.now();
  // own loop (not tween) so it can run alongside a growing line
  (function f(now) {
    const p = ease(Math.min(1, (now - t0) / ms));
    Plotly.restyle(gd, {
      "line.width": idx.map(i => from[i].width + (to[i].width - from[i].width) * p),
      opacity: idx.map(i => from[i].opacity + (to[i].opacity - from[i].opacity) * p),
    }, idx);
    if (p < 1) requestAnimationFrame(f);
  })(t0);
}

function drawLines(s, d) {
  const fig = d.figure;
  s.full = fig.data.map(t => ({x: t.x, y: t.y, customdata: t.customdata}));
  buildSlider(s, d);
  const traces = fig.data.map((t, i) => Object.assign({}, t, {
    x: [t.x[0]], y: [t.y[0]], customdata: t.customdata ? [t.customdata[0]] : undefined,
    opacity: lineStyle(d, i).opacity,
    line: Object.assign({}, t.line, {width: lineStyle(d, i).width}),
    hoverinfo: isSel(d, i) ? "all" : "skip",
  }));
  return Plotly.react(s.gd, traces, fig.layout, d.config)
    .then(() => growLines(s, d, d.ids.map((_, i) => i).filter(i => isSel(d, i)), d.grow_ms));
}

// event bands (shapes) for vintages being added/removed fade in/out instead of popping
function fadeShapes(s, d, prev) {
  const key = sh => JSON.stringify([sh.x0, sh.x1, sh.fillcolor]);
  const was = (prev.figure.layout.shapes || []), now = (d.figure.layout.shapes || []);
  if (JSON.stringify(was) === JSON.stringify(now)) return;
  const nowKeys = new Set(now.map(key)), wasKeys = new Set(was.map(key));
  const all = [...now, ...was.filter(sh => !nowKeys.has(key(sh)))];
  if (JSON.stringify((prev.figure.layout.annotations || [])) !== JSON.stringify(d.figure.layout.annotations || [])) {
    Plotly.relayout(s.gd, {annotations: d.figure.layout.annotations || []});
  }
  tween(s, d.style_ms * 2, p => {
    Plotly.relayout(s.gd, {shapes: all.map(sh => Object.assign({}, sh, {
      opacity: nowKeys.has(key(sh)) ? (wasKeys.has(key(sh)) ? 1 : p) : 1 - p}))});
  }, "shapes").then(done => { if (done) Plotly.relayout(s.gd, {shapes: now}); });
}

function updateLines(s, d, prev) {
  fadeShapes(s, d, prev);
  const n = d.ids.length;
  const added = [...Array(n).keys()].filter(i => isSel(d, i) && !isSel(prev, i));
  // data changed under the same ids (e.g. a different mix year): glide each line to its new values
  if (d.data_sig !== prev.data_sig) {
    const old = s.full;
    s.full = d.figure.data.map(t => ({x: t.x, y: t.y, customdata: t.customdata}));
    const idx = [...Array(n).keys()].filter(i => !added.includes(i));
    const ys0 = idx.map(i => Array.from(s.gd.data[i].y));
    tween(s, d.style_ms * 2, p => {
      Plotly.restyle(s.gd, {
        x: idx.map(i => s.full[i].x.slice(0, ys0[idx.indexOf(i)].length)),
        y: idx.map((i, j) => lerp(ys0[j], s.full[i].y.slice(0, ys0[j].length), p)),
        customdata: idx.map((i, j) => (s.full[i].customdata || []).slice(0, ys0[j].length)),
      }, idx);
    }, "glide");
  }
  if (added.length) {
    Plotly.restyle(s.gd, {x: added.map(i => [s.full[i].x[0]]), y: added.map(i => [s.full[i].y[0]])}, added);
    growLines(s, d, added, d.add_ms);
  }
  styleLines(s, d, d.style_ms);
}

// ---------------------------------------------------------------- morph (bars, heatmaps, scatter)

function numKeys(t) {
  if (t.type === "bar") return t.orientation === "h" ? ["x"] : ["y"];
  if (t.type === "heatmap") return ["z"];
  return ["x", "y"];
}

function shapeSig(fig) {
  return JSON.stringify(fig.data.map(t => {
    const o = {type: t.type, n: (t[numKeys(t)[0]] || []).length};
    if (t.type === "bar") o.c = t.orientation === "h" ? t.y : t.x;
    if (t.type === "heatmap") o.c = [t.x, t.y];
    return o;
  }));
}

function heatText(t, z) {
  const m = t.meta && t.meta.text;
  if (!m) return t.text;
  return z.map((row, i) => row.map((v, j) => (v == null ? "" :
    (v * 100).toFixed(m.dp) + "%" + ((m.suffix && m.suffix[i] && m.suffix[i][j]) || ""))));
}

function targets(d) {
  return d.figure.data.map((t, i) => {
    const o = {};
    numKeys(t).forEach(k => { o[k] = isSel(d, i) ? t[k] : zeroLike(t[k]); });
    return o;
  });
}

function barOpacity(t, d, i) {
  const base = t.marker && t.marker.opacity;
  const dim = d.focus !== null && d.ids && d.focus !== d.ids[i] ? 0.3 : 1;
  return Array.isArray(base) ? base.map(o => o * dim) : (base === undefined ? 1 : base) * dim;
}

function build(d, cur, vis) {
  return d.figure.data.map((t, i) => {
    const c = Object.assign({}, t, cur[i], {visible: vis[i]});
    if (t.type === "heatmap") c.text = heatText(t, cur[i].z);
    if (t.type === "bar") c.marker = Object.assign({}, t.marker, {opacity: barOpacity(t, d, i)});
    return c;
  });
}

function layoutAt(from, to, p) {
  const l = JSON.parse(JSON.stringify(to));
  ["xaxis", "yaxis"].forEach(ax => {
    const a = from && from[ax] && from[ax].range, b = to[ax] && to[ax].range;
    if (Array.isArray(a) && Array.isArray(b) && typeof b[0] === "number") l[ax].range = lerp(a, b, p);
  });
  return l;
}

function morph(s, d, fromCur, fromLayout, ms) {
  const tgt = targets(d);
  const sel = d.figure.data.map((_, i) => isSel(d, i));
  const visDuring = sel.map((v, i) => v || (s.vis ? s.vis[i] : false));
  return tween(s, ms, p => {
    const cur = tgt.map((o, i) => {
      const c = {};
      const mode = d.figure.data[i].type === "scatter" ? "pin" : "fade";
      Object.keys(o).forEach(k => { c[k] = lerp(fromCur[i] && fromCur[i][k], o[k], p, mode); });
      return c;
    });
    s.cur = cur;
    Plotly.react(s.gd, build(d, cur, visDuring), layoutAt(fromLayout, d.figure.layout, p), d.config);
  }).then(done => {
    if (!done) return false;
    s.cur = tgt; s.vis = sel;
    Plotly.react(s.gd, build(d, tgt, sel), d.figure.layout, d.config);
    return true;
  });
}

function drawMorph(s, d) {
  const fig = d.figure;
  const isScatter = fig.data.every(t => t.type === "scatter");
  const start = isScatter ? targets(d) : targets(d).map(o => {
    const z = {}; Object.keys(o).forEach(k => { z[k] = zeroLike(o[k]); }); return z;
  });
  s.vis = fig.data.map((_, i) => isSel(d, i));
  s.layout = fig.layout;
  return morph(s, d, start, fig.layout, d.grow_ms);
}

// ---- text cross-fade: titles, axis titles and category labels fade out, swap, fade in (never a hard switch)
const FADE_MS = 220;
const sleep = ms => new Promise(r => setTimeout(r, ms));
function textSig(fig) {
  const l = fig.layout || {}, t = o => (o && o.title && (o.title.text || o.title)) || "";
  return JSON.stringify([t(l), t(l.xaxis), t(l.yaxis), (l.annotations || []).map(a => [a.text, a.hovertext])]);
}
function fadeOut(s, cats) {
  s.wrap.classList.add("sp-fade-t");
  if (cats) s.wrap.classList.add("sp-fade-c");
}
function fadeIn(s) {
  // two frames so Plotly has drawn the new text (at opacity 0) before it transitions back in
  requestAnimationFrame(() => requestAnimationFrame(() => s.wrap.classList.remove("sp-fade-t", "sp-fade-c")));
}

function updateMorph(s, d, prev) {
  const catsChanged = shapeSig(d.figure) !== shapeSig(prev.figure);
  const textChanged = catsChanged || textSig(d.figure) !== textSig(prev.figure);
  if (catsChanged) {
    // new groups (e.g. FICO -> LTV): old bars/tiles ease out with their labels, new ones grow in
    fadeOut(s, true);
    const out = Object.assign({}, prev, {ids: prev.figure.data.map((_, i) => i), selected: []});
    return morph(s, out, s.cur || targets(prev), s.layout, FADE_MS + 60).then(done => {
      if (!done) return;
      const p = drawMorph(s, d);
      fadeIn(s);
      return p;
    });
  }
  if (textChanged) { fadeOut(s, false); sleep(FADE_MS).then(() => fadeIn(s)); }
  const from = s.cur, fromLayout = s.layout;
  s.layout = d.figure.layout;
  return morph(s, d, from, fromLayout, d.morph_ms);
}


// ---- legend for line charts: the year at the tip of each line, plus a small line-style key.
// One frame loop reads where each line currently ends, so the labels ride along with growth,
// the time slider, glides, fades and resizes without each animation having to move them.
function legendLoop(s) {
  if (s.legendRun) return;
  s.legendRun = true;
  const f = () => { try { placeLegend(s); } catch (e) { /* chart mid-redraw */ } requestAnimationFrame(f); };
  requestAnimationFrame(f);
}

function syncEndLabels(s, d) {
  const want = d.kind === "lines" ? (d.end_labels || []) : [];
  s.endEls = s.endEls || [];
  want.forEach((text, i) => {
    let el = s.endEls[i];
    if (text == null) { if (el) { el.remove(); s.endEls[i] = null; } return; }
    if (!el) {
      el = s.endEls[i] = document.createElement("div");
      el.className = "sp-end";
      el.style.opacity = 0;
      // hovering a label highlights its vintage, the same way as the Highlight control
      el.addEventListener("mouseenter", () => {
        if (s.d && s.d.ids) styleLines(s, Object.assign({}, s.d, {focus: s.d.ids[i]}), s.d.style_ms);
      });
      el.addEventListener("mouseleave", () => { if (s.d) styleLines(s, s.d, s.d.style_ms); });
      s.wrap.appendChild(el);
    }
    el.textContent = text;
  });
  s.endEls.slice(want.length).forEach(el => el && el.remove());
  s.endEls.length = want.length;
}

function syncKey(s, d) {
  const items = d.kind === "lines" ? d.style_key : null;
  const sig = JSON.stringify(items || null);
  if (sig === s.keySig) return;
  s.keySig = sig;
  const swatch = dash => `<svg width="22" height="10"><line x1="1" y1="5" x2="21" y2="5" stroke="#787878"`
    + ` stroke-width="2.2"${dash ? ' stroke-dasharray="5 3"' : ""}/></svg>`;
  const fill = () => {
    s.keyEl.innerHTML = (items || []).map(([text, dash]) =>
      `<span>${swatch(dash)}${text.replace(/</g, "&lt;")}</span>`).join("");
    s.keyEl.style.opacity = items ? 1 : 0;
  };
  // cross-fade: out, swap the text, back in (never a hard switch)
  if (s.keyEl.innerHTML && s.keyEl.style.opacity !== "0") { s.keyEl.style.opacity = 0; sleep(FADE_MS).then(fill); }
  else fill();
}

function placeLegend(s) {
  const d = s.d, gd = s.gd, fl = gd && gd._fullLayout;
  if (!d || d.kind !== "lines" || !fl || !fl.xaxis || !fl.yaxis || !gd.data) return;
  const xa = fl.xaxis, ya = fl.yaxis, sz = fl._size;
  s.keyEl.style.right = (fl.width - sz.l - sz.w + 34) + "px";
  const shown = [];
  (s.endEls || []).forEach((el, i) => {
    if (!el) return;
    const t = gd.data[i];
    let k = t && t.y ? t.y.length - 1 : -1;
    while (k >= 0 && (t.y[k] == null || Number.isNaN(t.y[k]))) k--;
    const op = t ? (t.opacity === undefined ? 1 : t.opacity) : 0;
    if (k < 0 || op <= 0.01) { el.style.opacity = 0; el.style.pointerEvents = "none"; return; }
    const x = sz.l + xa.l2p(xa.d2l(t.x[k])), y = sz.t + ya.l2p(ya.d2l(t.y[k]));
    shown.push({el, x, y, op, bold: (t.line && t.line.width) > 3, color: t.line && t.line.color});
  });
  // nudge labels that would overlap (lines ending close together) apart vertically
  shown.sort((a, b) => a.y - b.y);
  shown.forEach((a, j) => {
    for (let m = 0; m < j; m++) {
      const b = shown[m];
      if (Math.abs(a.x - b.x) < 44 && a.y - b.y < 15) a.y = b.y + 15;
    }
  });
  shown.forEach(a => {
    a.el.style.transform = `translate(${a.x + 6}px, ${a.y - 9}px)`;
    a.el.style.opacity = a.op;
    a.el.style.color = a.color;
    a.el.style.fontWeight = a.bold ? 700 : 600;
    a.el.style.pointerEvents = a.op > 0.5 ? "auto" : "none";
  });
}

// ---------------------------------------------------------------- entry

function draw(s, d) {
  s.drawn = true;
  return d.kind === "lines" ? drawLines(s, d) : drawMorph(s, d);
}

export default function (component) {
  const { data, parentElement } = component;
  const d = typeof data === "string" ? JSON.parse(data) : data;
  const root = parentElement;
  let s = root.__smooth;
  if (!s) {
    s = root.__smooth = {drawn: false};
    const wrap = document.createElement("div");
    wrap.className = "sp-wrap";
    s.wrap = wrap;
    s.gd = document.createElement("div");
    wrap.appendChild(s.gd);
    s.label = document.createElement("div");
    s.label.className = "sp-label";
    wrap.appendChild(s.label);
    s.slider = document.createElement("input");
    s.slider.type = "range"; s.slider.min = 0; s.slider.step = 1; s.slider.className = "sp-slider";
    s.slider.setAttribute("aria-label", "Scroll through time");
    s.slider.addEventListener("input", () => {
      if (!s.d || s.d.kind !== "lines") return;
      s.tokens = s.tokens || {}; s.tokens.main = (s.tokens.main || 0) + 1;   // stop any growth in progress
      const i = +s.slider.value;
      s.cut = i >= s.steps.length - 1 ? null : s.steps[i];
      applyCut(s, s.d);
    });
    wrap.appendChild(s.slider);
    s.keyEl = document.createElement("div");
    s.keyEl.className = "sp-key";
    s.keyEl.style.opacity = 0;
    wrap.appendChild(s.keyEl);
    root.appendChild(wrap);
    s.observer = new ResizeObserver(entries => {
      const w = entries[0].contentRect.width;
      if (!w) { s.drawn = false; return; }                 // tab hidden
      if (!window.Plotly || !s.d) return;
      if (!s.drawn) draw(s, s.d);                           // tab opened: draw and grow in
      else Plotly.Plots.resize(s.gd);
    });
    s.observer.observe(root);
  }
  s.label.style.display = d.label ? "block" : "none";
  s.slider.style.display = d.kind === "lines" ? "block" : "none";

  loadPlotly().then(() => {
    const prev = s.d;
    s.d = d;
    syncEndLabels(s, d);
    syncKey(s, d);
    if (d.kind === "lines") legendLoop(s);
    if (!root.getBoundingClientRect().width) { s.drawn = false; return; }   // hidden: wait
    if (!s.drawn || !prev) return draw(s, d);
    if (d.kind === "lines") {
      if (textSig(d.figure) !== textSig(prev.figure)) { fadeOut(s, false); sleep(FADE_MS).then(() => fadeIn(s)); }
      if (d.replay !== prev.replay) return draw(s, d);
      return updateLines(s, d, prev);
    }
    return updateMorph(s, d, prev);
  });
}
"""

CSS = """
.sp-wrap { position: relative; }
.sp-wrap .g-gtitle, .sp-wrap .g-xtitle, .sp-wrap .g-ytitle, .sp-wrap .annotation,
.sp-wrap .xaxislayer-above, .sp-wrap .yaxislayer-above { transition: opacity 220ms ease; }
.sp-wrap.sp-fade-t .g-gtitle, .sp-wrap.sp-fade-t .g-xtitle, .sp-wrap.sp-fade-t .g-ytitle,
.sp-wrap.sp-fade-t .annotation, .sp-wrap.sp-fade-c .xaxislayer-above,
.sp-wrap.sp-fade-c .yaxislayer-above { opacity: 0; }
.sp-slider { -webkit-appearance: none; appearance: none; display: block; width: calc(100% - 131px);
             margin: 10px 56px 18px 75px; height: 4px; border-radius: 2px; background: #dcd9d2;
             outline: none; cursor: ew-resize; }
.sp-slider::-webkit-slider-thumb { -webkit-appearance: none; width: 16px; height: 16px; border-radius: 50%;
             background: #7a5c9e; border: 3px solid #fdfcfb; box-shadow: 0 0 0 1px #7a5c9e; }
.sp-slider::-moz-range-thumb { width: 12px; height: 12px; border-radius: 50%; background: #7a5c9e;
             border: 3px solid #fdfcfb; box-shadow: 0 0 0 1px #7a5c9e; }
.sp-slider:focus-visible::-webkit-slider-thumb { box-shadow: 0 0 0 3px #d7cee2; }
.sp-label { position: absolute; left: 72px; top: 84px; pointer-events: none;
            font-family: Inter, sans-serif; font-size: 15px; font-weight: 700; color: #2f2f2f; }
.sp-label span { color: #787878; font-weight: 500; margin-left: 6px; }
.sp-end { position: absolute; left: 0; top: 0; white-space: nowrap; font-size: 12px; line-height: 18px;
          font-family: "DM Sans", sans-serif; cursor: default; will-change: transform; }
.sp-key { position: absolute; top: 22px; display: flex; gap: 18px; pointer-events: none;
          font-family: "DM Sans", sans-serif; font-size: 13px; color: #787878; transition: opacity 220ms ease; }
.sp-key span { display: inline-flex; align-items: center; gap: 6px; }
"""

_component = st.components.v2.component("smooth_plot", js=JS, css=CSS, isolate_styles=False)


def _plain(v):
    """Array-like -> nested lists of JSON-safe values (NaN -> None)."""
    out = np.asarray(v, dtype=object).tolist()

    def fix(x):
        if isinstance(x, list):
            return [fix(i) for i in x]
        if isinstance(x, float) and math.isnan(x):
            return None
        return x.item() if hasattr(x, "item") else x

    return fix(out)


def smooth_plot(fig, ids=None, selected=None, focus=None, kind="morph", replay="", label=None, key=None,
                base_of=None, end_labels=None, style_key=None,
                grow_ms=1400, add_ms=900, style_ms=380, morph_ms=650):
    """Mount the chart.

    ``fig`` holds ALL series (one trace per id, full data); ``selected`` and ``focus`` say which are
    shown and highlighted. kind="lines": change ``replay`` to regrow every line; other changes fade,
    grow or glide. kind="morph" (bars, heatmaps, scatter): values glide to their new state; a change
    of categories regrows. ``base_of`` maps a derived line (e.g. a mix-adjusted curve) to its
    vintage so highlighting the vintage highlights both.

    Line charts only: ``end_labels`` gives one text per trace (None for no label), drawn in the
    line's colour at its current tip; ``style_key`` is a list of (text, dashed) pairs shown as a
    small line-style key in the title row, or None for no key.
    """
    _ensure_plotly_js()
    figure = json.loads(fig.to_json())
    for t, trace in zip(figure["data"], fig.data):  # plain lists (no base64 arrays): the JS slices them
        for k in ("x", "y", "z", "customdata"):
            v = getattr(trace, k, None)
            if v is not None:
                t[k] = _plain(v)
    ids = None if ids is None else [str(i) for i in ids]
    payload = {
        "figure": figure,
        "ids": ids,
        "selected": [str(i) for i in (selected if selected is not None else (ids or []))],
        "focus": None if focus is None else str(focus),
        "base_of": [str(b) if b is not None else None for b in (base_of or ids or [])],
        "kind": kind,
        "replay": str(replay),
        "label": label,
        "end_labels": None if end_labels is None else [None if t is None else str(t) for t in end_labels],
        "style_key": None if not style_key else [[str(t), bool(dash)] for t, dash in style_key],
        "data_sig": hashlib.md5(json.dumps([t.get("y") for t in figure["data"]]).encode()).hexdigest(),
        "config": {"displayModeBar": False, "responsive": True},
        "grow_ms": grow_ms, "add_ms": add_ms, "style_ms": style_ms, "morph_ms": morph_ms,
    }
    return _component(data=json.dumps(payload), key=key)
