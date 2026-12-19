"""
Serie storiche pluriennali: patrimonio netto, progressione annuale ed evoluzione del valore del portafoglio.
"""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from src.container import default_container
from src.ui.theme import (
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    COLOR_PURPLE,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    format_currency,
    currency_col_formatter,
    percentage_col_formatter,
    is_privacy_mode,
    style_plotly_figure,
)


def render_historical_series(
    anno_filtro_inizio: str | None,
    anno_filtro_singolo: str | None,
    titolo_tempo: str,
) -> None:
    annual_series, monthly_series = default_container.net_worth_usecase.get_historical_series()
    st.caption(f"Evoluzione dinamica del Patrimonio Netto complessivo e delle sue componenti ({titolo_tempo})")

    df_hist_m = pd.DataFrame([
        {
            "Mese": s.periodo,
            "Liquidità": float(s.liquidita),
            "Investimenti": float(s.investimenti),
            "Beni Materiali": float(s.investimenti_materiali),
            "Crediti": float(s.crediti_attivi),
            "Patrimonio Netto": float(s.patrimonio_netto),
        }
        for s in monthly_series
    ])

    df_ann_table = pd.DataFrame([
        {
            "Esercizio": s.periodo,
            "Liquidità": float(s.liquidita),
            "Investimenti Finanziari": float(s.investimenti),
            "Beni Materiali": float(s.investimenti_materiali),
            "Crediti Netti": float(s.crediti_attivi),
            "Patrimonio Netto": float(s.patrimonio_netto),
        }
        for s in annual_series
    ])
    df_ann_table["Variazione Netta Annuale"] = df_ann_table["Patrimonio Netto"].diff().fillna(0.0)
    df_ann_table["Crescita %"] = (df_ann_table["Variazione Netta Annuale"] / df_ann_table["Patrimonio Netto"].shift(1) * 100.0).fillna(0.0)

    if anno_filtro_inizio:
        df_hist_m = df_hist_m[df_hist_m["Mese"] >= f"{anno_filtro_inizio}-01"].copy()
        df_ann_table = df_ann_table[df_ann_table["Esercizio"] >= anno_filtro_inizio].copy()
    elif anno_filtro_singolo:
        df_hist_m = df_hist_m[df_hist_m["Mese"].str.startswith(anno_filtro_singolo)].copy()
        df_ann_table = df_ann_table[df_ann_table["Esercizio"] == anno_filtro_singolo].copy()

    fig_nw = go.Figure()
    fig_nw.add_trace(go.Scatter(
        x=df_hist_m["Mese"],
        y=df_hist_m["Liquidità"],
        name="Liquidità",
        mode="lines",
        line=dict(color=COLOR_PRIMARY, width=2),
        hovertemplate="<b>%{x}</b><br>Liquidità: %{y:,.2f} €<extra></extra>",
    ))
    fig_nw.add_trace(go.Scatter(
        x=df_hist_m["Mese"],
        y=df_hist_m["Investimenti"],
        name="Portafoglio Investimenti",
        mode="lines",
        line=dict(color=COLOR_PURPLE, width=2.5),
        hovertemplate="<b>%{x}</b><br>Portafoglio Investimenti: %{y:,.2f} €<extra></extra>",
    ))
    fig_nw.add_trace(go.Scatter(
        x=df_hist_m["Mese"],
        y=df_hist_m["Beni Materiali"],
        name="Beni Materiali",
        mode="lines",
        line=dict(color="#10b981", width=2),
        hovertemplate="<b>%{x}</b><br>Beni Materiali: %{y:,.2f} €<extra></extra>",
    ))
    fig_nw.add_trace(go.Scatter(
        x=df_hist_m["Mese"],
        y=df_hist_m["Crediti"],
        name="Crediti Attivi",
        mode="lines",
        line=dict(color=COLOR_WARNING, width=2),
        hovertemplate="<b>%{x}</b><br>Crediti: %{y:,.2f} €<extra></extra>",
    ))
    fig_nw.add_trace(go.Scatter(
        x=df_hist_m["Mese"],
        y=df_hist_m["Patrimonio Netto"],
        name="Patrimonio Netto Totale",
        mode="lines+markers",
        line=dict(color=COLOR_SUCCESS, width=3.5),
        hovertemplate="<b>%{x}</b><br><b>Patrimonio Netto: %{y:,.2f} €</b><extra></extra>",
    ))
    if is_privacy_mode():
        for tr in fig_nw.data:
            tr.hovertemplate = f"<b>%{{x}}</b><br>{tr.name}: •••• €<extra></extra>"
        fig_nw.update_layout(
            **PLOTLY_LAYOUT,
            height=420,
            xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
            yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, showticklabels=False, title=""),
        )
    else:
        fig_nw.update_layout(
            **PLOTLY_LAYOUT,
            height=420,
            xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
            yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, ticksuffix=" €", title=""),
        )
    style_plotly_figure(fig_nw, height=420)
    st.plotly_chart(fig_nw, width="stretch")

    st.markdown("<div style='margin-top: 1rem;'></div>", unsafe_allow_html=True)
    st.subheader("Progressione Patrimoniale Annuale Consolidata")
    st.markdown("<div style='margin-bottom: 0.45rem;'></div>", unsafe_allow_html=True)
    st.dataframe(
        df_ann_table.style.format({
            "Liquidità": currency_col_formatter(),
            "Investimenti Finanziari": currency_col_formatter(),
            "Beni Materiali": currency_col_formatter(),
            "Crediti Netti": currency_col_formatter(),
            "Patrimonio Netto": currency_col_formatter(),
            "Variazione Netta Annuale": currency_col_formatter(show_sign=True),
            "Crescita %": percentage_col_formatter(show_sign=True),
        }),
        use_container_width=True,
        hide_index=True,
    )

    port_history = default_container.net_worth_usecase.get_portfolio_monthly_history()
    if port_history:
        st.markdown("<div style='margin-top: 1.1rem;'></div>", unsafe_allow_html=True)
        st.markdown("---")
        st.markdown("<div style='margin-top: 0.6rem;'></div>", unsafe_allow_html=True)
        render_portfolio_evolution_chart(anno_filtro_inizio, anno_filtro_singolo, port_history=port_history)


def render_portfolio_evolution_chart(
    anno_filtro_inizio: str | None = None,
    anno_filtro_singolo: str | None = None,
    port_history: list[dict] | None = None,
) -> None:
    """Mostra il grafico storico valore di mercato vs capitale versato cumulato e flussi mensili."""
    if port_history is None:
        port_history = default_container.net_worth_usecase.get_portfolio_monthly_history()
    if not port_history:
        return

    st.subheader("📈 Evoluzione del Portafoglio Investimenti nel Tempo")
    st.markdown("<div style='margin-bottom: 0.45rem;'></div>", unsafe_allow_html=True)
    df_port_hist = pd.DataFrame(port_history)

    if anno_filtro_inizio:
        df_port_hist = df_port_hist[df_port_hist["mese"] >= f"{anno_filtro_inizio}-01"].copy()
    elif anno_filtro_singolo:
        df_port_hist = df_port_hist[df_port_hist["mese"].str.startswith(anno_filtro_singolo)].copy()

    if not df_port_hist.empty:
            latest_cap = float(df_port_hist.iloc[-1]["capitale_cumulato"])
            latest_val = float(df_port_hist.iloc[-1]["valore_portafoglio"])
            latest_div = float(df_port_hist.iloc[-1]["dividendi_cumulati"])
            latest_gain = latest_val - latest_cap
            latest_tr = latest_gain + latest_div
            latest_tr_pct = (latest_tr / latest_cap * 100.0) if latest_cap > 0 else 0.0

            hide_mode = is_privacy_mode()
            ph1, ph2, ph3, ph4 = st.columns(4)
            ph1.metric("Capitale Investito", format_currency(latest_cap, hide=hide_mode))
            ph2.metric("Valore Portafoglio", format_currency(latest_val, hide=hide_mode), f"{latest_gain:+,.2f} € gain" if not hide_mode else "••••")
            ph3.metric("Dividendi Incassati", format_currency(latest_div, hide=hide_mode))
            ph4.metric("Total Return Portafoglio", format_currency(latest_tr, hide=hide_mode, show_sign=True), f"{latest_tr_pct:+.2f} %" if not hide_mode else "••••")

            fig_port_time = make_subplots(
                rows=2,
                cols=1,
                shared_xaxes=True,
                row_heights=[0.70, 0.30],
                vertical_spacing=0.08,
                subplot_titles=("Valore di Mercato vs Capitale Versato Cumulato", "Flussi Mensili: Acquisti PAC e Dividendi"),
            )

            fig_port_time.add_trace(
                go.Scatter(
                    x=df_port_hist["mese"],
                    y=df_port_hist["capitale_cumulato"],
                    name="Capitale Versato Cumulato",
                    mode="lines",
                    line=dict(color=COLOR_PURPLE, width=2.5),
                    fill="tozeroy",
                    fillcolor="rgba(139, 92, 246, 0.12)",
                    hovertemplate="<b>%{x}</b><br>Versato Cumulato: %{y:,.2f} €<extra></extra>",
                ),
                row=1,
                col=1,
            )
            fig_port_time.add_trace(
                go.Scatter(
                    x=df_port_hist["mese"],
                    y=df_port_hist["valore_portafoglio"],
                    name="Valore Portafoglio (Mercato)",
                    mode="lines+markers",
                    line=dict(color=COLOR_SUCCESS, width=3),
                    marker=dict(size=6),
                    hovertemplate="<b>%{x}</b><br>Valore Portafoglio: %{y:,.2f} €<extra></extra>",
                ),
                row=1,
                col=1,
            )

            fig_port_time.add_trace(
                go.Bar(
                    x=df_port_hist["mese"],
                    y=df_port_hist["acquisti_mese"],
                    name="Acquisti Mese (PAC)",
                    marker_color=COLOR_PURPLE,
                    hovertemplate="<b>%{x}</b><br>Acquisti Mese: %{y:,.2f} €<extra></extra>",
                ),
                row=2,
                col=1,
            )
            fig_port_time.add_trace(
                go.Bar(
                    x=df_port_hist["mese"],
                    y=df_port_hist["dividendi_mese"],
                    name="Dividendi Mese",
                    marker_color=COLOR_WARNING,
                    hovertemplate="<b>%{x}</b><br>Dividendi Mese: %{y:,.2f} €<extra></extra>",
                ),
                row=2,
                col=1,
            )

            if is_privacy_mode():
                for tr in fig_port_time.data:
                    tr.hovertemplate = f"<b>%{{x}}</b><br>{tr.name}: •••• €<extra></extra>"
                fig_port_time.update_layout(
                    **PLOTLY_LAYOUT,
                    height=520,
                    barmode="group",
                )
                fig_port_time.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
                fig_port_time.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, showticklabels=False)
            else:
                fig_port_time.update_layout(
                    **PLOTLY_LAYOUT,
                    height=520,
                    barmode="group",
                )
                fig_port_time.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
                fig_port_time.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, ticksuffix=" €")
            style_plotly_figure(fig_port_time, height=520)
            st.plotly_chart(fig_port_time, use_container_width=True)

            with st.expander("Dettaglio Mensile Flussi di Portafoglio", expanded=False):
                df_port_table = df_port_hist.rename(columns={
                    "mese": "Mese",
                    "acquisti_mese": "Acquisti Mese (€)",
                    "dividendi_mese": "Dividendi (€)",
                    "capitale_cumulato": "Capitale Cumulato (€)",
                    "dividendi_cumulati": "Dividendi Cumulati (€)",
                    "valore_portafoglio": "Valore Portafoglio (€)",
                })
                st.dataframe(
                    df_port_table.style.format({
                        "Acquisti Mese (€)": currency_col_formatter(),
                        "Dividendi (€)": currency_col_formatter(),
                        "Capitale Cumulato (€)": currency_col_formatter(),
                        "Dividendi Cumulati (€)": currency_col_formatter(),
                        "Valore Portafoglio (€)": currency_col_formatter(),
                    }),
                    use_container_width=True,
                    hide_index=True,
                )

            st.markdown("<div style='margin-bottom: 1.25rem;'></div>", unsafe_allow_html=True)
