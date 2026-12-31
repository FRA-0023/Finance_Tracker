"""
Importazione dell'estratto titoli del broker (Excel/CSV) e inserimento manuale di singole operazioni.
"""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io

import streamlit as st

from config import DATABASE_PATH
from db import get_connection
from src.container import default_container
from src.core.domain.models import OperazioneInvestimento, TipoOperazioneInvestimento
from src.core.usecases.ingest_broker.file_reader import extract_fineco_movements_from_excel
from src.core.usecases.ingest_broker_csv_usecase import ISIN_TO_TICKER_MAP


def render_import_forms() -> None:
    st.markdown("---")
    st.subheader("📥 Importazione Estratto Titoli & Operazioni (Excel / CSV)")
    with st.expander("Carica file estratto titoli broker o banca (Excel .xlsx/.xls o tracciato CSV)", expanded=False):
        col_up1, col_up2 = st.columns([2, 1])
        with col_up1:
            uploaded_file = st.file_uploader(
                "Seleziona il file Excel (.xlsx, .xls) o CSV",
                type=["xlsx", "xls", "csv"],
                key="broker_csv_uploader",
            )
        with col_up2:
            asset_class_choice = st.selectbox(
                "Asset class predefinita per nuovi strumenti",
                ["ETF", "Azionario", "Crypto", "Obbligazionario", "Materie Prime", "Valute", "Altro"],
                index=0,
            )
        st.caption(
            "Supporta sia l'estratto Dossier Titoli (Excel/CSV) sia l'estratto Conto Corrente Fineco (movements_*.xlsx): "
            "calcola automaticamente acquisti/vendite, valute, dividendi netti con ritenuta, spese di conto e liquidita finale."
        )

        if uploaded_file is not None:
            if uploaded_file.size > 25 * 1024 * 1024:
                st.error("Il file selezionato supera la dimensione massima consentita di 25MB.")
            elif st.button("Elabora e Salva nel Database", type="primary"):
                raw_bytes = uploaded_file.getvalue()
                bytes_data = io.BytesIO(raw_bytes)
                is_fineco_cc = False
                if uploaded_file.name.lower().endswith((".xlsx", ".xls")):
                    is_fineco_cc = extract_fineco_movements_from_excel(io.BytesIO(raw_bytes)) is not None

                if is_fineco_cc:
                    res_cc = default_container.ingest_fineco_movements_usecase.execute(
                        io.BytesIO(raw_bytes),
                        asset_class_default=asset_class_choice,
                    )
                    liq_msg = (
                        f", saldo liquidita aggiornato a {res_cc.saldo_liquidita_aggiornato:,.2f} €"
                        if res_cc.saldo_liquidita_aggiornato is not None
                        else ""
                    )
                    st.success(
                        f"Movimenti Conto Corrente elaborati: {res_cc.operazioni_titoli_inserite} operazioni titoli/valute, "
                        f"{res_cc.dividendi_netti_inseriti} dividendi netti, "
                        f"{res_cc.transazioni_conto_inserite} transazioni di conto, "
                        f"{res_cc.duplicati_scartati} duplicati scartati{liq_msg}."
                    )
                    if res_cc.errori:
                        st.warning(f"Rilevati {len(res_cc.errori)} avvisi:")
                        for err in res_cc.errori[:10]:
                            st.caption(f"• {err}")
                else:
                    res = default_container.ingest_broker_csv_usecase.execute(
                        bytes_data,
                        asset_class_default=asset_class_choice,
                    )
                    st.success(
                        f"Elaborazione completata: {res.operazioni_inserite} nuove operazioni registrate, "
                        f"{res.operazioni_duplicate} duplicate scartate."
                    )
                    if res.errori:
                        st.warning(f"Rilevati {len(res.errori)} record non conformi o scartati:")
                        for err in res.errori[:10]:
                            st.caption(f"• {err}")
                st.cache_data.clear()
                st.rerun()

    with st.expander("➕ Inserimento Manuale Singolo Asset o Operazione", expanded=False):
        with st.form("manual_asset_form"):
            fcol1, fcol2, fcol3 = st.columns(3)
            with fcol1:
                m_ticker = st.text_input("Ticker o ISIN *", placeholder="Es. ENEL, AAPL, USD, EUR/USD").strip().upper()
                m_nome = st.text_input("Nome Strumento (opzionale)", placeholder="Es. Enel S.p.A. o Dollaro USA").strip()
            with fcol2:
                m_asset_class = st.selectbox("Asset Class", ["Azionario", "ETF", "Obbligazionario", "Crypto", "Materie Prime", "Valute", "Altro"])
                m_tipo = st.selectbox("Tipo Operazione", ["acquisto", "vendita", "dividendo"])
            with fcol3:
                m_data = st.date_input("Data Operazione", value=datetime.today())
                m_comm = st.number_input("Commissioni (€)", min_value=0.0, value=0.0, step=0.5)

            fcol4, fcol5 = st.columns(2)
            with fcol4:
                m_quote = st.number_input("Quantità Quote *", min_value=0.0001 if m_tipo != "dividendo" else 0.0, value=1.0, step=1.0, format="%.4f")
            with fcol5:
                m_prezzo = st.number_input("Prezzo Unitario (€) *", min_value=0.01 if m_tipo != "dividendo" else 0.0, value=10.0, step=0.1, format="%.4f")

            m_totale_calc = (m_quote * m_prezzo + m_comm) if m_tipo == "acquisto" else (m_quote * m_prezzo - m_comm if m_tipo == "vendita" else m_quote * m_prezzo)
            st.caption(f"Controvalore teorico calcolato: **{m_totale_calc:,.2f} €**")

            m_submit = st.form_submit_button("Registra Asset e Recupera Quotazione Live", type="primary", use_container_width=True)

            if m_submit:
                if not m_ticker:
                    st.error("Il campo Ticker o ISIN è obbligatorio.")
                else:
                    is_isin_format = len(m_ticker) == 12 and m_ticker[:2].isalpha()
                    isin_val = m_ticker if is_isin_format else None
                    resolved_ticker = ISIN_TO_TICKER_MAP.get(m_ticker, m_ticker) if is_isin_format else m_ticker
                    clean_nome = m_nome or resolved_ticker

                    dt_str = m_data.strftime("%Y-%m-%d")
                    quote_dec = Decimal(str(m_quote)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                    prezzo_dec = Decimal(str(m_prezzo)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                    comm_dec = Decimal(str(m_comm)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    if m_tipo == "acquisto":
                        totale_dec = (quote_dec * prezzo_dec + comm_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    elif m_tipo == "vendita":
                        totale_dec = (quote_dec * prezzo_dec - comm_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    else:
                        totale_dec = (quote_dec * prezzo_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                    s_id = default_container.portfolio_repo.get_or_create_instrument(
                        ticker=resolved_ticker,
                        nome=clean_nome,
                        isin=isin_val,
                        asset_class=m_asset_class,
                    )

                    if m_tipo == "vendita":
                        holdings_qty = default_container.portfolio_repo.get_instrument_holdings(s_id)
                        if quote_dec > holdings_qty:
                            st.error(
                                f"Vendita di {quote_dec} quote non consentita: disponibili solo {holdings_qty} quote in portafoglio."
                            )
                            return

                    dup_op = default_container.portfolio_repo.find_existing_operation(
                        strumento_id=s_id,
                        data=dt_str,
                        tipo_operazione=m_tipo,
                        quote=quote_dec,
                        totale=totale_dec,
                    )
                    if dup_op:
                        st.warning(f"Operazione identica già presente nel database (ID {dup_op}). Inserimento scartato come duplicato.")
                    else:
                        h_pay = f"{dt_str}|{resolved_ticker}|{m_tipo}|{quote_dec:.4f}|{prezzo_dec:.4f}|{totale_dec:.2f}"
                        s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()

                        op_obj = OperazioneInvestimento(
                            id=None,
                            strumento_id=s_id,
                            data=dt_str,
                            tipo_operazione=TipoOperazioneInvestimento(m_tipo),
                            quote=quote_dec,
                            prezzo_unitario=prezzo_dec,
                            commissioni=comm_dec,
                            totale=totale_dec,
                            note="Registrazione manuale dashboard",
                            source_hash=s_hash,
                        )
                        default_container.portfolio_repo.save_operation(op_obj)

                        q_res = default_container.market_price_adapter.fetch_live_quote(resolved_ticker, isin=isin_val)
                        if q_res:
                            live_p, live_curr, live_sym = q_res
                            conn = get_connection(DATABASE_PATH)
                            try:
                                conn.execute(
                                    """
                                    INSERT INTO prezzi_mercato (strumento_id, prezzo_corrente, valuta, data_aggiornamento, fonte)
                                    VALUES (?, ?, ?, datetime('now', 'localtime'), ?)
                                    ON CONFLICT(strumento_id) DO UPDATE SET
                                        prezzo_corrente = excluded.prezzo_corrente,
                                        valuta = excluded.valuta,
                                        data_aggiornamento = excluded.data_aggiornamento,
                                        fonte = excluded.fonte
                                    """,
                                    (s_id, float(live_p), live_curr, f"Yahoo ({live_sym})"),
                                )
                                conn.commit()
                            finally:
                                conn.close()
                            st.success(f"Asset registrato. Quotazione live collegata: {live_p:,.2f} {live_curr} da {live_sym}.")
                        else:
                            st.info("Asset registrato. Quotazione live non disponibile offline al momento.")

                        st.cache_data.clear()
                        st.rerun()
