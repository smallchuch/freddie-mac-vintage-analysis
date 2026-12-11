"""The dashboard's look, in ONE place: colours, fonts and the Plotly template built from them.

To match the portfolio site, change the values in THEME (and, if the base flips between light
and dark, `base` in .streamlit/config.toml). Nothing else in the dashboard hard-codes a colour.

The four vintage colours are a placeholder set that passes a colour-blind check on the dark
surface (worst adjacent pair still clearly apart for protan/deutan/tritan viewers). If you swap
in brand colours, keep them in a FIXED order: a vintage keeps its colour on every chart.
"""
import plotly.graph_objects as go
import plotly.io as pio

THEME = {
    # Colours sampled from the portfolio site (smallchuch.github.io), light theme.
    # surfaces
    "bg": "#f7f5f0",            # page background (warm off-white)
    "surface": "#fdfcfb",       # cards and chart background
    "surface_2": "#f0eee9",     # inputs, raised elements, hover
    "border": "#dcd9d2",
    "border_strong": "#c1c1c1",
    "grid": "#ebe8e2",
    # text
    "text": "#2f2f2f",
    "text_muted": "#787878",
    # accents
    "accent": "#7a5c9e",        # portfolio purple: buttons, links, highlights
    "accent_soft": "#d7cee2",   # lavender: slider tracks, dividers
    "eyebrow": "#96762d",       # gold mono labels above headings
    # one colour per vintage, in config.YEARS order (colour follows the vintage, never its rank).
    # Light-surface steps of the same hues as before; the first four pass the colour-blind and
    # 3:1 contrast checks on the card surface.
    "series": ["#257de0", "#e2621f", "#00a07f", "#b67e00", "#e24d8b", "#008a17", "#6a4ce2", "#ec4647"],
    # sequential ramp for heatmaps: one hue (portfolio purple), light = low, dark = high
    "sequential": ["#f5f2f9", "#e3dbee", "#c5b5dc", "#9f86c2", "#7a5c9e", "#4f3a6b"],
    # COVID forbearance shading
    "covid": "rgba(122, 92, 158, 0.07)",
    # fonts (loaded from Google Fonts below; system fallbacks after)
    "font": "DM Sans, -apple-system, Segoe UI, sans-serif",
    "font_display": "Inter, DM Sans, sans-serif",
    "font_mono": "JetBrains Mono, ui-monospace, Consolas, monospace",
    "font_url": "https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=Inter:wght@600;700;800&family=JetBrains+Mono:wght@400;500&display=swap",
}


def year_colors(years):
    """Map each vintage year to its colour by its position in ``years`` (config.YEARS order)."""
    series = THEME["series"]
    if len(years) <= len(series):
        return {y: series[i] for i, y in enumerate(years)}
    # More vintages than hues: fall back to an ordered ramp (oldest -> newest), not recycled hues.
    import plotly.colors as pc

    ramp = pc.sample_colorscale("Turbo", [i / (len(years) - 1) for i in range(len(years))])
    return dict(zip(years, ramp))


def register_plotly_template(name="portfolio"):
    t = THEME
    template = go.layout.Template(
        layout=go.Layout(
            paper_bgcolor=t["surface"],
            plot_bgcolor=t["surface"],
            font=dict(family=t["font"], color=t["text"], size=13),
            title=dict(font=dict(family=t["font_display"], size=18, color=t["text"]), x=0, xanchor="left"),
            colorway=t["series"],
            xaxis=dict(
                gridcolor=t["grid"], zeroline=False, linecolor=t["border"], tickcolor=t["border"],
                title=dict(font=dict(color=t["text_muted"])), tickfont=dict(color=t["text_muted"]),
            ),
            yaxis=dict(
                gridcolor=t["grid"], zeroline=False, linecolor=t["border"],
                title=dict(font=dict(color=t["text_muted"])), tickfont=dict(color=t["text_muted"]),
            ),
            hoverlabel=dict(bgcolor=t["surface"], bordercolor=t["border_strong"], font=dict(family=t["font"], color=t["text"])),
            legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=t["text_muted"])),
            margin=dict(l=60, r=30, t=50, b=50),
        )
    )
    pio.templates[name] = template
    pio.templates.default = name
    return name


def css():
    """Streamlit CSS overrides so the page chrome matches the portfolio site."""
    t = THEME
    return f"""
<link href="{t['font_url']}" rel="stylesheet">
<style>
  .stApp {{ background: {t['bg']}; }}
  html, body, .stMarkdown, .stText, label, p {{ font-family: {t['font']}; color: {t['text']}; }}
  h1, h2, h3 {{ font-family: {t['font_display']} !important; letter-spacing: -0.02em; color: {t['text']}; }}
  header[data-testid="stHeader"] {{ background: {t['bg']}; border-bottom: 1px solid {t['border']}; }}
  [data-testid="stSidebar"] {{ background: {t['surface']}; border-right: 1px solid {t['border']}; }}
  .block-container {{ padding-top: 3.5rem; max-width: 1360px; }}
  .stTabs [data-baseweb="tab-list"] {{ gap: 22px; border-bottom: 1px solid {t['border']}; }}
  .stTabs [role="tab"] p {{ font-size: 15px; font-weight: 500; color: {t['text_muted']}; }}
  .stTabs [aria-selected="true"] p {{ color: {t['accent']}; }}
  .stTabs [data-baseweb="tab-highlight"] {{ background: {t['accent']}; }}
  [data-testid="stPlotlyChart"], .st-key-curves, .st-key-bars {{ background: {t['surface']};
      border: 1px solid {t['border']}; border-radius: 14px; padding: 8px; box-sizing: border-box; overflow: hidden; }}
  iframe {{ border: 1px solid {t['border']} !important; border-radius: 14px; background: {t['surface']}; }}
  [data-baseweb="select"] > div, [data-baseweb="input"] > div {{ background: {t['surface_2']}; border-color: transparent; }}
  .stCaption, [data-testid="stCaptionContainer"] {{ color: {t['text_muted']} !important; }}
  .eyebrow {{ font-family: {t['font_mono']}; color: {t['eyebrow']}; font-size: 13px; letter-spacing: .18em;
      text-transform: uppercase; margin: 0 0 10px; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; margin: 8px 0 22px; }}
  .kpi {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; padding: 16px 18px; }}
  .kpi .lbl {{ font-family: {t['font_mono']}; color: {t['text_muted']}; font-size: 12px; text-transform: uppercase;
      letter-spacing: .12em; display: flex; align-items: center; gap: 8px; }}
  .kpi .lbl i {{ width: 10px; height: 10px; border-radius: 50%; background: var(--c); display: inline-block; }}
  .kpi .val {{ font-family: {t['font_display']}; font-size: 34px; font-weight: 700; color: {t['text']}; line-height: 1.25; }}
  .kpi .sub {{ color: {t['text_muted']}; font-size: 13px; }}
  .hero-title {{ font-family: {t['font_display']}; font-size: 44px !important; font-weight: 700; color: {t['text']};
      line-height: 1.1 !important; margin: 0 0 8px; letter-spacing: -0.02em; }}
  .hero-title span {{ color: {t['accent']}; }}
  .hero-sub {{ color: {t['text_muted']} !important; font-size: 17px !important; margin: 4px 0 16px; max-width: 900px; }}
  .badge {{ display: inline-block; padding: 4px 12px; border-radius: 999px; font-size: 12.5px; font-family: {t['font_mono']};
      border: 1px solid {t['border_strong']}; color: {t['text_muted']}; background: {t['surface']}; margin-right: 6px; }}
  .badge.warn {{ color: {t['eyebrow']}; border-color: #d9c9a0; background: #fbf6ea; }}
  .badge.ok {{ color: #1d7a3a; border-color: #b9dcc4; }}
</style>
"""
