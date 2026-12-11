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
    "cum_default_rate": ("defaulted", "Share of loans that defaulted"),
    "cum_prepay_rate": ("paid off early", "Share of loans paid off early"),
}


def loan_age(mob):
    """12 -> '1 yr', 36 -> '3 yrs' (plain-language loan age)."""
    years = mob / 12
    years = int(years) if years == int(years) else round(years, 1)
    return f"{years} yr" if years == 1 else f"{years} yrs"


def curves_figure(curves, years, colors, metric="cum_default_rate"):
    """One line per vintage (all of them, full length). The smooth component decides which are
    visible and grows them in."""
    verb, axis_title = MEASURES[metric]
    max_mob = int(curves["mob"].max())
    max_rate = float(curves[metric].max())
    fig = go.Figure()
    for y in years:
        d = curves[curves["year"] == y].sort_values("mob")
        fig.add_scatter(
            x=d["mob"], y=d[metric], mode="lines", name=str(y), showlegend=False,
            line=dict(color=colors[y], width=2.2),
            customdata=[calendar_label(y, m) for m in d["mob"]],
            hovertemplate=f"<b>{y} loans</b>  %{{y:.1%}} {verb}  <span style='color:{THEME['text_muted']}'>%{{customdata}}</span><extra></extra>",
        )
    shapes, notes = [], []
    for y in years:
        d = curves[curves["year"] == y]
        cov = d.loc[d["covid_period"], "mob"]
        if len(cov):
            shapes.append(dict(type="rect", xref="x", yref="paper", x0=cov.min(), x1=cov.max(), y0=0, y1=1,
                               fillcolor=THEME["covid"], line=dict(width=0), layer="below"))
            notes.append(dict(x=cov.min(), y=0.0, xref="x", yref="paper", showarrow=False, xanchor="left",
                              yanchor="bottom", text=f" COVID payment holidays · {y} loans",
                              font=dict(size=10, color=THEME["text_muted"])))
    fig.update_layout(height=460, shapes=shapes, annotations=notes, hovermode="x unified",
                      margin=dict(l=60, r=25, t=20, b=50), transition=dict(duration=0))
    fig.update_xaxes(title=dict(text="Months since the loan started", font=dict(size=12)),
                     range=[0, max_mob * 1.02], dtick=12, showspikes=True,
                     spikecolor=THEME["border_strong"], spikethickness=1, spikedash="dot")
    fig.update_yaxes(title=dict(text=axis_title, font=dict(size=12)), tickformat=".0%", range=[0, max_rate * 1.1])
    return fig


def bars_figure(seg, segment_type, years, colors, mob, order, value_labels):
    """Share defaulted by borrower group, one bar per vintage (all vintages; visibility is
    handled by the smooth component)."""
    d = seg[(seg["segment_type"] == segment_type) & (seg["mob"] == mob)]
    bands = [b for b in (order or sorted(d["segment_value"].unique())) if b in set(d["segment_value"])]
    labels = [value_labels(b) for b in bands]
    max_rate = float(d["cum_default_rate"].max())
    fig = go.Figure()
    for y in years:
        g = d[d["year"] == y].set_index("segment_value").reindex(bands)
        small = g["small_cohort"].fillna(False).astype(bool)
        fig.add_bar(
            x=labels, y=g["cum_default_rate"].fillna(0), name=str(y), showlegend=False,
            # small groups (<300 loans) are drawn faded: treat their rates with caution
            marker=dict(color=colors[y], line=dict(color=THEME["surface"], width=2), cornerradius=4,
                        opacity=[0.4 if v else 1.0 for v in small]),
            customdata=np.stack([g["n_loans"].fillna(0), g["share_of_year"].fillna(0),
                                 np.where(small, "<br><i>Small group: treat with caution</i>", "")], axis=-1),
            hovertemplate=(f"<b>{y} loans</b> · %{{x}}<br><b>%{{y:.1%}}</b> defaulted within {loan_age(mob)}"
                           "<br>%{customdata[0]:,.0f} loans (%{customdata[1]:.0%} of the year)%{customdata[2]}<extra></extra>"),
        )
    fig.update_layout(barmode="group", bargap=0.22, bargroupgap=0.06, height=390,
                      margin=dict(l=60, r=20, t=20, b=45))
    fig.update_yaxes(title=dict(text=f"Share defaulted within {loan_age(mob)}", font=dict(size=12)),
                     tickformat=".0%", range=[0, max_rate * 1.1])
    fig.update_xaxes(showgrid=False)
    return fig


def score_ltv_heatmap(seg, year, mob, value_labels):
    """Share defaulted for each credit score x loan-to-value pair: shows risks stacking up."""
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
        z=z.to_numpy(), x=[value_labels(v, "ltv") for v in ltvs], y=[value_labels(v, "credit_score") for v in scores], text=text, texttemplate="%{text}",
        textfont=dict(size=14, family=THEME["font_display"]),
        customdata=np.stack([n.to_numpy(), np.where(n.to_numpy() < 300, "<br><i>* Small group: treat with caution</i>", "")], axis=-1),
        xgap=3, ygap=3, showscale=False,
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        hovertemplate=("Credit score %{y}, loan-to-value %{x}<br><b>%{z:.1%}</b> defaulted within "
                       f"{loan_age(mob)}<br>%{{customdata[0]:,.0f}} loans%{{customdata[1]}}<extra></extra>"),
    ))
    fig.update_layout(height=360, title=dict(text=f"Credit score × loan-to-value · {year} loans", font=dict(size=15)),
                      margin=dict(l=95, r=10, t=45, b=40))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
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
                    hovertemplate=f"<b>{y} loans</b> · %{{y}}<br>%{{x:.0%}} of that year's loans (%{{customdata:,.0f}})<extra></extra>")
    fig.update_layout(barmode="group", height=360, showlegend=False,
                      title=dict(text="Who was lent to · share of each year's loans", font=dict(size=15)),
                      margin=dict(l=110, r=10, t=45, b=40))
    fig.update_xaxes(tickformat=".0%", title=None)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def quarter_heatmap(vfix, metric="cum_default_rate"):
    """Share defaulted (or paid off early) for each quarter's loans, at 1, 2, 3 and 5 years."""
    verb = MEASURES[metric][0]
    z = vfix.pivot_table(index="vintage", columns="mob", values=metric).sort_index(ascending=False)
    rows = [f"{v[:4]} {v[4:]}" for v in z.index]
    scale = THEME["sequential"]
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=[f"after {loan_age(m)}" for m in z.columns], y=rows, xgap=3, ygap=3, showscale=False,
        text=[[("" if pd.isna(v) else f"{v:.1%}") for v in row] for row in z.to_numpy()], texttemplate="%{text}",
        textfont=dict(size=12),
        colorscale=[[i / (len(scale) - 1), c] for i, c in enumerate(scale)],
        hovertemplate=f"<b>Loans made %{{y}}</b><br>%{{z:.1%}} {verb} %{{x}}<extra></extra>",
    ))
    fig.update_layout(height=max(380, 26 * len(z) + 70), margin=dict(l=75, r=10, t=40, b=20))
    fig.update_xaxes(showgrid=False, side="top")
    fig.update_yaxes(showgrid=False)
    return fig


def default_vs_prepay(vfix, colors, mob):
    """Each quarter's loans as a dot: how many defaulted vs how many paid off early by ``mob``."""
    d = vfix[vfix["mob"] == mob]
    fig = go.Figure()
    for y, g in d.groupby("year"):
        fig.add_scatter(x=g["cum_prepay_rate"], y=g["cum_default_rate"], mode="markers+text", name=str(y),
                        text=g["vintage"].str[4:], textposition="top center",
                        textfont=dict(color=THEME["text_muted"], size=11),
                        marker=dict(size=15, color=colors[y], line=dict(color=THEME["surface"], width=2)),
                        customdata=[f"{v[:4]} {v[4:]}" for v in g["vintage"]],
                        hovertemplate=(f"<b>Loans made %{{customdata}}</b>, after {loan_age(mob)}"
                                       "<br>%{y:.1%} defaulted<br>%{x:.0%} paid off early<extra></extra>"))
    fig.update_layout(height=max(380, 26 * len(vfix["vintage"].unique()) + 70), showlegend=False,
                      title=dict(text=f"Defaulted vs paid off early · after {loan_age(mob)}", font=dict(size=15)),
                      margin=dict(l=65, r=15, t=45, b=60))
    fig.update_xaxes(tickformat=".0%", title=dict(text="Paid off early", font=dict(size=12)))
    fig.update_yaxes(tickformat=".0%", title=dict(text="Defaulted", font=dict(size=12)))
    return fig
