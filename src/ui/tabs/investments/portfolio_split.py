"""
Grafico a torta e tabella dei pesi per la suddivisione del portafoglio investimenti.
"""

import pandas as pd
import plotly.express as px
import streamlit as st

from src.ui.theme import PLOTLY_LAYOUT, currency_col_formatter, percentage_col_formatter, is_privacy_mode, style_plotly_figure


def render_portfolio_split(snap) -> None:
    if not snap.strumenti_in_portafoglio:
        return
    df_port_view = pd.DataFrame(snap.strumenti_in_portafoglio)

    st.subheader("🥧 Suddivisione del Portafoglio Investimenti")
    st.caption("Pesi percentuali e controvalori di mercato per singolo strumento in portafoglio")
    df_split = df_port_view[["ticker", "nome", "valore_mercato"]].copy()
    df_split["valore_mercato"] = pd.to_numeric(df_split["valore_mercato"], errors="coerce").fillna(0.0)
    df_split = df_split[df_split["valore_mercato"] > 0].sort_values("valore_mercato", ascending=False)
    if not df_split.empty:
        tot_split = df_split["valore_mercato"].sum()
        df_split["peso"] = df_split["valore_mercato"] / tot_split * 100.0
        col_p1, col_p2 = st.columns([1.1, 1], gap="medium")
        with col_p1:
            fig_split = px.pie(
                df_split,
                values="valore_mercato",
                names="ticker",
                hole=0.45,
                color_discrete_sequence=px.colors.qualitative.Prism,
                custom_data=["nome"],
            )
            if is_privacy_mode():
                fig_split.update_traces(
                    texttemplate="%{percent:.1%}",
                    textposition="inside",
                    insidetextorientation="horizontal",
                    hovertemplate="<b>%{label}</b><br>%{customdata[0]}<br>%{percent}<extra></extra>",
                )
            else:
                fig_split.update_traces(
                    texttemplate="%{percent:.1%}",
                    textposition="inside",
                    insidetextorientation="horizontal",
                    hovertemplate="<b>%{label}</b><br>%{customdata[0]}<br>%{value:,.2f} € (%{percent})<extra></extra>",
                )
            fig_split.update_layout(
                **{**PLOTLY_LAYOUT, "margin": dict(l=15, r=15, t=30, b=30)},
                height=360,
                showlegend=True,
                legend=dict(
                    orientation="h",
                    yanchor="top",
                    y=-0.08,
                    xanchor="center",
                    x=0.5,
                    font=dict(size=10.5),
                ),
                uniformtext=dict(minsize=10, mode="hide"),
            )
            style_plotly_figure(fig_split, height=360)
            st.plotly_chart(fig_split, use_container_width=True)
        with col_p2:
            st.dataframe(
                df_split.rename(columns={
                    "ticker": "Ticker",
                    "nome": "Strumento",
                    "valore_mercato": "Valore Mercato",
                    "peso": "Peso %",
                }).style.format({
                    "Valore Mercato": currency_col_formatter(),
                    "Peso %": percentage_col_formatter(precision=2),
                }),
                use_container_width=True,
                hide_index=True,
                height=360,
            )
