"""Reusable chart functions (vintage curves, heatmap triangle) using psu styling."""

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


def plot_segment_curves(curves, segment_type, rate="cum_default_rate", years=None, max_mob=None):
    """One panel per origination year, one line per segment band, COVID period hatched.

    Bands flagged ``small_cohort`` are drawn dashed, so thin evidence looks thin.
    The hatched span is where some of that year's loans were in COVID forbearance
    (``covid_period``), where 90+ DPD partly reflects payment holidays, not credit loss.
    """
    data = curves[curves["segment_type"] == segment_type]
    years = sorted(data["year"].unique()) if years is None else years
    fig, axes = plt.subplots(1, len(years), figsize=(4.5 * len(years), 4), sharey=True, squeeze=False)

    for ax, year in zip(axes[0], years):
        d = data[data["year"] == year]
        if max_mob is not None:
            d = d[d["mob"] <= max_mob]
        for value, g in d.groupby("segment_value"):
            style = "--" if g["small_cohort"].iloc[0] else "-"
            ax.plot(g["mob"], g[rate], style, label=f"{value} (n={g['n_loans'].iloc[0]:,})")
        covid = d.loc[d["covid_period"], "mob"]
        if not covid.empty:
            ax.axvspan(covid.min(), covid.max(), facecolor="none", hatch="//", edgecolor="grey", alpha=0.4)
        ax.set_title(str(year))
        ax.set_xlabel("months on book")
        ax.yaxis.set_major_formatter(PercentFormatter(1.0))
        ax.legend(fontsize=7)
    axes[0][0].set_ylabel(rate.replace("_", " "))
    fig.suptitle(f"{rate.replace('_', ' ')} by {segment_type.replace('_', ' ')}")
    fig.tight_layout()
    return fig
