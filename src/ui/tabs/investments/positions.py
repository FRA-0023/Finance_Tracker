"""
Tabella delle posizioni di portafoglio con scala di colore divergente sul Total Return.
"""

from datetime import date

import pandas as pd
import streamlit as st
from db import get_connection
from src.ui.theme import currency_col_formatter, percentage_col_formatter, format_currency, is_privacy_mode


def _load_fineco_eur_cash(anno: int) -> tuple[str, float] | None:
    """Recupera il saldo della liquidità EUR sul conto Fineco dallo snapshot patrimoniale."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT voce, importo
            FROM saldi_patrimonio_annuali
            WHERE anno <= ? AND sezione = 'disponibilita_liquide' AND voce LIKE 'Fineco%'
            ORDER BY anno DESC, data_rilevazione DESC, id DESC
            LIMIT 1
            """,
            (anno,),
        ).fetchone()
        if not row:
            return None
        return str(row["voce"]), float(row["importo"])
    except Exception:
        return None
    finally:
        conn.close()


def _style_positions_dataframe(df_source: pd.DataFrame, rate_precision: int = 2):
    """Costruisce la tabella formattata con gradiente sul Total Return e precisione configurabile per PMC/Prezzo."""
    cols_display = {
        "ticker": "Ticker",
        "nome": "Strumento",
        "asset_class": "Classe",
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
    available_cols = [c for c in cols_display.keys() if c in df_source.columns]
    df_table = df_source[available_cols].rename(columns=cols_display)

    format_dict = {}
    if "Quote" in df_table.columns:
        format_dict["Quote"] = (lambda _: "••••") if is_privacy_mode() else "{:,.4f}"
    if "PMC" in df_table.columns:
        format_dict["PMC"] = currency_col_formatter(precision=rate_precision)
    if "Investito" in df_table.columns:
        format_dict["Investito"] = currency_col_formatter()
    if "Prezzo" in df_table.columns:
        format_dict["Prezzo"] = currency_col_formatter(precision=rate_precision)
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
    return styler


def render_positions_table(snap) -> None:
    st.markdown("---")
    st.subheader("📋 Posizioni di Portafoglio Titoli, ETF e PAC")
    st.caption("Dettaglio analitico delle posizioni aperte, prezzi medi di carico e rendimenti complessivi")

    hide_mode = is_privacy_mode()
    anno_ref = int(getattr(snap, "anno_riferimento", None) or date.today().year)
    fineco_cash = _load_fineco_eur_cash(anno_ref)
    if fineco_cash is not None:
        voce_fineco, cassa_eur = fineco_cash
        titoli_tot = sum(float(r.get("valore_mercato", 0.0) or 0.0) for r in (snap.strumenti_in_portafoglio or []))
        tot_fineco = titoli_tot + cassa_eur
        c1, c2, c3 = st.columns(3)
        with c1:
            pct_cash = (cassa_eur / tot_fineco * 100.0) if tot_fineco > 0 else 0.0
            st.metric(
                "Cassa EUR",
                format_currency(cassa_eur, hide=hide_mode),
                f"{pct_cash:.1f}% disponibile per PAC" if not hide_mode else "•••• %",
            )
        with c2:
            pct_inv = (titoli_tot / tot_fineco * 100.0) if tot_fineco > 0 else 0.0
            st.metric(
                "Valore Titoli & ETF",
                format_currency(titoli_tot, hide=hide_mode),
                f"{pct_inv:.1f}% investito" if not hide_mode else "•••• %",
            )
        with c3:
            st.metric(
                "Totale Portafoglio Fineco",
                format_currency(tot_fineco, hide=hide_mode),
                help="Somma tra valore di mercato dei titoli e liquidità EUR disponibile sul conto Fineco.",
            )

    if snap.strumenti_in_portafoglio:
        df_port_view = pd.DataFrame(snap.strumenti_in_portafoglio)
        if "quote_possedute" in df_port_view.columns:
            df_port_view = df_port_view[pd.to_numeric(df_port_view["quote_possedute"], errors="coerce").fillna(0.0) > 0]

        if "asset_class" in df_port_view.columns:
            available_classes = sorted(
                {str(c).strip() for c in df_port_view["asset_class"].dropna() if str(c).strip()}
            )
            if len(available_classes) > 1:
                selected_class = st.radio(
                    "Filtra per Asset Class",
                    ["Tutte"] + available_classes,
                    horizontal=True,
                    key="positions_asset_class_filter",
                )
                df_filtered = (
                    df_port_view[df_port_view["asset_class"] == selected_class]
                    if selected_class != "Tutte"
                    else df_port_view
                )
                rate_prec = 4 if selected_class == "Valute" else 2
            else:
                df_filtered = df_port_view
                rate_prec = 4 if available_classes == ["Valute"] else 2
        else:
            df_filtered = df_port_view
            rate_prec = 2

        st.dataframe(
            _style_positions_dataframe(df_filtered, rate_precision=rate_prec),
            use_container_width=True,
            hide_index=True,
        )

        # Vista dedicata alle valute estere acquistate con cambio e PMC in euro a 4 decimali
        if "asset_class" in df_port_view.columns:
            df_fx = df_port_view[df_port_view["asset_class"] == "Valute"]
            if not df_fx.empty:
                st.subheader("💱 Valute Acquistate (Cambio e PMC in €)")
                st.caption("Tasso di cambio corrente e prezzo medio di carico espressi in euro per singola unità di valuta")
                st.dataframe(
                    _style_positions_dataframe(df_fx, rate_precision=4),
                    use_container_width=True,
                    hide_index=True,
                )
    else:
        st.info(
            "Nessuno strumento finanziario dettagliato censito via file Excel o CSV. "
            f"Il capitale investito calcolato dai flussi di cassa storici ammonta a **{format_currency(snap.investimenti_totali)}**."
        )

    st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)
