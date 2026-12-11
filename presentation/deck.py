"""Figures and numbers for the findings slides.

Reuses the dashboard's data loader (aggregate tables only, never loan-level data), its Plotly
template and its chart builders, so every chart looks exactly like the dashboard. The dashboard's
charts are built for an animated component that hides some traces; the helpers here pick the
traces a static slide needs and swap the dashboard's "use the controls" tooltips for slide ones.

Every number quoted on a slide comes from ``facts()``, so the text always matches the data.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import charts  # noqa: E402
import data as ddata  # noqa: E402
from freddie import config  # noqa: E402
from theme import THEME, register_plotly_template, year_colors  # noqa: E402

register_plotly_template()
D = ddata.load()
YEARS = D.years
COLORS = year_colors(YEARS)
SLIDE_W = 1190                     # chart width on a full-width slide (slides are 1280 x 720)
PLOTLY_CONFIG = {"displayModeBar": False, "responsive": False}
LOSS_CODES = ["02", "03", "09", "15"]  # third-party sale, short sale, REO disposition, note sale


# ---------------------------------------------------------------- numbers


def pct(x, dp=1):
    return f"{x * 100:.{dp}f}%"


def _at(year, mob, col="cum_default_rate"):
    g = D.year_curves[(D.year_curves["year"] == year) & (D.year_curves["mob"] == mob)]
    return float(g[col].iloc[0]) if len(g) else float("nan")


def _smoothed_hazard(year):
    g = D.year_curves[D.year_curves["year"] == year].sort_values("mob")
    return g["mob"].to_numpy(), g["default_hazard_rate"].rolling(6, center=True, min_periods=1).mean().to_numpy()


def mix_adjusted_at(segment_type, year, mix_year, mob=36):
    adj = ddata.mix_adjusted_curve(D, segment_type, year, mix_year).set_index("mob")["cum_default_rate"]
    return float(adj.get(mob, np.nan))


def facts():
    """Every figure the slides quote, computed from the loaded tables."""
    yc = D.year_curves
    worst = max(YEARS, key=lambda y: _at(y, 36))
    best_recent = YEARS[-1]
    f = {"worst": worst, "recent": best_recent, "is_sample": D.is_sample}
    f["n_loans"] = int(yc.groupby("year")["n_loans"].first().sum())
    f["n_per_year"] = int(yc.groupby("year")["n_loans"].first().iloc[0])
    f["max_mob"] = {y: int(yc.loc[yc["year"] == y, "mob"].max()) for y in YEARS}
    f["mob36"] = {y: _at(y, 36) for y in YEARS}
    f["mob60"] = {y: _at(y, 60) for y in YEARS}
    f["final"] = {y: _at(y, f["max_mob"][y]) for y in YEARS}
    f["final_prepay"] = {y: _at(y, f["max_mob"][y], "cum_prepay_rate") for y in YEARS}
    f["prepay60"] = {y: _at(y, 60, "cum_prepay_rate") for y in YEARS}
    f["ratio36"] = f["mob36"][worst] / f["mob36"][best_recent]
    # hazard peaks: loan age and approximate calendar month
    f["peak"] = {}
    for y in YEARS:
        mobs, h = _smoothed_hazard(y)
        i = int(np.nanargmax(h))
        f["peak"][y] = (int(mobs[i]), float(h[i]), charts.calendar_label(y, mobs[i]).lstrip("~"))
    # mix adjustment: worst vintage re-weighted to the most recent vintage's mix, one dimension at a time
    f["adj"] = {s: mix_adjusted_at(s, worst, best_recent) for s in ["credit_score", "score_x_ltv", "dti", "cltv",
                                                                     "loan_purpose", "ltv"]}
    gap = f["mob36"][worst] - f["mob36"][best_recent]
    f["explained"] = {s: (f["mob36"][worst] - v) / gap for s, v in f["adj"].items()}
    # FICO mix shift
    mix = D.segment_fixed[(D.segment_fixed["segment_type"] == "credit_score")].drop_duplicates(["year", "segment_value"])
    share = mix.pivot_table(index="segment_value", columns="year", values="share_of_year")
    f["share_740"] = {y: float(share.loc["740+", y]) for y in YEARS}
    f["share_sub680"] = {y: float(share.reindex(["<620", "620-679"])[y].sum()) for y in YEARS}
    # FICO x LTV corners for the worst vintage
    sx = D.segment_fixed[(D.segment_fixed["segment_type"] == "score_x_ltv") & (D.segment_fixed["year"] == worst)
                         & (D.segment_fixed["mob"] == 36)].set_index("segment_value")
    f["corner_bad"] = (float(sx.loc["<620 | >90", "cum_default_rate"]), int(sx.loc["<620 | >90", "n_loans"]))
    f["corner_good"] = (float(sx.loc["740+ | <=60", "cum_default_rate"]), int(sx.loc["740+ | <=60", "n_loans"]))
    # small cohorts (<300 loans) among the headline bands
    sm = D.segment_fixed[D.segment_fixed["small_cohort"].astype(bool)
                         & D.segment_fixed["segment_type"].isin(["credit_score", "ltv", "dti"])
                         & (D.segment_fixed["segment_value"] != config.UNKNOWN)]
    f["small"] = (sm.drop_duplicates(["year", "segment_type", "segment_value"])
                  [["year", "segment_type", "segment_value", "n_loans"]].sort_values("n_loans").to_dict("records"))
    # COVID: share of the recent vintage's defaults that arrived inside the forbearance window, and
    # how many of its loans ever left the book through a loss-type exit
    lo, hi = charts.event_mob_window(best_recent, *charts.EVENTS[1][:2])
    g = yc[yc["year"] == best_recent].set_index("mob")["cum_default_rate"]
    before = float(g.get(lo - 1, 0.0))
    f["covid_mobs"] = (lo, min(hi, f["max_mob"][best_recent]))
    f["covid_jump"] = (before, float(g.get(min(hi, g.index.max()))))
    f["covid_share"] = (f["covid_jump"][1] - f["covid_jump"][0]) / f["final"][best_recent]
    f["n_defaults_recent"] = round(f["final"][best_recent] * f["n_per_year"])
    lc = config.TABLES_DIR / f"loss_code_check_{best_recent}.csv"
    if lc.is_file():
        t = pd.read_csv(lc, dtype={"zero_balance_code": "string"})
        f["loss_exits_recent"] = int(t[t["zero_balance_code"].isin(LOSS_CODES)]["n_loans"].sum())
    else:
        f["loss_exits_recent"] = None
    return f


# ---------------------------------------------------------------- figure helpers


def _info(fig, text):
    """Replace the (i) tooltip (always the last annotation from charts.header) with slide wording."""
    fig.layout.annotations[-1].hovertext = text
    return fig


def _end_labels(fig, years, x_last, y_last):
    """Year labels at the end of each line, in the line's colour (the slide has no pills legend)."""
    for y in years:
        fig.add_annotation(x=x_last[y], y=y_last[y], text=f"<b>{y}</b>", showarrow=False, xanchor="left",
                           xshift=6, font=dict(size=13, color=COLORS[y], family=THEME["font_display"]))
    return fig


def _keep(fig, names):
    fig.data = tuple(tr for tr in fig.data if tr.name in names)
    return fig


def _size(fig, height, width=SLIDE_W):
    fig.update_layout(width=width, height=height, autosize=False)
    return fig


def curves(metric="cum_default_rate", x_mode="mob", height=430, width=SLIDE_W, info=None, end_labels=True):
    """Vintage curves, one solid line per vintage (the dashboard's chart, without its hidden duplicates)."""
    fig = charts.curves_figure(D, YEARS, COLORS, metric, x_mode, mix=None, shade_years=[])
    _keep(fig, {str(y) for y in YEARS})
    xl, yl = {}, {}
    for tr in fig.data:
        y = int(tr.name)
        vals = np.asarray(tr.y, float)
        i = int(np.where(~np.isnan(vals))[0][-1])
        xl[y], yl[y] = tr.x[i], vals[i]
    if end_labels:
        _end_labels(fig, YEARS, xl, yl)
        fig.update_layout(margin=dict(r=60))
    if info:
        # charts.curves_figure puts the (i) annotation last before our labels; find it by its glyph
        for a in fig.layout.annotations:
            if a.text == "ⓘ":
                a.hovertext = info
    return _size(fig, height, width)


def mix_adjusted(segment_type="credit_score", height=430, width=SLIDE_W):
    """Worst vintage: actual curve (solid) and re-weighted to the recent vintage's mix (dashed)."""
    f = facts()
    worst, recent = f["worst"], f["recent"]
    fig = charts.curves_figure(D, [worst, recent], COLORS, "cum_default_rate", "mob",
                               mix=(segment_type, recent), shade_years=[])
    _keep(fig, {str(worst), str(recent), f"{worst} at {recent} mix"})
    fig.update_xaxes(range=[0, 120])
    adj36 = mix_adjusted_at(segment_type, worst, recent)
    points = [(f["mob36"][worst], f"<b>{worst} actual</b> · {pct(f['mob36'][worst])}", COLORS[worst], -90, -40, "right"),
              (adj36, f"<b>{worst} at {recent} FICO mix</b> · {pct(adj36)}", COLORS[worst], -150, -6, "right"),
              (f["mob36"][recent], f"<b>{recent} actual</b> · {pct(f['mob36'][recent])}", COLORS[recent], 70, 22, "left")]
    for yv, label, color, ax, ay, anchor in points:
        fig.add_annotation(x=36, y=yv, text=label, showarrow=True, arrowhead=0, arrowwidth=1, arrowcolor=color,
                           ax=ax, ay=ay, xanchor=anchor, font=dict(size=13, color=color),
                           bgcolor=THEME["surface"], borderpad=3)
        fig.add_scatter(x=[36], y=[yv], mode="markers", showlegend=False, hoverinfo="skip",
                        marker=dict(size=9, color=color, line=dict(color=THEME["surface"], width=2)))
    for a in fig.layout.annotations:
        if a.text == "ⓘ":
            a.hovertext = (f"Solid: actual cumulative default. Dashed: the {worst} vintage re-weighted to the<br>"
                           f"{recent} vintage's {ddata.SEGMENT_LABELS[segment_type]} mix, keeping {worst}'s default rate<br>"
                           "within each band. The drop from solid to dashed is the part explained by<br>"
                           "who was lent to; what is left is when the loans were written.")
    fig.layout.title.text = f"{worst} vintage at the {recent} FICO mix" if segment_type == "credit_score" else f"{worst} vintage at the {recent} {ddata.SEGMENT_LABELS[segment_type]} mix"
    return _size(fig, height, width)


def explained_bars(height=360, width=SLIDE_W):
    """How much of the worst-vs-recent MOB 36 gap each re-weighting closes, one dimension at a time."""
    f = facts()
    worst, recent = f["worst"], f["recent"]
    labels = {**ddata.SEGMENT_LABELS, "score_x_ltv": "FICO × LTV", "loan_purpose": "Loan purpose"}
    order = sorted(f["adj"], key=lambda s: f["adj"][s])
    order = order[::-1]
    fig = go.Figure()
    fig.add_bar(y=[labels[s] for s in order], x=[f["adj"][s] for s in order], orientation="h",
                marker=dict(color=[THEME["accent"] if f["explained"][s] > 0.15 else THEME["accent_soft"] for s in order],
                            cornerradius=4, line=dict(color=THEME["surface"], width=2)),
                text=[f"{pct(f['adj'][s])}  ·  " + (f"closes {f['explained'][s]:.0%} of gap" if f["explained"][s] >= 0.005
                                                     else "gap wider") for s in order],
                textposition="outside", cliponaxis=False, textfont=dict(size=12.5, color=THEME["text_muted"]),
                hovertemplate=f"{worst} re-weighted to {recent} %{{y}} mix<br><b>%{{x:.1%}}</b> at MOB 36<extra></extra>")
    for yr in (worst, recent):
        v = f["mob36"][yr]
        fig.add_vline(x=v, line=dict(color=COLORS[yr], width=1.5, dash="dot"))
        fig.add_annotation(x=v, y=1.0, yref="paper", yanchor="bottom", text=f"{yr} actual {pct(v)}", showarrow=False,
                           font=dict(size=11.5, color=COLORS[yr]), xanchor="center")
    fig.update_xaxes(tickformat=".0%", range=[0, f["mob36"][worst] * 1.32], title=None)
    fig.update_yaxes(showgrid=False)
    fig.update_layout(bargap=0.35, margin=dict(l=185, r=30, t=70, b=30), showlegend=False)
    charts.header(fig, f"{worst} cumulative default at MOB 36, re-weighted one mix at a time",
                  f"Each bar re-weights the {worst} vintage to the {recent} vintage's mix on one<br>"
                  f"dimension. 'Gap' = the {pct(f['mob36'][worst])} to {pct(f['mob36'][recent])} difference "
                  f"between the two vintages at MOB 36.<br>Bars are not additive: the dimensions overlap.")
    fig.layout.title.pad.b = 30
    fig.layout.annotations[-1].yshift = 30
    return _size(fig, height, width)


def fico_bars(mob=36, height=430, width=SLIDE_W):
    seg = "credit_score"
    fig = charts.bars_figure(D.segment_fixed, seg, YEARS, COLORS, mob, ddata.BAND_ORDER[seg],
                             lambda v: ddata.value_label(v, seg), ddata.SEGMENT_LABELS[seg])
    # the Unknown band (a handful of loans) adds noise without a story on a slide
    keep = [ddata.value_label(b, seg) for b in config.SCORE_BANDS[1]]
    for tr in fig.data:
        idx = [i for i, x in enumerate(tr.x) if x in keep]
        tr.x = [tr.x[i] for i in idx]
        tr.y = [tr.y[i] for i in idx]
        tr.text = [tr.text[i] for i in idx]
        tr.customdata = [tr.customdata[i] for i in idx]
        tr.marker.opacity = [tr.marker.opacity[i] for i in idx]
    return _size(fig, height, width)


def fico_mix(height=430, width=540):
    seg = "credit_score"
    order = [*config.SCORE_BANDS[1]]
    fig = charts.mix_bars(D.segment_fixed, seg, YEARS, COLORS, order, lambda v: ddata.value_label(v, seg))
    fig.layout.title.text = "FICO mix · share of each vintage"
    _info(fig, "How each vintage's loans split across FICO bands at origination.<br>"
               "Post-crisis vintages were written to far stronger credit scores.")
    return _size(fig, height, width)


def risk_grid(year, mob=36, height=430, width=590):
    fig = charts.score_ltv_heatmap(D.segment_fixed, year, mob, ddata.value_label)
    fig.layout.title.text = f"FICO × LTV · {year} vintage · MOB {mob}"
    return _size(fig, height, width)


def quarter_grid(height=470, width=560):
    fig = charts.quarter_heatmap(D.vintage_fixed, "cum_default_rate")
    fig.layout.title.text = "Cumulative default by quarterly vintage"
    _info(fig, "Each row is the loans originated in one quarter; each column a month on book.<br>"
               "Darker = higher cumulative default rate.")
    return _size(fig, height, width)


def raw(html):
    """Print HTML as a raw block so pandoc passes it through untouched (use in ``output: asis`` cells)."""
    print(f"\n```{{=html}}\n{html}\n```\n")


def show(fig):
    """Print a figure as HTML (use in an ``output: asis`` cell). plotly.js itself is loaded once in the
    page header from plotly.min.js (written by make_theme.py from the installed plotly package), and
    embed-resources inlines it, so the deck is one self-contained file that needs no CDN."""
    raw(fig.to_html(full_html=False, include_plotlyjs=False, config=PLOTLY_CONFIG))


def legend_html(years=None):
    """Vintage colour chips, styled like the dashboard's pills."""
    years = years or YEARS
    chips = "".join(f'<span class="chip"><i style="background:{COLORS[y]}"></i>{y}</span>' for y in years)
    return f'<div class="chips">{chips}</div>'


def cover_sparkline_svg():
    """Faint cumulative default curves for the cover, from the real data (decoration only)."""
    w, h = 520, 300
    top = max(D.year_curves["cum_default_rate"].max(), 1e-6)
    mx = D.year_curves["mob"].max()
    paths = []
    for y in YEARS:
        g = D.year_curves[D.year_curves["year"] == y].sort_values("mob")
        pts = " ".join(f"{m / mx * w:.1f},{h - v / top * h:.1f}" for m, v in zip(g["mob"], g["cum_default_rate"]))
        paths.append(f'<polyline points="{pts}" fill="none" stroke="{COLORS[y]}" stroke-width="3" '
                     f'stroke-linecap="round" opacity="0.55"/>')
    return f'<svg class="cover-art" viewBox="0 0 {w} {h}" preserveAspectRatio="none">{"".join(paths)}</svg>'
