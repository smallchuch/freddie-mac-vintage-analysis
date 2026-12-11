"""Freddie Mac vintage dashboard.

Run from the project root:  uv run streamlit run dashboard/app.py

Reads only aggregate tables (see data.py). Colours and fonts live in theme.py.
Findings and narrative live in the Quarto presentation, not here.
"""
import streamlit as st

import charts
import data as ddata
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
# The vintage pickers double as the legend: each option gets its vintage's colour dot.
dots = "".join(
    f'.st-key-{k} button:nth-of-type({i + 1}) p::before {{content:"";display:inline-block;width:9px;height:9px;'
    f'border-radius:50%;background:{colors[y]};margin-right:7px;vertical-align:1px}}'
    for k in ("vint", "svint", "hy") for i, y in enumerate(d.years)
)
st.markdown(f"<style>{dots}</style>", unsafe_allow_html=True)
badge = ('<span class="badge warn" title="{}">sample curves between MOB 12/24/36/60</span>'.format(d.source_note)
         if d.is_sample else "")
st.markdown(f'<p class="eyebrow">Freddie Mac · vintage analysis {badge}</p>', unsafe_allow_html=True)

tab_curves, tab_seg, tab_cmp, tab_method = st.tabs(["Curves", "Segments", "Quarters", "Method"])

with tab_curves:
    c1, c2, c3 = st.columns([1, 2.2, 1])
    metric = c1.segmented_control("Measure", ["Default", "Prepay"], default="Default", key="metric") or "Default"
    picked = c2.pills("Vintages", d.years, default=d.years, selection_mode="multi", key="vint") or d.years
    picked = [y for y in d.years if y in picked]
    focus = c3.selectbox("Highlight", ["None", *picked], key="focus")
    fig = charts.animated_vintage_curves(
        d.year_curves, picked, colors,
        metric="cum_default_rate" if metric == "Default" else "cum_prepay_rate",
        focus=None if focus == "None" else focus,
    )
    st.iframe(charts.animated_html(fig, 470), height=480)

with tab_seg:
    seg_types = [s for s in ddata.SEGMENT_LABELS if s in set(d.segment_fixed["segment_type"])]
    mobs = sorted(d.segment_fixed["mob"].unique())
    c1, c2, c3 = st.columns([1.2, 2.2, 1])
    seg_type = c1.selectbox("Cut by", seg_types, format_func=ddata.SEGMENT_LABELS.get, key="seg")
    spicked = c2.pills("Vintages", d.years, default=d.years, selection_mode="multi", key="svint") or d.years
    spicked = [y for y in d.years if y in spicked]
    mob = c3.segmented_control("MOB", mobs, default=36 if 36 in mobs else mobs[-1], key="smob") or mobs[-1]
    order = ddata.BAND_ORDER.get(seg_type)
    fig = charts.segment_bars(d.segment_fixed, seg_type, spicked, colors, mob, order)
    st.iframe(charts.animated_html(fig, 400, frame_ms=25), height=410)

    left, right = st.columns(2)
    with left:
        hy = st.segmented_control("Score × LTV vintage", d.years, default=2007 if 2007 in d.years else d.years[0],
                                  key="hy", label_visibility="collapsed") or d.years[0]
        st.plotly_chart(charts.score_ltv_heatmap(d.segment_fixed, hy, mob), **PLOT)
    with right:
        st.markdown("<div style='height:42px'></div>", unsafe_allow_html=True)
        st.plotly_chart(charts.mix_bars(d.segment_fixed, seg_type, spicked, colors, order), **PLOT)

with tab_cmp:
    mobs = sorted(d.vintage_fixed["mob"].unique())
    c1, c2 = st.columns(2)
    m = c1.segmented_control("Measure ", ["Default", "Prepay"], default="Default", key="qm") or "Default"
    sm = c2.segmented_control("MOB ", mobs, default=36 if 36 in mobs else mobs[-1], key="sm") or mobs[-1]
    left, right = st.columns(2)
    left.plotly_chart(charts.quarter_heatmap(d.vintage_fixed, "cum_default_rate" if m == "Default" else "cum_prepay_rate"), **PLOT)
    right.plotly_chart(charts.default_vs_prepay(d.vintage_fixed, colors, sm), **PLOT)

with tab_method:
    st.markdown(
        f"""
- **Data**: Freddie Mac single-family loan-level sample, 50k loans per vintage ({", ".join(map(str, d.years))}). Aggregates only.
- **Default**: first event is 90+ DPD or a loss code (02, 03, 09, 15). **Prepay**: zero balance code 01.
- **Cumulative rate at MOB m**: loans with that first event by m ÷ all loans in the cohort. Curves stop where 99% of the cohort is observed.
- **COVID** (2020-21): shaded; payment holidays were reported as arrears.
- **Hatched bars**: cohorts under 300 loans.
- **Source**: {d.source_note}
"""
    )
