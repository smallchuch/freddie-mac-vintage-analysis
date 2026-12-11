"""Plotly figures for the dashboard. Every colour comes from theme.THEME."""
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from theme import THEME

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def calendar_label(year, mob):
    """Approximate calendar month a vintage reaches ``mob`` (mid-year origination, ~July)."""
    m = 6 + int(mob)
    return f"~{MONTHS[m % 12]} {year + m // 12}"


def animated_html(fig, height, frame_ms=30, transition_ms=0, redraw=False):
    """Render a figure with frames as self-contained HTML that plays once on load, no controls.

    Streamlit re-creates the component whenever the figure changes, so every filter change
    replays the animation from the first frame.
    """
    t = THEME
    opts = {"frame": {"duration": frame_ms, "redraw": redraw},
            "transition": {"duration": transition_ms, "easing": "cubic-in-out"}, "mode": "immediate"}
    html = fig.to_html(
        include_plotlyjs=True, full_html=True, auto_play=True, default_height=f"{height}px",
        config={"displayModeBar": False, "responsive": True}, animation_opts=opts,
    )
    head = (f'<link href="{t["font_url"]}" rel="stylesheet">'
            f'<style>html,body{{margin:0;background:{t["surface"]};overflow:hidden}}</style>')
    # A chart in a hidden tab is drawn at zero width: text and legend can't be measured and the
    # animation plays unseen. When the frame first gets a real size (tab opened, or web fonts
    # arrive), redraw the legend and replay the animation from the start.
    relayout = (
        "<script>(function(){var opts=" + json.dumps(opts) + ";var shown=window.innerWidth>0;"
        "function g(){return document.querySelector('.plotly-graph-div');}"
        "function redraw(replay){var d=g();if(!d)return;Plotly.Plots.resize(d);"
        "if(replay){Plotly.animate(d,null,opts);}}"
        "window.addEventListener('resize',function(){var now=window.innerWidth>0;redraw(now&&!shown);shown=now;});"
        "document.fonts.ready.then(function(){redraw(false);});})();</script>"
    )
    return html.replace("<head>", "<head>" + head, 1).replace("</body>", relayout + "</body>", 1)


def animated_vintage_curves(curves, years, colors, metric="cum_default_rate", focus=None, n_frames=60):
    """Hero chart: every selected vintage's cumulative curve grows together, month by month on book."""
    label = "Cumulative default" if metric == "cum_default_rate" else "Cumulative prepayment"
    curves = curves[curves["year"].isin(years)]
    max_mob = int(curves["mob"].max())
    max_rate = float(curves[metric].max())
    by_year = {y: curves[curves["year"] == y].sort_values("mob") for y in years}

    def traces(upto):
        lines, heads = [], []
        for y in years:
            d = by_year[y][by_year[y]["mob"] <= upto]
            dim = focus is not None and y != focus
            lines.append(go.Scatter(
                x=d["mob"], y=d[metric], mode="lines", name=str(y), showlegend=False,
                line=dict(color=colors[y], width=3.2 if y == focus else 2.2),
                opacity=0.25 if dim else 1.0,
                customdata=np.stack([d["n_loans"], [calendar_label(y, m) for m in d["mob"]]], axis=-1) if len(d) else None,
                hovertemplate=f"<b>{y}</b> %{{y:.2%}}  <span style='color:{THEME['text_muted']}'>%{{customdata[1]}}</span><extra></extra>",
            ))
            h = d.tail(1)
            heads.append(go.Scatter(
                x=h["mob"], y=h[metric], mode="markers+text", showlegend=False, hoverinfo="skip",
                opacity=0.25 if dim else 1.0,
                marker=dict(size=9, color=colors[y], line=dict(width=2, color=THEME["surface"])),
                text=[f"  <b>{y}</b> {v:.1%}" for v in h[metric]], textposition="middle right",
                textfont=dict(color=THEME["text"], size=12, family=THEME["font"]), cliponaxis=False,
            ))
        label_trace = go.Scatter(
            x=[max_mob * 0.01], y=[max_rate * 1.05], mode="text", showlegend=False, hoverinfo="skip",
            text=[f"<b>Year {max(1, -(-upto // 12))}</b>  <span style='color:{THEME['text_muted']}'>MOB {upto}</span>"],
            textposition="bottom right", textfont=dict(family=THEME["font_display"], size=16, color=THEME["text"]),
        )
        return lines + heads + [label_trace]

    shapes, notes = [], []
    for y in years:
        cov = by_year[y].loc[by_year[y]["covid_period"], "mob"]
        if len(cov):
            shapes.append(dict(type="rect", xref="x", yref="paper", x0=cov.min(), x1=cov.max(), y0=0, y1=1,
                               fillcolor=THEME["covid"], line=dict(width=0), layer="below"))
            notes.append(dict(x=cov.min(), y=0.0, xref="x", yref="paper", text=f"COVID · {y}", showarrow=False,
                              xanchor="left", yanchor="bottom", font=dict(size=10, color=THEME["text_muted"])))

    step = max(1, round(max_mob / n_frames))
    mobs = list(range(step, max_mob, step)) + [max_mob]
    frames = [go.Frame(name=str(m), data=traces(m)) for m in mobs]
    fig = go.Figure(data=traces(0), frames=frames)
    fig.update_layout(height=470, shapes=shapes, annotations=notes,
                      hovermode="x unified", margin=dict(l=60, r=110, t=20, b=45))
    fig.update_xaxes(title=None, range=[0, max_mob * 1.04], dtick=12, ticksuffix="", showspikes=True,
                     spikecolor=THEME["border_strong"], spikethickness=1, spikedash="dot")
    fig.update_yaxes(title=dict(text=label, font=dict(size=11)), tickformat=".0%", range=[0, max_rate * 1.1])
    fig.add_annotation(x=1, y=0, xref="paper", yref="paper", xanchor="right", yanchor="top", yshift=-22,
                       showarrow=False, text="months on book", font=dict(size=11, color=THEME["text_muted"]))
    return fig


def segment_bars(seg, segment_type, years, colors, mob, order=None, n_frames=24):
    """Cumulative default by band, one bar per vintage, growing from zero to ``mob``.

    Frames interpolate linearly between zero and the real value at ``mob`` (pure motion, no
    in-between MOB values are implied: only the final frame is data).
    """
    d = seg[(seg["segment_type"] == segment_type) & (seg["mob"] == mob) & seg["year"].isin(years)]
    bands = [b for b in (order or sorted(d["segment_value"].unique())) if b in set(d["segment_value"])]
    max_rate = float(d["cum_default_rate"].max())
    rows = {y: d[d["year"] == y].set_index("segment_value").reindex(bands) for y in years}

    def traces(k):
        out = []
        for y in years:
            g = rows[y]
            small = g["small_cohort"].fillna(False).astype(bool)
            out.append(go.Bar(
                x=bands, y=g["cum_default_rate"] * k, name=str(y),
                marker=dict(color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4,
                            pattern=dict(shape=["/" if s else "" for s in small], fgcolor=THEME["surface"],
                                         solidity=0.35, fillmode="overlay")),
                customdata=np.stack([g["cum_default_rate"], g["n_loans"].fillna(0), g["share_of_year"].fillna(0),
                                     np.where(small, " · <300 loans", "")], axis=-1),
                hovertemplate=(f"<b>{y}</b> · %{{x}}<br><b>%{{customdata[0]:.2%}}</b> at MOB {mob}"
                               "<br>%{customdata[1]:,.0f} loans (%{customdata[2]:.0%})%{customdata[3]}<extra></extra>"),
            ))
        return out

    ease = [1 - (1 - i / n_frames) ** 3 for i in range(1, n_frames + 1)]  # ease-out
    frames = [go.Frame(name=str(i), data=traces(k)) for i, k in enumerate(ease)]
    fig = go.Figure(data=traces(0), frames=frames)
    fig.update_layout(barmode="group", bargap=0.22, bargroupgap=0.06, height=400, showlegend=False,
                      margin=dict(l=55, r=20, t=20, b=40))
    fig.update_yaxes(title=None, tickformat=".0%", range=[0, max_rate * 1.1])
    fig.update_xaxes(showgrid=False)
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
    fig.update_layout(height=360, title=f"Score × LTV · {year} · MOB {mob}",
                      xaxis_title="LTV", yaxis_title="Score", margin=dict(l=70, r=10, t=50, b=50))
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
    fig.update_layout(barmode="group", height=360, title="Mix · share of vintage", showlegend=False,
                      margin=dict(l=100, r=10, t=50, b=40))
    fig.update_xaxes(tickformat=".0%", title=None)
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
    fig.update_layout(height=max(360, 26 * len(z) + 80), margin=dict(l=70, r=10, t=40, b=20))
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
    fig.update_layout(height=max(360, 26 * len(vfix["vintage"].unique()) + 80), showlegend=False,
                      margin=dict(l=60, r=10, t=40, b=50))
    fig.update_xaxes(tickformat=".0%", title="prepaid")
    fig.update_yaxes(tickformat=".0%", title="defaulted")
    return fig
