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

const ease = t => 1 - Math.pow(1 - t, 3);

function tween(ms, step) {
  return new Promise(done => {
    const t0 = performance.now();
    function f(now) {
      const t = Math.min(1, (now - t0) / ms);
      step(ease(t));
      if (t < 1) requestAnimationFrame(f); else done();
    }
    requestAnimationFrame(f);
  });
}

function lineStyle(d, id) {
  const on = d.selected.includes(id);
  const dim = d.focus !== null && d.focus !== id;
  return {width: d.focus === id ? 3.6 : 2.2, opacity: on ? (dim ? 0.22 : 1) : 0};
}

function setLabel(s, mob) {
  if (!s.label) return;
  s.label.innerHTML = s.labelFmt(mob);
}

// Lines: grow the given traces from their first point, month by month.
function growLines(s, idx, ms) {
  const gd = s.gd, token = (s.token = (s.token || 0) + 1);
  const maxLen = Math.max(...idx.map(i => s.full[i].x.length));
  return tween(ms, p => {
    if (token !== s.token && idx.length > 1) return;   // a newer replay took over
    const xs = [], ys = [], cs = [];
    let shownMob = 0;
    idx.forEach(i => {
      const n = Math.max(1, Math.round(p * maxLen));
      const f = s.full[i];
      xs.push(f.x.slice(0, n)); ys.push(f.y.slice(0, n));
      cs.push(f.customdata ? f.customdata.slice(0, n) : null);
      shownMob = Math.max(shownMob, f.x[Math.min(n, f.x.length) - 1]);
    });
    Plotly.restyle(gd, {x: xs, y: ys, customdata: cs}, idx);
    setLabel(s, shownMob);
  });
}

function styleLines(s, d, ms) {
  const gd = s.gd;
  const idx = d.ids.map((_, i) => i);
  const from = idx.map(i => ({width: gd.data[i].line.width, opacity: gd.data[i].opacity}));
  const to = d.ids.map(id => lineStyle(d, id));
  Plotly.restyle(gd, {hoverinfo: d.ids.map(id => d.selected.includes(id) ? "all" : "skip")}, idx);
  return tween(ms, p => {
    Plotly.restyle(gd, {
      "line.width": idx.map(i => from[i].width + (to[i].width - from[i].width) * p),
      opacity: idx.map(i => from[i].opacity + (to[i].opacity - from[i].opacity) * p),
    }, idx);
  });
}

function growBars(s, idx, ms) {
  if (!idx.length) return Promise.resolve();
  return tween(ms, p => Plotly.restyle(s.gd, {y: idx.map(i => s.full[i].y.map(v => v * p))}, idx));
}

function shrinkBars(s, idx, ms) {
  if (!idx.length) return Promise.resolve();
  return tween(ms, p => Plotly.restyle(s.gd, {y: idx.map(i => s.full[i].y.map(v => v * (1 - p)))}, idx))
    .then(() => Plotly.restyle(s.gd, {visible: false}, idx));
}

function barOpacity(s, d) {
  // per-bar base opacity (faded small groups) x per-vintage highlight dimming
  return d.ids.map((id, i) => s.base[i].map(o => o * (d.focus !== null && d.focus !== id ? 0.3 : 1)));
}

function firstDraw(s, d) {
  s.drawn = true;
  const fig = d.figure;
  s.full = fig.data.map(t => ({x: t.x, y: t.y, customdata: t.customdata}));
  s.base = fig.data.map(t => {
    const o = t.marker && t.marker.opacity;
    return Array.isArray(o) ? o : t.y.map(() => (o === undefined ? 1 : o));
  });
  const sel = d.ids.map(id => d.selected.includes(id));
  let traces;
  if (d.kind === "lines") {
    traces = fig.data.map((t, i) => Object.assign({}, t, {
      x: [t.x[0]], y: [t.y[0]], customdata: t.customdata ? [t.customdata[0]] : undefined,
      opacity: lineStyle(d, d.ids[i]).opacity,
      line: Object.assign({}, t.line, {width: lineStyle(d, d.ids[i]).width}),
      hoverinfo: sel[i] ? "all" : "skip",
    }));
  } else {
    const op = barOpacity(s, d);
    traces = fig.data.map((t, i) => Object.assign({}, t, {
      y: t.y.map(() => 0), visible: sel[i], marker: Object.assign({}, t.marker, {opacity: op[i]}),
    }));
  }
  return Plotly.react(s.gd, traces, fig.layout, d.config).then(() => {
    const idx = d.ids.map((_, i) => i).filter(i => sel[i]);
    return d.kind === "lines" ? growLines(s, idx, d.grow_ms) : growBars(s, idx, d.grow_ms);
  });
}

export default function (component) {
  const { data, parentElement } = component;
  const d = typeof data === "string" ? JSON.parse(data) : data;
  const root = parentElement;
  let s = root.__smooth;
  if (!s) {
    s = root.__smooth = {};
    const wrap = document.createElement("div");
    wrap.className = "sp-wrap";
    s.gd = document.createElement("div");
    wrap.appendChild(s.gd);
    if (d.label) {
      s.label = document.createElement("div");
      s.label.className = "sp-label";
      wrap.appendChild(s.label);
    }
    root.appendChild(wrap);
  }
  s.labelFmt = mob => d.label.replace("{year}", Math.max(1, Math.ceil(mob / 12))).replace("{mob}", mob);

  if (!s.observer) {
    s.width = 0;
    s.observer = new ResizeObserver(entries => {
      const w = entries[0].contentRect.width;
      const wasHidden = s.width === 0;
      s.width = w;
      if (!w || !window.Plotly || !s.d) return;
      if (wasHidden) firstDraw(s, s.d);          // tab opened: draw and grow in
      else if (s.drawn) Plotly.Plots.resize(s.gd);
    });
    s.observer.observe(root);
  }

  loadPlotly().then(() => {
    const replay = s.replay !== d.replay;
    const prev = s.d;
    s.d = d;
    s.replay = d.replay;
    if (!root.getBoundingClientRect().width) { s.drawn = false; return; }  // hidden tab: wait
    if (replay || !prev || !s.drawn) return firstDraw(s, d);

    const added = d.ids.map((id, i) => i).filter(i => d.selected.includes(d.ids[i]) && !prev.selected.includes(d.ids[i]));
    const removed = d.ids.map((id, i) => i).filter(i => !d.selected.includes(d.ids[i]) && prev.selected.includes(d.ids[i]));
    if (d.kind === "lines") {
      if (added.length) {
        Plotly.restyle(s.gd, {x: added.map(i => [s.full[i].x[0]]), y: added.map(i => [s.full[i].y[0]])}, added);
        growLines(s, added, d.add_ms);
      }
      styleLines(s, d, d.style_ms);
    } else {
      shrinkBars(s, removed, d.style_ms);
      if (added.length) {
        Plotly.restyle(s.gd, {visible: true, y: added.map(i => s.full[i].y.map(() => 0))}, added)
          .then(() => growBars(s, added, d.add_ms));
      }
      if (prev.focus !== d.focus) Plotly.restyle(s.gd, {"marker.opacity": barOpacity(s, d)});
    }
  });
}
"""

CSS = """
.sp-wrap { position: relative; }
.sp-label { position: absolute; left: 72px; top: 14px; pointer-events: none;
            font-family: Inter, sans-serif; font-size: 15px; font-weight: 700; color: #2f2f2f; }
.sp-label span { color: #787878; font-weight: 500; margin-left: 6px; }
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


def smooth_plot(fig, ids, selected, focus=None, kind="lines", replay="", label=None, key=None,
                grow_ms=1400, add_ms=900, style_ms=380):
    """Mount the chart. ``fig`` holds ALL series (one trace per id, full data); ``selected`` and
    ``focus`` say which are shown and highlighted. Change ``replay`` to regrow everything."""
    _ensure_plotly_js()
    figure = json.loads(fig.to_json())
    for t, trace in zip(figure["data"], fig.data):  # plain lists (no base64 arrays): the JS slices them
        for k in ("x", "y", "customdata"):
            v = getattr(trace, k, None)
            if v is not None:
                t[k] = _plain(v)
    payload = {
        "figure": figure,
        "ids": [str(i) for i in ids],
        "selected": [str(i) for i in selected],
        "focus": None if focus is None else str(focus),
        "kind": kind,
        "replay": str(replay),
        "label": label,
        "config": {"displayModeBar": False, "responsive": True},
        "grow_ms": grow_ms, "add_ms": add_ms, "style_ms": style_ms,
    }
    return _component(data=json.dumps(payload), key=key)
