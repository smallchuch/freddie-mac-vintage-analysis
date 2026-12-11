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
    # surfaces
    "bg": "#0b0e14",            # page background
    "surface": "#11151c",       # cards and chart background
    "surface_2": "#1a2030",     # raised elements, hover
    "border": "#232a38",
    "grid": "#1e2533",
    # text
    "text": "#e8ecf3",
    "text_muted": "#8b95a7",
    # accent (buttons, highlights, the big year label)
    # Purple taken from the portfolio site's theme colour (#7A5C9E), lifted for contrast on dark.
    "accent": "#9b7fd1",
    "accent_2": "#c3aef0",
    # one colour per vintage, in config.YEARS order (colour follows the vintage, never its rank)
    "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
    # sequential ramp for heatmaps (low -> high default rate)
    # one hue, dark -> light, so "more default" reads as "brighter" on the dark surface
    "sequential": ["#151a24", "#2a2340", "#46356a", "#7A5C9E", "#a98bd9", "#e2d6fb"],
    # COVID forbearance shading
    "covid": "rgba(232, 236, 243, 0.06)",
    # fonts (loaded from Google Fonts in app.py; system fallbacks after)
    "font": "Inter, -apple-system, Segoe UI, sans-serif",
    "font_display": "Space Grotesk, Inter, sans-serif",
    "font_url": "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;700&display=swap",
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
            hoverlabel=dict(bgcolor=t["surface_2"], bordercolor=t["border"], font=dict(family=t["font"], color=t["text"])),
            legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=t["text_muted"])),
            margin=dict(l=60, r=30, t=50, b=50),
        )
    )
    pio.templates[name] = template
    pio.templates.default = name
    return name


def css():
    """Streamlit CSS overrides so the page chrome matches the charts."""
    t = THEME
    return f"""
<link href="{t['font_url']}" rel="stylesheet">
<style>
  .stApp {{ background: radial-gradient(1200px 600px at 10% -10%, #1e1833 0%, {t['bg']} 55%); }}
  html, body, [class*="css"], .stMarkdown, .stText {{ font-family: {t['font']}; color: {t['text']}; }}
  h1, h2, h3 {{ font-family: {t['font_display']} !important; letter-spacing: -0.02em; }}
  [data-testid="stSidebar"] {{ background: {t['surface']}; border-right: 1px solid {t['border']}; }}
  .block-container {{ padding-top: 3.5rem; max-width: 1400px; }}
  .stTabs [data-baseweb="tab-list"] {{ gap: 4px; }}
  .stTabs [data-baseweb="tab"] {{ background: {t['surface']}; border: 1px solid {t['border']};
      border-radius: 10px 10px 0 0; padding: 8px 18px; color: {t['text_muted']}; }}
  .stTabs [aria-selected="true"] {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
  [data-testid="stPlotlyChart"] {{ background: {t['surface']}; border: 1px solid {t['border']};
      border-radius: 14px; padding: 6px; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 6px 0 18px; }}
  .kpi {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; padding: 14px 16px;
      position: relative; overflow: hidden; }}
  .kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px; background: var(--c); }}
  .kpi .lbl {{ color: {t['text_muted']}; font-size: 12px; text-transform: uppercase; letter-spacing: .08em; }}
  .kpi .val {{ font-family: {t['font_display']}; font-size: 30px; font-weight: 700; color: {t['text']}; line-height: 1.2; }}
  .kpi .sub {{ color: {t['text_muted']}; font-size: 12.5px; }}
  .hero-title {{ font-family: {t['font_display']}; font-size: 42px !important; font-weight: 700; line-height: 1.1 !important; margin: 0 0 4px; }}
  .hero-title span {{ background: linear-gradient(90deg, {t['accent']}, {t['accent_2']});
      -webkit-background-clip: text; background-clip: text; color: transparent; }}
  .hero-sub {{ color: {t['text_muted']}; font-size: 17px !important; margin: 6px 0 14px; max-width: 900px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px;
      border: 1px solid {t['border']}; color: {t['text_muted']}; background: {t['surface']}; margin-right: 6px; }}
  .badge.warn {{ color: #f2a600; border-color: #5a4310; }}
  .badge.ok {{ color: #0aac23; border-color: #1d4a25; }}
</style>
"""
