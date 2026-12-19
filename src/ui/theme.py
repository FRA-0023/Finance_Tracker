"""
Design tokens, helper Plotly e fogli di stile globali per l'interfaccia Streamlit.
Centralizza la palette Obsidian/Slate, la formattazione Privacy Mode e i template grafici.
"""

from typing import Any, Callable, Optional
import pandas as pd
import streamlit as st

# Token cromatici semantici centralizzati per mantenere coerenza tra KPI Streamlit e serie Plotly
COLOR_PRIMARY = "#3b82f6"       # Cobalt Blue
COLOR_PRIMARY_HOVER = "#2563eb"
COLOR_SUCCESS = "#10b981"       # Emerald
COLOR_DANGER = "#ef4444"        # Rose / Crimson
COLOR_WARNING = "#f59e0b"       # Amber
COLOR_PURPLE = "#8b5cf6"        # Violet
COLOR_CYAN = "#06b6d4"          # Cyan
COLOR_TEAL = "#14b8a6"          # Teal
COLOR_INDIGO = "#6366f1"        # Indigo
COLOR_PINK = "#ec4899"          # Pink

# Superfici e bordi hairline su scala Obsidian/Slate per alto contrasto senza bagliore
BG_APP = "#090b10"
BG_SIDEBAR = "#0d1017"
BG_CARD = "#11151d"
BG_CARD_SUBTLE = "#171c27"
BORDER_COLOR = "rgba(255, 255, 255, 0.08)"
BORDER_SUBTLE = "rgba(255, 255, 255, 0.14)"
GRID_COLOR = "rgba(255, 255, 255, 0.06)"
TEXT_COLOR = "#f8fafc"
TEXT_MUTED = "#cbd5e1"
TEXT_SUBTLE = "#94a3b8"

FONT_SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
FONT_MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

# Esclude xaxis, yaxis e hovermode per evitare conflitti di keyword quando i tab espandono **PLOTLY_LAYOUT prima di style_plotly_figure
PLOTLY_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(color=TEXT_COLOR, family=FONT_SANS, size=12),
    margin=dict(l=18, r=18, t=28, b=20),
    separators=",.",
    hoverlabel=dict(
        bgcolor=BG_CARD_SUBTLE,
        bordercolor=BORDER_SUBTLE,
        font=dict(color=TEXT_COLOR, family=FONT_SANS, size=12),
    ),
)


def style_plotly_figure(
    fig: Any,
    *,
    height: Optional[int] = None,
    hovermode: Optional[str] = None,
    show_xgrid: Optional[bool] = None,
    show_ygrid: Optional[bool] = None,
) -> Any:
    """
    Rifinitura uniforme per figure Plotly: sfondi trasparenti, griglia coerente con
    l'orientamento delle serie, tooltip scuri e tipografia numerica allineata.
    """
    # Le tabelle con barre orizzontali invertono gli assi della griglia; i grafici polari adottano hovermode "closest"
    has_only_polar_or_pie = bool(fig.data) and all(
        getattr(tr, "type", "") in ("pie", "sunburst", "treemap", "funnelarea")
        for tr in fig.data
    )
    has_horizontal_bar = bool(fig.data) and any(
        getattr(tr, "type", "") == "bar" and getattr(tr, "orientation", "v") == "h"
        for tr in fig.data
    )

    if show_xgrid is None:
        show_xgrid = has_horizontal_bar
    if show_ygrid is None:
        show_ygrid = not has_horizontal_bar

    resolved_hovermode = hovermode
    if resolved_hovermode is None:
        resolved_hovermode = "closest" if (has_only_polar_or_pie or has_horizontal_bar) else "x unified"

    layout_updates: dict[str, Any] = {
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": dict(color=TEXT_COLOR, family=FONT_SANS, size=12),
        "separators": ",.",
        "hovermode": resolved_hovermode,
        "hoverlabel": dict(
            bgcolor=BG_CARD_SUBTLE,
            bordercolor=BORDER_SUBTLE,
            font=dict(color=TEXT_COLOR, family=FONT_SANS, size=12),
        ),
    }
    if height is not None:
        layout_updates["height"] = height

    fig.update_layout(**layout_updates)

    if not has_only_polar_or_pie:
        fig.update_xaxes(
            showgrid=show_xgrid,
            gridcolor=GRID_COLOR,
            zeroline=False,
            tickfont=dict(color=TEXT_SUBTLE, size=11),
            automargin=True,
        )
        fig.update_yaxes(
            showgrid=show_ygrid,
            gridcolor=GRID_COLOR,
            zeroline=True,
            zerolinecolor="rgba(255, 255, 255, 0.10)",
            tickfont=dict(color=TEXT_SUBTLE, size=11),
            automargin=True,
        )

    return fig


def inject_global_css() -> None:
    """
    Inietta il design system Obsidian/Slate con tipografia Inter e JetBrains Mono,
    allineamento tabulare sui numeri contabili, gerarchia card e focus ring sui controlli.
    """
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {{
            font-family: {FONT_SANS} !important;
            -webkit-font-smoothing: antialiased !important;
            -moz-osx-font-smoothing: grayscale !important;
            color: {TEXT_COLOR} !important;
        }}

        div[data-testid="stAppViewContainer"],
        .stApp {{
            background-color: {BG_APP} !important;
        }}

        .block-container {{
            max-width: 1620px !important;
            padding-top: 1rem !important;
            padding-bottom: 1.5rem !important;
            padding-left: 1.25rem !important;
            padding-right: 1.25rem !important;
        }}

        div[data-testid="stAppViewContainer"] section.main [data-testid="stVerticalBlock"] {{
            gap: 0.6rem !important;
        }}

        header[data-testid="stHeader"] {{
            display: none !important;
        }}

        /* Scrollbars */
        ::-webkit-scrollbar {{
            width: 7px !important;
            height: 7px !important;
        }}
        ::-webkit-scrollbar-track {{
            background: {BG_APP} !important;
        }}
        ::-webkit-scrollbar-thumb {{
            background: rgba(255, 255, 255, 0.12) !important;
            border-radius: 4px !important;
        }}
        ::-webkit-scrollbar-thumb:hover {{
            background: rgba(255, 255, 255, 0.22) !important;
        }}

        /* Headings hierarchy */
        h1, div[data-testid="stHeadingWithActionElements"] h1 {{
            font-size: 1.55rem !important;
            font-weight: 700 !important;
            letter-spacing: -0.025em !important;
            color: {TEXT_COLOR} !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.22 !important;
        }}
        h2, div[data-testid="stHeadingWithActionElements"] h2 {{
            font-size: 1.2rem !important;
            font-weight: 600 !important;
            letter-spacing: -0.02em !important;
            color: {TEXT_COLOR} !important;
            margin-top: 0.3rem !important;
            margin-bottom: 0.25rem !important;
            line-height: 1.28 !important;
        }}
        h3, div[data-testid="stHeadingWithActionElements"] h3 {{
            font-size: 1.02rem !important;
            font-weight: 600 !important;
            letter-spacing: -0.015em !important;
            color: #e2e8f0 !important;
            margin-top: 0.45rem !important;
            margin-bottom: 0.2rem !important;
            line-height: 1.28 !important;
        }}

        div[data-testid="stCaptionContainer"] {{
            font-size: 0.81rem !important;
            color: {TEXT_SUBTLE} !important;
            margin-top: -0.08rem !important;
            margin-bottom: 0.4rem !important;
            line-height: 1.4 !important;
        }}

        /* KPI cards and tabular-nums alignment */
        .ft-tabular,
        .ft-mono,
        code, pre {{
            font-variant-numeric: tabular-nums !important;
        }}
        .ft-mono, code {{
            font-family: {FONT_MONO} !important;
        }}

        div[data-testid="stMetric"] {{
            background: linear-gradient(180deg, {BG_CARD_SUBTLE} 0%, {BG_CARD} 100%) !important;
            border: 1px solid {BORDER_COLOR} !important;
            border-radius: 10px !important;
            padding: 11px 14px !important;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.28) !important;
            transition: border-color 0.18s ease, transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.18s ease !important;
        }}
        div[data-testid="stMetric"]:hover {{
            border-color: {BORDER_SUBTLE} !important;
        }}
        div[data-testid="stMetric"][data-nav-target] {{
            cursor: pointer !important;
        }}
        div[data-testid="stMetric"][data-nav-target]:hover {{
            border-color: rgba(59, 130, 246, 0.55) !important;
            background: {BG_CARD_SUBTLE} !important;
            box-shadow: 0 6px 18px rgba(59, 130, 246, 0.14) !important;
            transform: translateY(-1px) !important;
        }}
        div[data-testid="stMetric"][data-nav-target]:hover div[data-testid="stMetricLabel"] p {{
            color: #93c5fd !important;
        }}
        div[data-testid="stMetric"][data-nav-target]:active {{
            transform: translateY(0px) scale(0.995) !important;
        }}

        /* Collassa l'iframe del ponte JS di navigazione per evitare spazi bianchi fantasma nel layout */
        div[data-testid="stCustomComponentV1"] {{
            position: absolute !important;
            width: 0px !important;
            height: 0px !important;
            opacity: 0 !important;
            pointer-events: none !important;
            border: none !important;
            overflow: hidden !important;
        }}

        div[data-testid="stMetricLabel"] {{
            font-size: 10.5px !important;
            font-weight: 600 !important;
            text-transform: uppercase !important;
            letter-spacing: 0.06em !important;
            color: {TEXT_SUBTLE} !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            margin-bottom: 2px !important;
        }}
        div[data-testid="stMetricValue"] {{
            font-size: 20px !important;
            font-weight: 700 !important;
            color: {TEXT_COLOR} !important;
            font-variant-numeric: tabular-nums !important;
            font-feature-settings: "tnum" 1, "cv02" 1, "cv03" 1, "cv04" 1 !important;
            letter-spacing: -0.02em !important;
            line-height: 1.25 !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(6)) div[data-testid="stMetricValue"] {{
            font-size: 16.5px !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(6)) div[data-testid="stMetricLabel"] {{
            font-size: 10px !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(5)) div[data-testid="stMetricValue"] {{
            font-size: 18.5px !important;
        }}
        div[data-testid="stMetricDelta"] {{
            display: inline-flex !important;
            align-items: center !important;
            font-size: 11px !important;
            font-weight: 500 !important;
            font-variant-numeric: tabular-nums !important;
            margin-top: 4px !important;
            padding: 1px 6px !important;
            border-radius: 5px !important;
            background: rgba(255, 255, 255, 0.04) !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            max-width: 100% !important;
        }}

        /* Navigation Tabs */
        div[data-testid="stTabs"] {{
            margin-top: 0.35rem !important;
        }}
        div[data-baseweb="tab-list"] {{
            gap: 4px !important;
            background-color: transparent !important;
            border-bottom: 1px solid {BORDER_COLOR} !important;
            padding-bottom: 0px !important;
        }}
        button[data-baseweb="tab"] {{
            font-size: 12.5px !important;
            font-weight: 500 !important;
            color: {TEXT_SUBTLE} !important;
            background: transparent !important;
            border-radius: 7px 7px 0 0 !important;
            padding: 8px 12px !important;
            border: 1px solid transparent !important;
            border-bottom: 2px solid transparent !important;
            transition: color 0.15s ease, border-color 0.15s ease, background-color 0.15s ease !important;
        }}
        button[data-baseweb="tab"]:hover {{
            color: {TEXT_COLOR} !important;
            background-color: rgba(255, 255, 255, 0.04) !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            color: {TEXT_COLOR} !important;
            font-weight: 600 !important;
            background-color: rgba(59, 130, 246, 0.10) !important;
            border-bottom: 2px solid {COLOR_PRIMARY} !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            display: none !important;
        }}

        /* Buttons hierarchy */
        div.stButton > button,
        div.stDownloadButton > button,
        div[data-testid="stFormSubmitButton"] > button {{
            border-radius: 8px !important;
            font-size: 13px !important;
            font-weight: 500 !important;
            padding: 7px 14px !important;
            transition: all 0.15s ease !important;
            border: 1px solid {BORDER_COLOR} !important;
            background: {BG_CARD_SUBTLE} !important;
            color: {TEXT_COLOR} !important;
        }}
        div[data-testid="column"]:has(button[key="btn_header_privacy"]) button {{
            font-size: 11.5px !important;
            padding: 6px 10px !important;
            border-radius: 7px !important;
        }}
        div.stButton > button:hover,
        div.stDownloadButton > button:hover,
        div[data-testid="stFormSubmitButton"] > button:hover {{
            background: #1f2636 !important;
            border-color: {BORDER_SUBTLE} !important;
            color: #ffffff !important;
            transform: translateY(-1px) !important;
        }}
        div.stButton > button[kind="primary"],
        div.stButton > button[type="primary"],
        div[data-testid="stFormSubmitButton"] > button[kind="primary"],
        div[data-testid="stFormSubmitButton"] > button[type="primary"] {{
            background: linear-gradient(180deg, {COLOR_PRIMARY} 0%, {COLOR_PRIMARY_HOVER} 100%) !important;
            border-color: rgba(96, 165, 250, 0.45) !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            box-shadow: 0 2px 10px rgba(37, 99, 235, 0.28) !important;
        }}
        div.stButton > button[kind="primary"]:hover,
        div.stButton > button[type="primary"]:hover,
        div[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover,
        div[data-testid="stFormSubmitButton"] > button[type="primary"]:hover {{
            background: linear-gradient(180deg, #60a5fa 0%, {COLOR_PRIMARY_HOVER} 100%) !important;
            border-color: #93c5fd !important;
            box-shadow: 0 4px 14px rgba(37, 99, 235, 0.42) !important;
        }}

        /* Form inputs & focus rings */
        div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div,
        div.stTextInput > div > div > input,
        div.stNumberInput > div > div > input,
        div.stDateInput > div > div > input {{
            background: {BG_CARD} !important;
            border: 1px solid {BORDER_COLOR} !important;
            border-radius: 8px !important;
            color: {TEXT_COLOR} !important;
            font-size: 13px !important;
            font-variant-numeric: tabular-nums !important;
            transition: border-color 0.15s ease, box-shadow 0.15s ease !important;
        }}
        div.stTextInput > div > div > input:focus,
        div.stNumberInput > div > div > input:focus,
        div.stDateInput > div > div > input:focus,
        div[data-baseweb="select"] > div:focus-within,
        div[data-baseweb="input"] > div:focus-within {{
            border-color: {COLOR_PRIMARY} !important;
            box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.18) !important;
        }}

        /* Dataframes and tables */
        div[data-testid="stDataFrame"],
        div[data-testid="stTable"] {{
            border: 1px solid {BORDER_COLOR} !important;
            border-radius: 10px !important;
            overflow: hidden !important;
            background: {BG_CARD} !important;
            font-variant-numeric: tabular-nums !important;
        }}
        div[data-testid="stDataFrame"] * {{
            font-variant-numeric: tabular-nums !important;
        }}
        div[data-testid="stTable"] thead tr th {{
            background: {BG_CARD_SUBTLE} !important;
            color: {TEXT_MUTED} !important;
            font-size: 11px !important;
            text-transform: uppercase !important;
            letter-spacing: 0.04em !important;
            border-bottom: 1px solid {BORDER_COLOR} !important;
            padding: 8px 10px !important;
        }}
        div[data-testid="stTable"] tbody tr td {{
            border-bottom: 1px solid {GRID_COLOR} !important;
            padding: 7px 10px !important;
            font-size: 12.5px !important;
        }}

        /* Sidebar hierarchy */
        section[data-testid="stSidebar"] {{
            background: {BG_SIDEBAR} !important;
            border-right: 1px solid {BORDER_COLOR} !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSidebarHeader"] {{
            display: none !important;
            height: 0px !important;
            min-height: 0px !important;
            padding: 0 !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"],
        section[data-testid="stSidebar"] .block-container {{
            padding-top: 0.75rem !important;
            padding-left: 0.35rem !important;
            padding-right: 0.35rem !important;
        }}
        section[data-testid="stSidebar"] div.stButton {{
            margin-bottom: -2px !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"] {{
            gap: 6px !important;
            margin-bottom: 2px !important;
        }}
        section[data-testid="stSidebar"] hr {{
            margin-top: 0.5rem !important;
            margin-bottom: 0.5rem !important;
            border-color: {BORDER_COLOR} !important;
        }}
        section[data-testid="stSidebar"] h2 {{
            font-size: 0.9rem !important;
            text-transform: uppercase !important;
            letter-spacing: 0.06em !important;
            color: {TEXT_SUBTLE} !important;
            font-weight: 700 !important;
            margin-bottom: 0.3rem !important;
        }}

        /* Dialogs & Expanders */
        div[role="dialog"] {{
            background: {BG_CARD} !important;
            border: 1px solid {BORDER_SUBTLE} !important;
            border-radius: 12px !important;
            box-shadow: 0 20px 50px rgba(0, 0, 0, 0.65) !important;
        }}
        div[role="dialog"] h2 {{
            font-size: 1.2rem !important;
            font-weight: 700 !important;
            color: {TEXT_COLOR} !important;
        }}
        div[data-testid="stExpander"] {{
            background: {BG_CARD} !important;
            border: 1px solid {BORDER_COLOR} !important;
            border-radius: 10px !important;
        }}

        /* Dividers */
        hr {{
            border-color: {BORDER_COLOR} !important;
            margin-top: 0.6rem !important;
            margin-bottom: 0.6rem !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def is_privacy_mode() -> bool:
    """Verifica se la modalita di mascheramento saldi e attiva nella sessione Streamlit corrente."""
    return st.session_state.get("hide_balances", False)


def format_currency(
    val: Any,
    hide: Optional[bool] = None,
    show_sign: bool = False,
    precision: int = 2,
    placeholder: str = "•••• €",
) -> str:
    """
    Formatta un valore monetario in euro.
    Se la modalita privacy e attiva, restituisce la stringa segnaposto mascherata.
    """
    if hide is None:
        hide = is_privacy_mode()
    if hide:
        return placeholder
    if val is None or pd.isna(val):
        return "—"
    try:
        num = float(val)
        sign = "+" if show_sign else ""
        return f"{num:{sign},.{precision}f} €"
    except (ValueError, TypeError):
        return str(val)


def format_percentage(
    val: Any,
    hide: Optional[bool] = None,
    show_sign: bool = False,
    precision: int = 1,
    placeholder: str = "•••• %",
) -> str:
    """
    Formatta una percentuale numerica.
    Se la modalita privacy e attiva, restituisce la stringa segnaposto mascherata.
    """
    if hide is None:
        hide = is_privacy_mode()
    if hide:
        return placeholder
    if val is None or pd.isna(val):
        return "—"
    try:
        num = float(val)
        sign = "+" if show_sign else ""
        return f"{num:{sign}.{precision}f} %"
    except (ValueError, TypeError):
        return str(val)


def currency_col_formatter(
    hide: Optional[bool] = None,
    show_sign: bool = False,
    precision: int = 2,
    placeholder: str = "•••• €",
) -> Callable[[Any], str]:
    """
    Genera un callable per df.style.format compatibile con la modalita privacy.
    """
    if hide is None:
        hide = is_privacy_mode()
    if hide:
        return lambda _: placeholder
    sign = "+" if show_sign else ""
    return lambda v: f"{float(v):{sign},.{precision}f} €" if (v is not None and not pd.isna(v)) else "—"


def percentage_col_formatter(
    hide: Optional[bool] = None,
    show_sign: bool = False,
    precision: int = 1,
    placeholder: str = "•••• %",
) -> Callable[[Any], str]:
    """
    Genera un callable percentuale per df.style.format compatibile con la modalita privacy.
    """
    if hide is None:
        hide = is_privacy_mode()
    if hide:
        return lambda _: placeholder
    sign = "+" if show_sign else ""
    return lambda v: f"{float(v):{sign}.{precision}f} %" if (v is not None and not pd.isna(v)) else "—"


def clean_text_col_formatter() -> Callable[[Any], str]:
    """
    Formatta stringhe o valori categorici sostituendo None, nan o stringhe vuote con un trattino pulito.
    """
    return lambda v: "—" if (v is None or pd.isna(v) or str(v).strip().lower() in ("none", "nan", "")) else str(v).strip()
