"""Freddie Mac vintage dashboard.

Run from the project root:  uv run streamlit run dashboard/app.py

Reads only aggregate tables (see data.py). Colours and fonts live in theme.py.
Findings and narrative live in the Quarto presentation, not here.
"""
import bootstrap  # noqa: F401  (puts src/ on the path on hosts that do not install the project)
import streamlit as st

import charts
import data as ddata
from smooth import smooth_plot
from theme import css, register_plotly_template, year_colors

st.set_page_config(page_title="Mortgage vintage analysis", page_icon="📈", layout="wide")
st.markdown(css(), unsafe_allow_html=True)
register_plotly_template()


@st.cache_data
def get_data(sig):  # sig is part of the cache key (no leading underscore)
    return ddata.load()


d = get_data(ddata.source_signature())   # new data files -> new cache entry
colors = year_colors(d.years)
# The year pickers double as the colour key: each option gets its year's colour dot.
dots = "".join(
    f'.st-key-{k} button:nth-of-type({i + 1}) p::before {{content:"";display:inline-block;width:9px;height:9px;'
    f'border-radius:50%;background:{colors[y]};margin-right:7px;vertical-align:1px}}'
    for k in ("vint", "svint", "hy") for i, y in enumerate(d.years)
)
st.markdown(f"<style>{dots}</style>", unsafe_allow_html=True)
badge = ('<span class="badge warn" title="{}">preview · actuals at MOB 12/24/36/60</span>'.format(d.source_note)
         if d.is_sample else "")
st.markdown(f'<p class="eyebrow">Freddie Mac single-family · vintage analysis {badge}</p>',
            unsafe_allow_html=True)

MEASURE = {"Default": "cum_default_rate", "Prepayment": "cum_prepay_rate", "Default hazard": "default_hazard_rate"}
MEASURE_HELP = (
    "**Default**: cumulative default rate. The share of a vintage's loans that have reached default "
    "(90+ days past due or a loss event) by each month on book.\n\n"
    "**Prepayment**: cumulative prepayment rate. The share paid off in full early (sale or refinance) "
    "by each month on book.\n\n"
    "**Default hazard**: defaults in the month divided by loans still active at the start of it, "
    "smoothed over 6 months. Shows *when* risk peaks, not how much has built up."
)
MIX_SEGMENTS = ["credit_score", "score_x_ltv", "ltv", "dti"]
MIX_LABELS = {**ddata.SEGMENT_LABELS, "score_x_ltv": "FICO × LTV"}
KEY_NAMES = {"credit_score": "FICO", "score_x_ltv": "FICO × LTV", "ltv": "LTV", "dti": "DTI"}  # line-style key
tab_curves, tab_seg, tab_cmp = st.tabs(["Vintage curves", "Segment analysis", "Quarterly vintages"])

with tab_curves:
    c1, c2, c3 = st.columns([1.6, 2.2, 1])
    measure = c1.segmented_control("Measure", list(MEASURE), default="Default", key="metric", help=MEASURE_HELP) or "Default"
    picked = c2.pills("Vintage", d.years, default=d.years, selection_mode="multi", key="vint") or []
    focus = c3.selectbox("Highlight vintage", ["None", *d.years], key="focus")
    c4, c5, c6 = st.columns([1.6, 2.2, 1])
    x_label = c4.segmented_control("X-axis", ["Months on book", "Calendar date"], default="Months on book",
                                   key="xmode") or "Months on book"
    metric = MEASURE[measure]
    can_mix = metric == "cum_default_rate"
    mix_year = c5.segmented_control("Mix-adjust to vintage", d.years, default=None, key="mixyear",
                                    disabled=not can_mix, help="Re-weights each vintage's default curve to the "
                                    "chosen vintage's borrower mix (dashed lines): separates 'who was lent to' "
                                    "from 'when'.")
    mix_seg = c6.selectbox("Mix by", [m for m in MIX_SEGMENTS if m in set(d.segment_curves["segment_type"])],
                           format_func=MIX_LABELS.get, key="mixseg", disabled=not can_mix)
    mix = (mix_seg, mix_year) if can_mix and mix_year else None
    x_mode = "date" if x_label == "Calendar date" else "mob"

    fig = charts.curves_figure(d, d.years, colors, metric, x_mode, mix,
                                shade_years=[focus] if focus in picked else [])   # event bands only for the highlighted vintage
    ids = [*d.years, *[f"{y}-adj" for y in d.years]]
    selected = [y for y in d.years if y in picked]
    if mix:
        selected += [f"{y}-adj" for y in d.years if y in picked and y != mix_year]
    smooth_plot(fig, ids=ids, selected=selected, focus=None if focus == "None" else focus, kind="lines",
                base_of=[*d.years, *d.years], replay=f"{metric}-{x_mode}",
                label="Year {year}<span>MOB {mob}</span>", key="sp-curves",
                end_labels=[*d.years, *[None] * len(d.years)],        # year at the tip of each solid line
                style_key=[("Actual", False), (f"At {mix_year} {KEY_NAMES.get(mix_seg, mix_seg)} mix", True)]
                if mix else None)

with tab_seg:
    seg_types = [s for s in ddata.SEGMENT_LABELS if s in set(d.segment_fixed["segment_type"])]
    mobs = sorted(d.segment_fixed["mob"].unique())
    c1, c2, c3 = st.columns([1.4, 2.2, 1.2])
    seg_type = c1.selectbox("Segment", seg_types, format_func=ddata.SEGMENT_LABELS.get, key="seg")
    spicked = c2.pills("Vintage", d.years, default=d.years, selection_mode="multi", key="svint") or []
    mob = c3.segmented_control("Months on book", mobs, default=36 if 36 in mobs else mobs[-1],
                               format_func=str, key="smob") or mobs[-1]
    order = ddata.BAND_ORDER.get(seg_type)

    def labels(v, t=seg_type):
        return ddata.value_label(v, t)

    fig = charts.bars_figure(d.segment_fixed, seg_type, d.years, colors, mob, order, labels,
                             ddata.SEGMENT_LABELS.get(seg_type, seg_type))
    smooth_plot(fig, ids=d.years, selected=spicked, key="sp-bars", grow_ms=800, morph_ms=650)

    # default grid vintage: the worst-performing one in the data (no hard-coded years)
    worst_year = int(d.vintage_fixed.groupby("year")["cum_default_rate"].max().idxmax())
    left, right = st.columns(2)
    with left:
        hy = st.segmented_control("Vintage for the FICO × LTV grid", d.years,
                                  default=worst_year, key="hy",
                                  label_visibility="collapsed") or d.years[0]
        smooth_plot(charts.score_ltv_heatmap(d.segment_fixed, hy, mob, ddata.value_label), key="sp-grid",
                    grow_ms=900, morph_ms=700)
    with right:
        st.markdown("<div style='height:42px'></div>", unsafe_allow_html=True)
        smooth_plot(charts.mix_bars(d.segment_fixed, seg_type, d.years, colors, order, labels),
                    ids=d.years, selected=spicked, key="sp-mix", grow_ms=800)

with tab_cmp:
    mobs = sorted(d.vintage_fixed["mob"].unique())
    c1, c2 = st.columns(2)
    qmeasure = {k: v for k, v in MEASURE.items() if v != "default_hazard_rate"}
    m = c1.segmented_control("Measure ", list(qmeasure), default="Default", key="qm") or "Default"
    sm = c2.segmented_control("Months on book ", mobs, default=36 if 36 in mobs else mobs[-1],
                              format_func=str, key="sm") or mobs[-1]
    left, right = st.columns(2)
    with left:
        smooth_plot(charts.quarter_heatmap(d.vintage_fixed, qmeasure[m]), key="sp-qheat", grow_ms=900)
    with right:
        smooth_plot(charts.default_vs_prepay(d.vintage_fixed, colors, sm), key="sp-qscatter", morph_ms=750)
