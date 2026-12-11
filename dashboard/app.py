"""Freddie Mac vintage dashboard (mock-up).

Run from the project root:  uv run streamlit run dashboard/app.py

Reads only aggregate tables (see data.py). Colours and fonts live in theme.py.
"""
import streamlit as st

import charts
import data as ddata
from theme import css, register_plotly_template, year_colors

st.set_page_config(page_title="Mortgage vintage analysis", page_icon="📈", layout="wide")
st.markdown(css(), unsafe_allow_html=True)
register_plotly_template()
PLOT = dict(use_container_width=True, theme=None, config={"displayModeBar": False})


@st.cache_data
def get_data():
    return ddata.load()


d = get_data()
colors = year_colors(d.years)

# ---------------------------------------------------------------- header

st.markdown(
    '<p class="eyebrow">Freddie Mac single-family loans · vintage analysis</p>'
    '<p class="hero-title">When a loan was written <span>matters more than who it was written to</span></p>'
    '<p class="hero-sub">How defaults built up over the life of Freddie Mac mortgages originated in '
    f'{", ".join(map(str, d.years[:-1]))} and {d.years[-1]}: pre-crisis, peak-crisis, post-crisis and normal times.</p>',
    unsafe_allow_html=True,
)
badge = ('<span class="badge warn">● Sample curves between MOB 12/24/36/60</span>' if d.is_sample
         else '<span class="badge ok">● Live pipeline output</span>')
st.markdown(f'{badge}<span class="badge">Freddie Mac single-family sample · 50k loans per vintage</span>'
            '<span class="badge">Default = 90+ DPD or loss event</span>', unsafe_allow_html=True)
if d.is_sample:
    st.caption(d.source_note)

# KPI tiles: cumulative default at MOB 36 and 60 per vintage
tiles = []
yc = d.year_curves
for y in d.years:
    g = yc[yc["year"] == y].set_index("mob")["cum_default_rate"]
    m36 = g.get(36)
    m60 = g.get(60)
    tiles.append(
        f'<div class="kpi" style="--c:{colors[y]}"><div class="lbl"><i></i>{y} vintage</div>'
        f'<div class="val">{m36:.1%}</div>'
        f'<div class="sub">defaulted by MOB 36 · {m60:.1%} by MOB 60</div></div>'
        if m36 is not None and m60 is not None else ""
    )
st.markdown(f'<div class="kpi-row">{"".join(tiles)}</div>', unsafe_allow_html=True)

tab_hero, tab_seg, tab_cmp, tab_method = st.tabs(
    ["Vintage curves", "Who was lent to", "Vintage comparison", "Method"]
)

# ---------------------------------------------------------------- hero

with tab_hero:
    c1, c2, c3, c4 = st.columns([1.3, 1.3, 1.2, 1])
    metric = c1.segmented_control(
        "Measure", ["Default", "Prepayment"], default="Default", key="metric"
    ) or "Default"
    mode = c2.segmented_control(
        "Animation", ["One vintage at a time", "All together"], default="One vintage at a time", key="mode"
    ) or "One vintage at a time"
    focus = c3.selectbox("Highlight vintage", ["None", *d.years], key="focus")
    speed = c4.select_slider("Speed", ["Slow", "Normal", "Fast"], value="Normal")
    fig = charts.animated_vintage_curves(
        d.year_curves, d.years, colors,
        metric="cum_default_rate" if metric == "Default" else "cum_prepay_rate",
        mode="sequential" if mode.startswith("One") else "race",
        focus=None if focus == "None" else focus,
        duration_ms={"Slow": 90, "Normal": 45, "Fast": 20}[speed],
    )
    st.plotly_chart(fig, **PLOT)
    st.caption("Press ▶ Play to watch each vintage's defaults build up month by month; drag the slider to jump "
               "to a vintage. Shaded band = COVID forbearance months, when payment holidays showed up as arrears.")

# ---------------------------------------------------------------- segments

with tab_seg:
    seg_types = [s for s in ddata.SEGMENT_LABELS if s in set(d.segment_fixed["segment_type"])]
    c1, c2 = st.columns([2, 3])
    seg_type = c1.selectbox("Cut by", seg_types, format_func=ddata.SEGMENT_LABELS.get, key="seg")
    order = ddata.BAND_ORDER.get(seg_type)
    c2.markdown("<br>", unsafe_allow_html=True)
    st.plotly_chart(charts.segment_bars(d.segment_fixed, seg_type, d.years, colors, order), **PLOT)
    st.caption("Hatched bars = fewer than 300 loans, so treat the rate as noisy. Press ▶ to age the book from MOB 12 to 60.")

    left, right = st.columns(2)
    with left:
        h1, h2 = st.columns(2)
        hy = h1.selectbox("Vintage", d.years, index=d.years.index(2007) if 2007 in d.years else 0, key="hy")
        mobs = sorted(d.segment_fixed["mob"].unique())
        hm = h2.selectbox("MOB", mobs, index=mobs.index(36) if 36 in mobs else len(mobs) - 1, key="hm")
        st.plotly_chart(charts.score_ltv_heatmap(d.segment_fixed, hy, hm), **PLOT)
        st.caption("Risk layering: weak score AND high LTV together. * = fewer than 300 loans.")
    with right:
        st.markdown("<div style='height:76px'></div>", unsafe_allow_html=True)
        st.plotly_chart(charts.mix_bars(d.segment_fixed, seg_type, d.years, colors, order), **PLOT)
        st.caption("The 'who' half of the story: how much of each vintage sat in each band.")

# ---------------------------------------------------------------- comparison

with tab_cmp:
    c1, c2 = st.columns([1, 1])
    with c1:
        m = st.segmented_control("Measure ", ["Default", "Prepayment"], default="Default", key="qm") or "Default"
        st.plotly_chart(charts.quarter_heatmap(d.vintage_fixed, "cum_default_rate" if m == "Default" else "cum_prepay_rate"), **PLOT)
    with c2:
        mobs = sorted(d.vintage_fixed["mob"].unique())
        sm = st.select_slider("Months on book", mobs, value=36 if 36 in mobs else mobs[-1], key="sm")
        st.plotly_chart(charts.default_vs_prepay(d.vintage_fixed, colors, sm), **PLOT)
        st.caption("Bottom right = loans paid off early (refinanced as rates fell); top left = trapped borrowers who defaulted.")

# ---------------------------------------------------------------- method

with tab_method:
    st.markdown(
        f"""
**Data.** Freddie Mac Single-Family Loan-Level Dataset, yearly sample files (50,000 loans per origination year).
Vintages shown: {", ".join(map(str, d.years))} (from `config.YEARS`). The dashboard reads only aggregate tables, never loan rows.

**Default.** A loan's first event is default if it reaches 90+ days past due, or leaves the book with a
loss code (02 third-party sale, 03 short sale, 09 REO, 15 note sale). Prepayment = zero balance code 01.

**Cumulative default rate at MOB m.** Loans whose first event was default by month m on book, divided by every
loan in the cohort. Curves stop at the age by which 99% of the cohort has been observed.

**COVID.** Payment holidays in 2020-21 were reported as arrears, so 90+ DPD in that window is partly
forbearance rather than credit loss. It is shaded, not removed.

**Source of these charts.** {d.source_note}
"""
    )
