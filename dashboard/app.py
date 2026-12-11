"""Freddie Mac vintage dashboard.

Run from the project root:  uv run streamlit run dashboard/app.py

Reads only aggregate tables (see data.py). Colours and fonts live in theme.py.
Findings and narrative live in the Quarto presentation, not here.
"""
import streamlit as st

import charts
import data as ddata
from smooth import smooth_plot
from theme import css, register_plotly_template, year_colors

st.set_page_config(page_title="Mortgage vintage analysis", page_icon="📈", layout="wide")
st.markdown(css(), unsafe_allow_html=True)
register_plotly_template()
PLOT = dict(width="stretch", theme=None, config={"displayModeBar": False})


@st.cache_data
def get_data():
    return ddata.load()


d = get_data()
colors = year_colors(d.years)
# The year pickers double as the colour key: each option gets its year's colour dot.
dots = "".join(
    f'.st-key-{k} button:nth-of-type({i + 1}) p::before {{content:"";display:inline-block;width:9px;height:9px;'
    f'border-radius:50%;background:{colors[y]};margin-right:7px;vertical-align:1px}}'
    for k in ("vint", "svint", "hy") for i, y in enumerate(d.years)
)
st.markdown(f"<style>{dots}</style>", unsafe_allow_html=True)
badge = ('<span class="badge warn" title="{}">preview data · exact at 1, 2, 3 and 5 years</span>'.format(d.source_note)
         if d.is_sample else "")
st.markdown(f'<p class="eyebrow">Freddie Mac mortgages · how loans perform by the year they were made {badge}</p>',
            unsafe_allow_html=True)

MEASURE = {"Defaulted": "cum_default_rate", "Paid off early": "cum_prepay_rate"}
tab_curves, tab_seg, tab_cmp = st.tabs(["Over the life of the loan", "By borrower type", "By quarter"])

with tab_curves:
    c1, c2, c3 = st.columns([1.2, 2.2, 1])
    measure = c1.segmented_control("Show", list(MEASURE), default="Defaulted", key="metric") or "Defaulted"
    picked = c2.pills("Year loans were made", d.years, default=d.years, selection_mode="multi", key="vint") or []
    focus = c3.selectbox("Highlight", ["None", *d.years], key="focus")
    metric = MEASURE[measure]
    fig = charts.curves_figure(d.year_curves, d.years, colors, metric)
    smooth_plot(fig, ids=d.years, selected=picked, focus=None if focus == "None" else focus, kind="lines",
                replay=metric, label="Year {year}<span>month {mob}</span>", key="curves")

with tab_seg:
    seg_types = [s for s in ddata.SEGMENT_LABELS if s in set(d.segment_fixed["segment_type"])]
    mobs = sorted(d.segment_fixed["mob"].unique())
    c1, c2, c3 = st.columns([1.4, 2.2, 1.2])
    seg_type = c1.selectbox("Group borrowers by", seg_types, format_func=ddata.SEGMENT_LABELS.get, key="seg")
    spicked = c2.pills("Year loans were made", d.years, default=d.years, selection_mode="multi", key="svint") or []
    mob = c3.segmented_control("Loan age", mobs, default=36 if 36 in mobs else mobs[-1],
                               format_func=charts.loan_age, key="smob") or mobs[-1]
    order = ddata.BAND_ORDER.get(seg_type)

    def labels(v, t=seg_type):
        return ddata.value_label(v, t)

    fig = charts.bars_figure(d.segment_fixed, seg_type, d.years, colors, mob, order, labels)
    smooth_plot(fig, ids=d.years, selected=spicked, kind="bars", replay=f"{seg_type}-{mob}", key="bars",
                grow_ms=800, add_ms=600, style_ms=450)

    left, right = st.columns(2)
    with left:
        hy = st.segmented_control("Year for the score × loan-to-value grid", d.years,
                                  default=2007 if 2007 in d.years else d.years[0], key="hy",
                                  label_visibility="collapsed") or d.years[0]
        st.plotly_chart(charts.score_ltv_heatmap(d.segment_fixed, hy, mob, ddata.value_label), **PLOT)
    with right:
        st.markdown("<div style='height:42px'></div>", unsafe_allow_html=True)
        shown = [y for y in d.years if y in spicked]
        st.plotly_chart(charts.mix_bars(d.segment_fixed, seg_type, shown, colors, order, labels), **PLOT)

with tab_cmp:
    mobs = sorted(d.vintage_fixed["mob"].unique())
    c1, c2 = st.columns(2)
    m = c1.segmented_control("Show ", list(MEASURE), default="Defaulted", key="qm") or "Defaulted"
    sm = c2.segmented_control("Loan age ", mobs, default=36 if 36 in mobs else mobs[-1],
                              format_func=charts.loan_age, key="sm") or mobs[-1]
    left, right = st.columns(2)
    left.plotly_chart(charts.quarter_heatmap(d.vintage_fixed, MEASURE[m]), **PLOT)
    right.plotly_chart(charts.default_vs_prepay(d.vintage_fixed, colors, sm), **PLOT)
