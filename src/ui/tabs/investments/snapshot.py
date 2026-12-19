"""
Vista Snapshot: KPI patrimoniali, ripartizione del patrimonio netto e performance complessiva del portafoglio.
"""

import pandas as pd
import plotly.express as px
import streamlit as st

from src.container import default_container
from src.ui.theme import (
    COLOR_PRIMARY,
    COLOR_WARNING,
    COLOR_PURPLE,
    COLOR_SUCCESS,
    PLOTLY_LAYOUT,
    format_currency,
    is_privacy_mode,
    style_plotly_figure,
)


def render_snapshot_overview(snap) -> None:
    st.caption(f"Fotografia patrimoniale consolidata alla chiusura dell'esercizio ({snap.anno_riferimento})")
    hide_mode = is_privacy_mode()
    has_debts = snap.debiti_passivi_residui > 0

    if has_debts:
        cp1, cp2, cp3, cp4, cp5, cp6 = st.columns(6)
        with cp1:
            st.metric(
                "Patrimonio Netto",
                format_currency(snap.patrimonio_netto_totale, hide=hide_mode),
                help="Attivo Lordo (Liquidità + Titoli + Beni + Crediti) dedotte le passività.",
            )
        with cp2:
            st.metric(
                "Liquidità Conti ↗",
                format_currency(snap.liquidita_attuale, hide=hide_mode),
                f"{snap.incidenza_liquidita_pct:.1f}% cassa" if not hide_mode else "•••• %",
                help="Clicca per aprire la gestione Liquidità in Panoramica",
            )
        with cp3:
            st.metric(
                "Portafoglio Titoli",
                format_currency(snap.investimenti_totali, hide=hide_mode),
                f"{snap.incidenza_investimenti_pct:.1f}% titoli" if not hide_mode else "•••• %",
            )
        with cp4:
            st.metric(
                "Beni Materiali",
                format_currency(snap.investimenti_materiali, hide=hide_mode),
                f"{snap.incidenza_materiali_pct:.1f}% beni" if not hide_mode else "•••• %",
            )
        with cp5:
            st.metric(
                "Crediti Terzi ↗",
                format_currency(snap.crediti_attivi_residui, hide=hide_mode),
                help="Clicca per aprire il monitoraggio del partitario Crediti",
            )
        with cp6:
            st.metric(
                "Debiti / Prestiti ↗",
                format_currency(snap.debiti_passivi_residui, hide=hide_mode),
                delta=f"-{format_currency(snap.debiti_passivi_residui, hide=hide_mode)}",
                delta_color="inverse",
                help="Clicca per aprire l'analisi di Solvibilità & Debiti nella scheda Modelli",
            )
    else:
        cp1, cp2, cp3, cp4, cp5 = st.columns(5)
        with cp1:
            st.metric("Patrimonio Netto", format_currency(snap.patrimonio_netto_totale, hide=hide_mode))
        with cp2:
            st.metric("Liquidità Conti", format_currency(snap.liquidita_attuale, hide=hide_mode), f"{snap.incidenza_liquidita_pct:.1f}%" if not hide_mode else "•••• %")
        with cp3:
            st.metric("Portafoglio Titoli", format_currency(snap.investimenti_totali, hide=hide_mode), f"{snap.incidenza_investimenti_pct:.1f}%" if not hide_mode else "•••• %")
        with cp4:
            st.metric("Beni Materiali", format_currency(snap.investimenti_materiali, hide=hide_mode), f"{snap.incidenza_materiali_pct:.1f}%" if not hide_mode else "•••• %")
        with cp5:
            st.metric("Crediti Residui", format_currency(snap.crediti_attivi_residui, hide=hide_mode), f"{snap.incidenza_crediti_pct:.1f}%" if not hide_mode else "•••• %")

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

    col_pie, col_summary = st.columns([1, 1], gap="medium")
    with col_pie:
        st.subheader("Ripartizione Patrimonio Netto")
        st.caption("Incidenza percentuale delle classi di attivo sul capitale netto")
        df_alloc = pd.DataFrame([
            {"Componente": "Liquidità", "Importo": float(snap.liquidita_attuale)},
            {"Componente": "Portafoglio Finanziario", "Importo": float(snap.investimenti_totali)},
            {"Componente": "Beni Materiali", "Importo": float(snap.investimenti_materiali)},
            {"Componente": "Crediti da Riscuotere", "Importo": float(snap.crediti_attivi_residui)},
        ])
        df_alloc_pie = df_alloc[df_alloc["Importo"] > 0]
        fig_alloc = px.pie(
            df_alloc_pie,
            values="Importo",
            names="Componente",
            hole=0.45,
            color="Componente",
            color_discrete_map={
                "Liquidità": COLOR_PRIMARY,
                "Portafoglio Finanziario": COLOR_PURPLE,
                "Beni Materiali": COLOR_SUCCESS,
                "Crediti da Riscuotere": COLOR_WARNING,
            },
        )
        if hide_mode:
            fig_alloc.update_traces(
                texttemplate="<b>%{label}</b><br>%{percent}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b>: %{percent}<extra></extra>",
            )
        else:
            fig_alloc.update_traces(
                texttemplate="<b>%{label}</b><br>%{value:,.0f} € (%{percent})",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b>: %{value:,.2f} € (%{percent})<extra></extra>",
            )
        fig_alloc.update_layout(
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
            uniformtext=dict(minsize=9, mode="hide"),
        )
        style_plotly_figure(fig_alloc)
        st.plotly_chart(fig_alloc, use_container_width=True)

    with col_summary:
        st.subheader("Performance Complessiva Portafoglio")
        st.caption("Metriche aggregate di rendimento, capital gain e dividendi")
        costo_val = float(snap.investimenti_costo or snap.investimenti_totali)
        mercato_val = float(snap.investimenti_valore_mercato or snap.investimenti_totali)
        plusvalenza_val = float(snap.plusvalenza_investimenti or 0.0)
        rend_pct_val = float(snap.rendimento_investimenti_pct or 0.0)
        dividendi_val = float(snap.dividendi_totali or 0.0)
        total_return_val = float(snap.total_return_investimenti or 0.0)
        total_return_pct_val = float(snap.total_return_investimenti_pct or 0.0)

        c_inv1, c_inv2 = st.columns(2)
        with c_inv1:
            st.metric("Capitale Investito", format_currency(costo_val, hide=hide_mode))
        with c_inv2:
            st.metric(
                "Valore di Mercato",
                format_currency(mercato_val, hide=hide_mode),
                delta=f"{plusvalenza_val:+,.2f} € ({rend_pct_val:+.2f}%)" if not hide_mode else "••••",
                delta_color="normal" if plusvalenza_val >= 0 else "inverse",
            )

        c_div1, c_div2 = st.columns(2)
        with c_div1:
            st.metric("Dividendi Incassati", format_currency(dividendi_val, hide=hide_mode))
        with c_div2:
            st.metric(
                "Total Return (con Cedole)",
                format_currency(total_return_val, hide=hide_mode, show_sign=True),
                delta=f"{total_return_pct_val:+.2f}%" if not hide_mode else "••••",
                delta_color="normal" if total_return_val >= 0 else "inverse",
            )

        cache_stat = default_container.market_price_adapter.get_cache_status(max_age_hours=4.0)
        last_upd_str = cache_stat["newest_update"].strftime("%d/%m/%Y %H:%M") if cache_stat.get("newest_update") else "Non disponibile"

        st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
        col_btn_sync, col_info_sync = st.columns([1.5, 2.5])
        with col_btn_sync:
            if st.button("🔄 Aggiorna Prezzi Live", use_container_width=True, help="Forza il download immediato delle quotazioni aggiornate via API"):
                with st.spinner("Interrogazione mercati finanziari in corso..."):
                    res_sync = default_container.market_price_adapter.update_portfolio_prices(force=True)
                    st.cache_data.clear()
                    aggiornati = [k for k, v in (res_sync or {}).items() if v.get("status") == "aggiornato"]
                    if aggiornati:
                        st.rerun()
                    else:
                        st.warning("Nessuna quotazione aggiornata da Yahoo Finance. Verifica la connessione o i ticker configurati.")
        with col_info_sync:
            st.caption(f"Ultimo aggiornamento prezzi: **{last_upd_str}** | Cache automatica (4 ore).")

        st.caption("Quotazioni collegate da Yahoo Finance. Il Total Return include capital gain e flussi di dividendi/cedole.")
