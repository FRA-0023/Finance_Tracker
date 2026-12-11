"""
Tabella delle posizioni di portafoglio con scala di colore divergente sul Total Return.
"""

import pandas as pd
import streamlit as st
from src.ui.theme import currency_col_formatter, percentage_col_formatter, format_currency, is_privacy_mode


def render_positions_table(snap) -> None:
    st.markdown("---")
    st.subheader("📋 Posizioni di Portafoglio Titoli, ETF e PAC")
    st.caption("Dettaglio analitico delle posizioni aperte, prezzi medi di carico e rendimenti complessivi")
    if snap.strumenti_in_portafoglio:
        df_port_view = pd.DataFrame(snap.strumenti_in_portafoglio)

        cols_display = {
            "ticker": "Ticker",
            "nome": "Strumento",
            "quote_possedute": "Quote",
            "pmc": "PMC",
            "capitale_investito_netto": "Investito",
            "prezzo_attuale": "Prezzo",
            "valore_mercato": "Valore Mercato",
            "plusvalenza_euro": "Gain Prezzo",
            "rendimento_pct": "Rendimento",
            "totale_dividendi": "Dividendi",
            "total_return_euro": "Total Return (€)",
            "total_return_pct": "Total Return (%)",
        }
        available_cols = [c for c in cols_display.keys() if c in df_port_view.columns]
        df_table = df_port_view[available_cols].rename(columns=cols_display)

        format_dict = {}
        if "Quote" in df_table.columns:
            format_dict["Quote"] = (lambda _: "••••") if is_privacy_mode() else "{:,.4f}"
        if "PMC" in df_table.columns:
            format_dict["PMC"] = currency_col_formatter()
        if "Investito" in df_table.columns:
            format_dict["Investito"] = currency_col_formatter()
        if "Prezzo" in df_table.columns:
            format_dict["Prezzo"] = currency_col_formatter()
        if "Valore Mercato" in df_table.columns:
            format_dict["Valore Mercato"] = currency_col_formatter()
        if "Gain Prezzo" in df_table.columns:
            format_dict["Gain Prezzo"] = currency_col_formatter(show_sign=True)
        if "Rendimento" in df_table.columns:
            format_dict["Rendimento"] = percentage_col_formatter(show_sign=True, precision=2)
        if "Dividendi" in df_table.columns:
            format_dict["Dividendi"] = currency_col_formatter()
        if "Total Return (€)" in df_table.columns:
            format_dict["Total Return (€)"] = currency_col_formatter(show_sign=True)
        if "Total Return (%)" in df_table.columns:
            format_dict["Total Return (%)"] = percentage_col_formatter(show_sign=True, precision=2)

        styler = df_table.style.format(format_dict)
        if "Total Return (€)" in df_table.columns:
            tr_e = pd.to_numeric(df_table["Total Return (€)"], errors="coerce").fillna(0.0)
            max_e = float(max(abs(tr_e.min()), abs(tr_e.max())))
            max_e = max_e if max_e > 0 else 1.0
            styler = styler.background_gradient(subset=["Total Return (€)"], cmap="RdYlGn", vmin=-max_e, vmax=max_e)

        if "Total Return (%)" in df_table.columns:
            tr_p = pd.to_numeric(df_table["Total Return (%)"], errors="coerce").fillna(0.0)
            max_p = float(max(abs(tr_p.min()), abs(tr_p.max())))
            max_p = max_p if max_p > 0 else 1.0
            styler = styler.background_gradient(subset=["Total Return (%)"], cmap="RdYlGn", vmin=-max_p, vmax=max_p)

        highlight_cols = [c for c in ["Total Return (€)", "Total Return (%)"] if c in df_table.columns]
        if highlight_cols:
            styler = styler.map(lambda _: "font-weight: 700;", subset=highlight_cols)

        st.dataframe(
            styler,
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info(
            "Nessuno strumento finanziario dettagliato censito via file Excel o CSV. "
            f"Il capitale investito calcolato dai flussi di cassa storici ammonta a **{format_currency(snap.investimenti_totali)}**."
        )

    st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)
