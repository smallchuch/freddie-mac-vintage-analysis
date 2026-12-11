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


def _pct_axis(fig, max_rate, title):
    fig.update_yaxes(title=title, tickformat=".0%", range=[0, max_rate * 1.12], rangemode="tozero")


def animated_vintage_curves(curves, years, colors, metric="cum_default_rate", mode="sequential",
                            focus=None, frames_per_vintage=36, duration_ms=45):
    """The hero chart: cumulative curves drawing themselves month by month on book.

    mode="sequential": vintages draw one after another; the big label shows the vintage year.
    mode="race": all vintages grow together; the big label shows MOB and each line's head marks
    its calendar date in the tooltip.
    """
    label = "Cumulative default rate" if metric == "cum_default_rate" else "Cumulative prepayment rate"
    max_mob = int(curves["mob"].max())
    max_rate = float(curves[metric].max())
    by_year = {y: curves[curves["year"] == y].sort_values("mob") for y in years}

    def line_trace(y, upto):
        d = by_year[y][by_year[y]["mob"] <= upto]
        dim = focus is not None and y != focus
        return go.Scatter(
            x=d["mob"], y=d[metric], mode="lines", name=f"{y} vintage",
            line=dict(color=colors[y], width=3.2 if y == focus else 2.4, shape="spline", smoothing=0.6),
            opacity=0.28 if dim else 1.0,
            customdata=np.stack([d["n_loans"], [calendar_label(y, m) for m in d["mob"]]], axis=-1) if len(d) else None,
            hovertemplate=(f"<b>{y} vintage</b> · MOB %{{x}} (%{{customdata[1]}})<br>"
                           f"{label}: <b>%{{y:.2%}}</b><br>Loans in cohort: %{{customdata[0]:,}}<extra></extra>"),
        )

    def head_trace(y, upto):
        d = by_year[y][by_year[y]["mob"] <= upto].tail(1)
        return go.Scatter(
            x=d["mob"], y=d[metric], mode="markers+text", showlegend=False, hoverinfo="skip",
            marker=dict(size=11, color=colors[y], line=dict(width=2, color=THEME["surface"])),
            text=[f" {y}  {v:.1%}" for v in d[metric]], textposition="middle right",
            textfont=dict(color=THEME["text"], size=12, family=THEME["font"]),
        )

    def state(progress):
        """progress: dict year -> MOB drawn up to (0 = hidden)."""
        lines = [line_trace(y, progress[y]) for y in years]
        heads = [head_trace(y, progress[y]) for y in years]
        return lines + heads

    def big_label(text, sub):
        return [
            dict(x=0.02, y=0.97, xref="paper", yref="paper", xanchor="left", yanchor="top", showarrow=False,
                 text=text, font=dict(family=THEME["font_display"], size=64, color=THEME["text"])),
            dict(x=0.02, y=0.76, xref="paper", yref="paper", xanchor="left", yanchor="top", showarrow=False,
                 text=sub, font=dict(size=14, color=THEME["text_muted"])),
        ]

    covid_shapes = []
    for y in years:
        d = by_year[y]
        cov = d[d["covid_period"]]["mob"]
        if len(cov):
            covid_shapes.append(dict(type="rect", xref="x", yref="paper", x0=cov.min(), x1=cov.max(), y0=0, y1=1,
                                     fillcolor=THEME["covid"], line=dict(width=0), layer="below"))
            covid_shapes.append(dict(type="line", xref="x", yref="paper", x0=cov.min(), x1=cov.min(), y0=0, y1=1,
                                     line=dict(color=colors[y], width=1, dash="dot")))

    covid_note = [
        dict(x=s["x0"], y=1.0, xref="x", yref="paper", text="COVID forbearance", showarrow=False,
             xanchor="left", yanchor="bottom", font=dict(size=11, color=THEME["text_muted"]))
        for s in covid_shapes if s["type"] == "rect"
    ]

    frames, slider_steps = [], []
    step = max(1, round(max_mob / frames_per_vintage))
    full = {y: int(by_year[y]["mob"].max()) for y in years}
    if mode == "sequential":
        progress = {y: 0 for y in years}
        for i, y in enumerate(years):
            for m in list(range(step, full[y], step)) + [full[y]]:
                progress[y] = m
                name = f"{y}-{m}"
                frames.append(go.Frame(name=name, data=state(progress),
                                       layout=dict(annotations=big_label(str(y), f"vintage · month {m} on book · {calendar_label(y, m)}") + covid_note)))
            slider_steps.append(dict(method="animate", label=str(y),
                                     args=[[name], dict(mode="immediate", frame=dict(duration=0, redraw=True), transition=dict(duration=0))]))
        final_label = big_label(f"{years[0]}–{str(years[-1])[2:]}", "all vintages drawn · press ▶ Play · hover any line for detail")
    else:
        for m in list(range(step, max_mob, step)) + [max_mob]:
            progress = {y: min(m, full[y]) for y in years}
            name = f"mob-{m}"
            frames.append(go.Frame(name=name, data=state(progress),
                                   layout=dict(annotations=big_label(f"MOB {m}", f"{m / 12:.1f} years on book · every vintage at the same age") + covid_note)))
            if m % 12 == 0 or m == max_mob:
                slider_steps.append(dict(method="animate", label=str(m),
                                         args=[[name], dict(mode="immediate", frame=dict(duration=0, redraw=True), transition=dict(duration=0))]))
        final_label = big_label(f"MOB {max_mob}", "every vintage at the same age")

    fig = go.Figure(data=state(full), frames=frames)
    fig.update_layout(
        height=560,
        shapes=covid_shapes,
        annotations=final_label + covid_note,
        hovermode="x unified" if mode == "race" else "closest",
        legend=dict(orientation="h", y=-0.2, x=0),
        margin=dict(l=70, r=140, t=40, b=110),
        updatemenus=[dict(
            type="buttons", showactive=False, direction="left", x=0.0, y=-0.32, xanchor="left", yanchor="top",
            bgcolor=THEME["accent"], bordercolor=THEME["accent"], font=dict(color="#ffffff", family=THEME["font"]),
            buttons=[
                dict(label="▶ Play", method="animate",
                     args=[None, dict(frame=dict(duration=duration_ms, redraw=True), transition=dict(duration=0),
                                      fromcurrent=False, mode="immediate")]),
                dict(label="❚❚ Pause", method="animate",
                     args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate", transition=dict(duration=0))]),
            ],
        )],
        sliders=[dict(
            active=len(slider_steps) - 1, steps=slider_steps, x=0.22, len=0.78, y=-0.26, yanchor="top",
            currentvalue=dict(prefix="Vintage " if mode == "sequential" else "MOB ", font=dict(color=THEME["text_muted"])),
            bgcolor=THEME["accent_soft"], bordercolor=THEME["accent_soft"], activebgcolor=THEME["accent"],
            tickcolor=THEME["border"], font=dict(color=THEME["text_muted"]),
        )],
    )
    fig.update_xaxes(title="Months on book (MOB)", range=[0, max_mob * 1.13], dtick=12)
    _pct_axis(fig, max_rate, label)
    return fig


def segment_bars(seg, segment_type, years, colors, order=None):
    """Cumulative default by band, one bar per vintage, animated across MOB 12 -> 60."""
    d = seg[seg["segment_type"] == segment_type].copy()
    bands = order or sorted(d["segment_value"].unique())
    bands = [b for b in bands if b in set(d["segment_value"])]
    mobs = sorted(d["mob"].unique())
    max_rate = float(d["cum_default_rate"].max())

    def traces(mob):
        out = []
        for y in years:
            g = d[(d["year"] == y) & (d["mob"] == mob)].set_index("segment_value").reindex(bands)
            small = g["small_cohort"].fillna(False).astype(bool)
            out.append(go.Bar(
                x=bands, y=g["cum_default_rate"], name=f"{y}", marker=dict(
                    color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4,
                    pattern=dict(shape=["/" if s else "" for s in small], fgcolor=THEME["surface"], solidity=0.35, fillmode="overlay")),
                opacity=1.0,
                customdata=np.stack([g["n_loans"].fillna(0), g["share_of_year"].fillna(0),
                                     np.where(small, "⚠ small cohort (<300 loans)", "")], axis=-1),
                hovertemplate=(f"<b>{y} vintage</b> · %{{x}}<br>Cumulative default at MOB {mob}: <b>%{{y:.2%}}</b>"
                               "<br>Loans: %{customdata[0]:,.0f} (%{customdata[1]:.1%} of the year)<br>%{customdata[2]}<extra></extra>"),
            ))
        return out

    frames = [go.Frame(name=str(m), data=traces(m), layout=dict(title_text=f"Cumulative default at MOB {m}")) for m in mobs]
    start = 36 if 36 in mobs else mobs[-1]
    fig = go.Figure(data=traces(start), frames=frames)
    fig.update_layout(
        barmode="group", bargap=0.25, bargroupgap=0.08, height=470, title=f"Cumulative default at MOB {start}",
        legend=dict(orientation="h", y=1.08, x=1, xanchor="right", title_text="Vintage "),
        margin=dict(l=70, r=30, t=70, b=110),
        updatemenus=[dict(type="buttons", showactive=False, direction="left", x=0, y=-0.2, xanchor="left", yanchor="top",
                          bgcolor=THEME["accent"], bordercolor=THEME["accent"], font=dict(color="#ffffff", family=THEME["font"]),
                          buttons=[dict(label="▶ Age the book", method="animate",
                                        args=[None, dict(frame=dict(duration=900, redraw=True), transition=dict(duration=600, easing="cubic-in-out"), fromcurrent=False)])])],
        sliders=[dict(active=mobs.index(start), x=0.25, len=0.75, y=-0.14, yanchor="top",
                      currentvalue=dict(prefix="MOB ", font=dict(color=THEME["text_muted"])),
                      bgcolor=THEME["accent_soft"], activebgcolor=THEME["accent"], bordercolor=THEME["accent_soft"],
                      font=dict(color=THEME["text_muted"]),
                      steps=[dict(method="animate", label=str(m),
                                  args=[[str(m)], dict(mode="immediate", frame=dict(duration=500, redraw=True), transition=dict(duration=400))])
                             for m in mobs])],
    )
    _pct_axis(fig, max_rate, "Cumulative default rate")
    return fig


def score_ltv_heatmap(seg, year, mob):
    d = seg[(seg["segment_type"] == "score_x_ltv") & (seg["year"] == year) & (seg["mob"] == mob)].copy()
    d[["score", "ltv"]] = d["segment_value"].str.split(" | ", regex=False, expand=True)
    scores = [s for s in ["740+", "680-739", "620-679", "<620"] if s in set(d["score"])]
    ltvs = [v for v in ["<=60", "60-80", "80-90", ">90"] if v in set(d["ltv"])]
    z = d.pivot_table(index="score", columns="ltv", values="cum_default_rate").reindex(index=scores, columns=ltvs)
    n = d.pivot_table(index="score", columns="ltv", values="n_loans").reindex(index=scores, columns=ltvs)
    text = [[("" if pd.isna(v) else f"{v:.1%}") + ("" if pd.isna(c) or c >= 300 else "*") for v, c in zip(zr, nr)]
            for zr, nr in zip(z.to_numpy(), n.to_numpy())]
    scale = THEME["sequential"]
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=ltvs, y=scores, text=text, texttemplate="%{text}",
        textfont=dict(size=15, family=THEME["font_display"]),
        customdata=n.to_numpy(), xgap=3, ygap=3,
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        colorbar=dict(tickformat=".0%", outlinewidth=0, tickfont=dict(color=THEME["text_muted"])),
        hovertemplate="Score %{y} · LTV %{x}<br>Cumulative default: <b>%{z:.2%}</b><br>Loans: %{customdata:,.0f}<extra></extra>",
    ))
    fig.update_layout(height=420, title=f"Risk layering · {year} vintage · MOB {mob}",
                      xaxis_title="Original LTV", yaxis_title="Credit score", margin=dict(l=80, r=20, t=60, b=60))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig


def mix_bars(seg, segment_type, years, colors, order):
    """Who was lent to: share of each vintage's loans in each band (the 'mix' half of mix vs performance)."""
    d = seg[(seg["segment_type"] == segment_type) & (seg["mob"] == seg["mob"].min())]
    bands = [b for b in (order or sorted(d["segment_value"].unique())) if b in set(d["segment_value"])]
    fig = go.Figure()
    for y in years:
        g = d[d["year"] == y].set_index("segment_value").reindex(bands)
        fig.add_bar(y=bands, x=g["share_of_year"], name=str(y), orientation="h",
                    marker=dict(color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4),
                    customdata=g["n_loans"],
                    hovertemplate=f"<b>{y}</b> · %{{y}}<br>%{{x:.1%}} of the vintage<br>%{{customdata:,.0f}} loans<extra></extra>")
    fig.update_layout(barmode="group", height=420, title="Borrower mix · share of each vintage",
                      legend=dict(orientation="h", y=1.1, x=1, xanchor="right"), margin=dict(l=110, r=20, t=70, b=50))
    fig.update_xaxes(tickformat=".0%", title="Share of vintage's loans")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def quarter_heatmap(vfix, metric="cum_default_rate"):
    z = vfix.pivot_table(index="vintage", columns="mob", values=metric).sort_index(ascending=False)
    scale = THEME["sequential"]
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=[f"MOB {m}" for m in z.columns], y=z.index, xgap=3, ygap=3,
        text=[[("" if pd.isna(v) else f"{v:.1%}") for v in row] for row in z.to_numpy()], texttemplate="%{text}",
        textfont=dict(size=12),
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        colorbar=dict(tickformat=".0%", outlinewidth=0, tickfont=dict(color=THEME["text_muted"])),
        hovertemplate="<b>%{y}</b> · %{x}<br>%{z:.2%}<extra></extra>",
    ))
    title = "Cumulative default" if metric == "cum_default_rate" else "Cumulative prepayment"
    fig.update_layout(height=max(380, 28 * len(z) + 120), title=f"{title} by origination quarter",
                      margin=dict(l=80, r=20, t=60, b=40))
    fig.update_xaxes(showgrid=False, side="top")
    fig.update_yaxes(showgrid=False)
    return fig


def default_vs_prepay(vfix, colors, mob):
    """Each quarter vintage as a dot: how much defaulted vs how much paid off early by ``mob``."""
    d = vfix[vfix["mob"] == mob]
    fig = go.Figure()
    for y, g in d.groupby("year"):
        fig.add_scatter(x=g["cum_prepay_rate"], y=g["cum_default_rate"], mode="markers+text", name=str(y),
                        text=g["vintage"].str[4:], textposition="top center",
                        textfont=dict(color=THEME["text_muted"], size=11),
                        marker=dict(size=16, color=colors[y], line=dict(color=THEME["surface"], width=2)),
                        customdata=g["vintage"],
                        hovertemplate=f"<b>%{{customdata}}</b> at MOB {mob}<br>Default: %{{y:.2%}}<br>Prepaid: %{{x:.1%}}<extra></extra>")
    fig.update_layout(height=420, title=f"Default vs prepayment at MOB {mob}",
                      legend=dict(orientation="h", y=1.1, x=1, xanchor="right"), margin=dict(l=70, r=20, t=70, b=60))
    fig.update_xaxes(tickformat=".0%", title="Cumulative prepayment")
    fig.update_yaxes(tickformat=".0%", title="Cumulative default")
    return fig
