"""Plotly figures for the dashboard. Every colour comes from theme.THEME."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from theme import THEME

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def calendar_label(year, mob):
    """Approximate calendar month a vintage reaches ``mob`` (mid-year origination, ~July)."""
    m = 6 + int(mob)
    return f"~{MONTHS[m % 12]} {year + m // 12}"


MEASURES = {
    "cum_default_rate": ("cumulative default", "Cumulative default rate"),
    "cum_prepay_rate": ("cumulative prepayment", "Cumulative prepayment rate"),
    "default_hazard_rate": ("monthly default hazard", "Monthly default hazard (6-month avg)"),
}

# Calendar-time shading: GFC = NBER recession Dec 2007 - Jun 2009; COVID forbearance window from config.
EVENTS = [("2007-12-01", "2009-06-30", "GFC recession"), ("2020-03-01", "2021-12-31", "COVID forbearance")]


def header(fig, title, info):
    """Consistent chart header: short title on the left, an (i) icon on the right whose tooltip
    carries any explanation, so the chart itself stays free of text."""
    fig.update_layout(title=dict(text=title, x=0, xref="container", xanchor="left", y=1, yref="paper",
                                 yanchor="bottom", pad=dict(b=14, l=24), font=dict(size=15)))
    fig.add_annotation(x=1, y=1, xref="paper", yref="paper", xanchor="right", yanchor="bottom", yshift=12,
                       text="ⓘ", showarrow=False, font=dict(size=17, color=THEME["text_muted"]),
                       hovertext=info, hoverlabel=dict(bgcolor=THEME["surface"], bordercolor=THEME["border_strong"],
                                                       font=dict(size=12, color=THEME["text"])))
    m = fig.layout.margin
    fig.update_layout(margin=dict(t=max(m.t or 0, 52)))
    return fig


SMALL_NOTE = "* Faded with an asterisk: fewer than 300 loans, so treat the rate with caution."


def _rgba(hex_color, alpha):
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def event_mob_window(year, start, end):
    """MOBs during which any loan of a vintage originated in ``year`` was inside a calendar event,
    assuming first payments spread over Feb..Jan of the following year (same basis as the date axis)."""
    s, e = pd.Period(start[:7], "M"), pd.Period(end[:7], "M")
    first_earliest, first_latest = pd.Period(f"{year}-02", "M"), pd.Period(f"{year + 1}-01", "M")
    return (s - first_latest).n + 1, (e - first_earliest).n + 1


def pct_axis(vmax, pad=1.1, target=5, hide_zero=False):
    """Range and ticks for a 0-based percentage axis: every tick a distinct round value
    ("0.5%, 1%, 1.5%", never "1%, 1%, 2%"). The step is 1, 2 or 5 x 10^k, whichever gives the
    count closest to ``target``. ``hide_zero`` blanks the 0 label (where two axes meet at 0)."""
    import math
    top = max(float(vmax) if vmax == vmax else 0.0, 1e-4) * pad
    mag = 10 ** math.floor(math.log10(top / target))
    step = min((m * mag for m in (1, 2, 5, 10)), key=lambda st: abs(top / st - target))
    vals = [i * step for i in range(int(top / step + 1e-9) + 1)]
    text = [f"{v * 100:.4f}".rstrip("0").rstrip(".") + "%" for v in vals]
    if hide_zero:
        text[0] = ""
    return dict(range=[0, top], tickmode="array", tickvals=vals, ticktext=text)


def loan_age(mob):
    """Short months-on-book label for controls and titles."""
    return f"MOB {int(mob)}"


def _to_date(year, mobs):
    """Approximate calendar month a vintage reaches each MOB (mid-year origination)."""
    start = pd.Timestamp(f"{year}-07-01")
    return [(start + pd.DateOffset(months=int(m))).strftime("%Y-%m-%d") for m in mobs]


def curves_figure(d, years, colors, metric="cum_default_rate", x_mode="mob", mix=None, shade_years=None):
    """One line per vintage plus one mix-adjusted (dashed) line per vintage, all full length.

    The smooth component decides which are visible. ``mix`` = (segment_type, mix_year) re-weights
    each vintage to mix_year's borrower mix (cumulative default only); otherwise the dashed traces
    just repeat the actual curve and stay hidden.
    """
    import data as ddata

    verb, axis_title = MEASURES[metric]
    curves = d.year_curves
    fmt = ".2%" if metric == "default_hazard_rate" else ".1%"
    fig, ymax = go.Figure(), 0.0

    def series(y):
        g = curves[curves["year"] == y].sort_values("mob")
        vals = g[metric]
        if metric == "default_hazard_rate":
            vals = vals.rolling(6, center=True, min_periods=1).mean()
        return g["mob"].to_numpy(), vals.to_numpy()

    def xs(y, mobs):
        return _to_date(y, mobs) if x_mode == "date" else mobs

    for y in years:
        mobs, vals = series(y)
        ymax = max(ymax, float(np.nanmax(vals)))
        fig.add_scatter(
            x=xs(y, mobs), y=vals, mode="lines", name=str(y), showlegend=False,
            line=dict(color=colors[y], width=2.2),
            customdata=[calendar_label(y, m) if x_mode == "mob" else f"MOB {m}" for m in mobs],
            hovertemplate=f"<b>{y}</b>  %{{y:{fmt}}} {verb}  <span style='color:{THEME['text_muted']}'>%{{customdata}}</span><extra></extra>",
        )
    for y in years:
        if mix and metric == "cum_default_rate":
            adj = ddata.mix_adjusted_curve(d, mix[0], y, mix[1])
            mobs, vals = adj["mob"].to_numpy(), adj["cum_default_rate"].to_numpy()
            name = f"{y} at {mix[1]} mix"
        else:
            mobs, vals = series(y)
            name = f"{y} (mix-adjusted)"
        ymax = max(ymax, float(np.nanmax(vals)))
        fig.add_scatter(
            x=xs(y, mobs), y=vals, mode="lines", name=name, showlegend=False,
            line=dict(color=colors[y], width=2.2, dash="dash"),
            customdata=[calendar_label(y, m) if x_mode == "mob" else f"MOB {m}" for m in mobs],
            hovertemplate=f"<b>{name}</b>  %{{y:{fmt}}}  <span style='color:{THEME['text_muted']}'>%{{customdata}}</span><extra></extra>",
        )

    shapes, notes = [], []
    if x_mode == "date":
        for x0, x1, text in EVENTS:
            shapes.append(dict(type="rect", xref="x", yref="paper", x0=x0, x1=x1, y0=0, y1=1,
                               fillcolor=THEME["covid"], line=dict(width=0), layer="below"))
            # labels sit just above the plot, in their own row, so no curve can cover them
            notes.append(dict(x=x0, y=1.0, xref="x", yref="paper", showarrow=False, xanchor="left",
                              yanchor="bottom", yshift=1, text=f" {text}", font=dict(size=10, color=THEME["text_muted"])))
    else:
        # MOB view: each event lands at a different loan age per vintage, so each selected vintage
        # gets its own band, tinted in its colour; one label per event at its earliest band
        for x0, x1, text in EVENTS:
            first = None
            for y in (years if shade_years is None else shade_years):
                lo, hi = event_mob_window(y, x0, x1)
                top = int(curves.loc[curves["year"] == y, "mob"].max())
                lo, hi = max(lo, 0), min(hi, top)
                if lo > hi:
                    continue
                shapes.append(dict(type="rect", xref="x", yref="paper", x0=lo, x1=hi, y0=0, y1=1,
                                   fillcolor=_rgba(colors[y], 0.08), line=dict(width=0), layer="below"))
                first = lo if first is None else min(first, lo)
            if first is not None:
                notes.append(dict(x=first, y=1.0, xref="x", yref="paper", showarrow=False, xanchor="left",
                                  yanchor="bottom", yshift=1, text=f" {text}",
                                  font=dict(size=10, color=THEME["text_muted"])))
    fig.update_layout(height=460, shapes=shapes, annotations=notes, hovermode="x unified",
                      margin=dict(l=60, r=56, t=20, b=50))   # right: room for the year at each line's tip
    if x_mode == "date":
        first = _to_date(min(years), [0])[0]
        last = max(_to_date(y, [int(curves.loc[curves["year"] == y, "mob"].max())])[0] for y in years)
        fig.update_xaxes(title=dict(text="Calendar date (approx.)", font=dict(size=12)), range=[first, last],
                         showspikes=True, spikecolor=THEME["border_strong"], spikethickness=1, spikedash="dot")
    else:
        fig.update_xaxes(title=dict(text="Months on book (MOB)", font=dict(size=12)),
                         range=[0, int(curves["mob"].max()) * 1.02], dtick=12, showspikes=True,
                         spikecolor=THEME["border_strong"], spikethickness=1, spikedash="dot")
    fig.update_yaxes(title=dict(text=axis_title, font=dict(size=12)), **pct_axis(ymax))
    info = {
        "cum_default_rate": "Share of each vintage's loans that reached default (90+ days past due<br>"
                            "or a loss event) by each month on book.",
        "cum_prepay_rate": "Share of each vintage's loans paid off in full early<br>(sale or refinance) by each month on book.",
        "default_hazard_rate": "Defaults in the month divided by loans still active at the start of it,<br>"
                               "smoothed over 6 months. Shows when risk peaks, not how much built up.",
    }[metric]
    if mix:
        info += f"<br><br>Dashed: each vintage re-weighted to the {mix[1]} vintage's<br>{ddata.SEGMENT_LABELS.get(mix[0], mix[0])} mix. The gap to the solid line is the part<br>explained by who was lent to rather than when."
        parts = [f"{lab} {sh:.0%}" for lab, sh in ddata.mix_shares(d, *mix)]
        info += f"<br><br>{mix[1]} mix: " + "<br>".join(", ".join(parts[i:i + 4]) for i in range(0, len(parts), 4))
    if x_mode == "date":
        info += "<br><br>Shaded: GFC recession and COVID forbearance periods."
    else:
        info += "<br><br>Highlight a vintage to shade, in its colour, the loan ages it spent<br>in the GFC recession and in COVID forbearance (when 90+ DPD partly reflects payment holidays)."
    header(fig, f"{axis_title} by vintage", info)
    # extra headroom: event labels get their own row between the title and the plot
    fig.update_layout(margin=dict(t=74))
    fig.layout.title.pad.b = 26
    fig.layout.annotations[-1].yshift = 26
    return fig


def bars_figure(seg, segment_type, years, colors, mob, order, value_labels, segment_label=""):
    """Share defaulted by borrower group, one bar per vintage (all vintages; visibility is
    handled by the smooth component)."""
    all_mobs = seg[seg["segment_type"] == segment_type]
    d = all_mobs[all_mobs["mob"] == mob]
    # categories come from every MOB, so a band missing at this loan age stays put (as 0) and the bars morph
    present = set(all_mobs["segment_value"])
    bands = [b for b in (order or sorted(present)) if b in present]
    labels = [value_labels(b) for b in bands]
    max_rate = float(d["cum_default_rate"].max()) if d["cum_default_rate"].notna().any() else 0.01
    fig = go.Figure()
    for y in years:
        g = d[d["year"] == y].set_index("segment_value").reindex(bands)
        small = g["small_cohort"].fillna(False).astype(bool)
        fig.add_bar(
            x=labels, y=g["cum_default_rate"].fillna(0), name=str(y), showlegend=False,
            text=np.where(small, "*", ""), textposition="outside", cliponaxis=False,
            textfont=dict(size=13, color=THEME["text_muted"]),
            # small groups (<300 loans) are drawn faded: treat their rates with caution
            marker=dict(color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4,
                        opacity=[0.4 if v else 1.0 for v in small]),
            customdata=np.stack([g["n_loans"].fillna(0), g["share_of_year"].fillna(0),
                                 np.where(small, "<br><i>Small cohort (<300 loans): low confidence</i>", "")], axis=-1),
            hovertemplate=(f"<b>{y} vintage</b> · %{{x}}<br><b>%{{y:.1%}}</b> cumulative default at {loan_age(mob)}"
                           "<br>%{customdata[0]:,.0f} loans (%{customdata[1]:.0%} of vintage)%{customdata[2]}<extra></extra>"),
        )
    fig.update_layout(barmode="group", bargap=0.22, bargroupgap=0.06, height=410,
                      margin=dict(l=60, r=20, t=52, b=45))
    fig.update_yaxes(title=dict(text="Cumulative default rate", font=dict(size=12)), **pct_axis(max_rate, 1.12))
    fig.update_xaxes(showgrid=False)
    name = segment_label or "segment"
    name = name if name[:2].isupper() else name[0].lower() + name[1:]   # "credit score (FICO)", "LTV"
    header(fig, f"Cumulative default rate by {name} · {loan_age(mob)}",
           "Share of each band's loans that had defaulted by this month on book,<br>one bar per vintage.<br><br>" + SMALL_NOTE)
    return fig


def score_ltv_heatmap(seg, year, mob, value_labels):
    """Share defaulted for each credit score x loan-to-value pair: shows risks stacking up."""
    sx = seg[seg["segment_type"] == "score_x_ltv"]
    parts = sx["segment_value"].str.split(" | ", regex=False, expand=True)
    # fixed rows/columns for every vintage and MOB, so the grid only recolours, never rebuilds
    scores = [s for s in ["740+", "680-739", "620-679", "<620"] if s in set(parts[0])]
    ltvs = [v for v in ["<=60", "60-80", "80-90", ">90"] if v in set(parts[1])]
    d = sx[(sx["year"] == year) & (sx["mob"] == mob)].copy()
    d["score"], d["ltv"] = parts.loc[d.index, 0], parts.loc[d.index, 1]
    z = d.pivot_table(index="score", columns="ltv", values="cum_default_rate").reindex(index=scores, columns=ltvs)
    n = d.pivot_table(index="score", columns="ltv", values="n_loans").reindex(index=scores, columns=ltvs)
    text = [[("" if pd.isna(v) else f"{v:.1%}") + ("" if pd.isna(c) or c >= 300 else "*") for v, c in zip(zr, nr)]
            for zr, nr in zip(z.to_numpy(), n.to_numpy())]
    scale = THEME["sequential"]
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=[value_labels(v, "ltv") for v in ltvs], y=[value_labels(v, "credit_score") for v in scores],
        text=text, texttemplate="%{text}",
        meta={"text": {"dp": 1, "suffix": [["" if pd.isna(c) or c >= 300 else "*" for c in nr] for nr in n.to_numpy()]}},
        # one colour scale for every vintage and MOB, so tiles recolour meaningfully as filters change
        zmin=0, zmax=float(seg.loc[seg["segment_type"] == "score_x_ltv", "cum_default_rate"].max()),
        textfont=dict(size=14, family=THEME["font_display"]),
        customdata=np.stack([n.to_numpy(), np.where(n.to_numpy() < 300, "<br><i>* Small cohort (<300 loans): low confidence</i>", "")], axis=-1),
        xgap=3, ygap=3, showscale=False,
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        hovertemplate=("FICO %{y} · LTV %{x}<br><b>%{z:.1%}</b> cumulative default at "
                       f"{loan_age(mob)}<br>%{{customdata[0]:,.0f}} loans%{{customdata[1]}}<extra></extra>"),
    ))
    fig.update_layout(height=360, margin=dict(l=95, r=10, t=52, b=40))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    header(fig, f"Risk layering: FICO × LTV · {year} vintage · {loan_age(mob)}",
           "Cumulative default rate for loans in each credit score and LTV band.<br>"
           "Low scores and high LTV together compound risk (top right).<br><br>"
           "* Fewer than 300 loans in the cell: treat with caution.")
    return fig


def mix_bars(seg, segment_type, years, colors, order, value_labels):
    """Who was lent to: share of each vintage's loans in each group."""
    d = seg[(seg["segment_type"] == segment_type) & (seg["mob"] == seg["mob"].min())]
    bands = [b for b in (order or sorted(d["segment_value"].unique())) if b in set(d["segment_value"])]
    labels = [value_labels(b) for b in bands]
    fig = go.Figure()
    for y in years:
        g = d[d["year"] == y].set_index("segment_value").reindex(bands)
        fig.add_bar(y=labels, x=g["share_of_year"], name=str(y), orientation="h",
                    marker=dict(color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4),
                    customdata=g["n_loans"],
                    hovertemplate=f"<b>{y} vintage</b> · %{{y}}<br>%{{x:.0%}} of originations (%{{customdata:,.0f}} loans)<extra></extra>")
    fig.update_layout(barmode="group", height=360, showlegend=False, margin=dict(l=110, r=10, t=52, b=40))
    fig.update_xaxes(title=None, **pct_axis(d["share_of_year"].max(), 1.05))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    header(fig, "Origination mix · share of each vintage",
           "How each vintage's loans split across the bands at origination.<br>"
           "A shift in mix explains part of the gap in default rates;<br>see mix-adjusted curves on the first tab.")
    return fig


def quarter_heatmap(vfix, metric="cum_default_rate"):
    """Share defaulted (or paid off early) for each quarter's loans, at 1, 2, 3 and 5 years."""
    verb = MEASURES[metric][0]
    z = vfix.pivot_table(index="vintage", columns="mob", values=metric).sort_index(ascending=False)
    rows = [f"{v[:4]} {v[4:]}" for v in z.index]
    scale = THEME["sequential"]
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=[loan_age(m) for m in z.columns], y=rows, xgap=3, ygap=3, showscale=False,
        text=[[("" if pd.isna(v) else f"{v:.1%}") for v in row] for row in z.to_numpy()], texttemplate="%{text}",
        meta={"text": {"dp": 1}}, textfont=dict(size=12), zmin=0, zmax=float(vfix[metric].max()),
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        hovertemplate=f"<b>%{{y}} vintage</b><br>%{{z:.1%}} {verb} at %{{x}}<extra></extra>",
    ))
    fig.update_layout(height=max(380, 26 * len(z) + 100), margin=dict(l=75, r=10, t=80, b=20))
    fig.update_xaxes(showgrid=False, side="top")
    fig.update_yaxes(showgrid=False)
    header(fig, f"{MEASURES[metric][1]} by quarterly vintage",
           f"Each row is the loans originated in one quarter; each column a month on book.<br>"
           f"Darker = higher {verb} rate. Read across a row to see a vintage season,<br>"
           "down a column to compare vintages at the same age.")
    fig.layout.title.pad.b = 34   # clear the column labels that sit on top
    fig.layout.annotations[-1].yshift = 32
    return fig


def default_vs_prepay(vfix, colors, mob):
    """Each quarter's loans as a dot: how many defaulted vs how many paid off early by ``mob``."""
    # every quarter of every vintage at every MOB (unobserved = blank), so dots glide instead of redrawing
    quarters = vfix[["year", "vintage"]].drop_duplicates().sort_values("vintage")
    d = quarters.merge(vfix[vfix["mob"] == mob], on=["year", "vintage"], how="left")
    fig = go.Figure()
    for y, g in d.groupby("year"):
        fig.add_scatter(x=g["cum_prepay_rate"], y=g["cum_default_rate"], mode="markers+text", name=str(y),
                        text=g["vintage"].str[4:], textposition="top center",
                        textfont=dict(color=THEME["text_muted"], size=11),
                        marker=dict(size=15, color=colors[y], line=dict(color=THEME["surface"], width=2)),
                        customdata=[f"{v[:4]} {v[4:]}" for v in g["vintage"]],
                        hovertemplate=(f"<b>%{{customdata}} vintage</b> at {loan_age(mob)}"
                                       "<br>Cumulative default %{y:.1%}<br>Cumulative prepayment %{x:.0%}<extra></extra>"))
    fig.update_layout(height=max(380, 26 * len(vfix["vintage"].unique()) + 100), showlegend=False,
                      margin=dict(l=65, r=15, t=52, b=60))
    header(fig, f"Default vs prepayment by quarterly vintage · {loan_age(mob)}",
           "Each dot is one quarter's loans (label = quarter), coloured by vintage.<br>"
           "Up = more defaults, right = more early payoffs. Change the month on book<br>"
           "and each dot moves to where that vintage stood at that age.")
    # explicit ranges per MOB: the smooth component eases the axes along with the dots
    fig.update_xaxes(title=dict(text="Cumulative prepayment rate", font=dict(size=12)),
                     **pct_axis(np.nanmax([d["cum_prepay_rate"].max(), 0.01]), hide_zero=True))
    fig.update_yaxes(title=dict(text="Cumulative default rate", font=dict(size=12)),
                     **pct_axis(np.nanmax([d["cum_default_rate"].max(), 0.001]), 1.15))
    return fig
