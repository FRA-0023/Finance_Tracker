"""
Dialog modale Streamlit per l'aggiornamento e l'allineamento dei saldi puntuali di liquidita.
Consente la modifica deterministica dello stock certificato per singolo rapporto bancario o cassa
senza ricorrere a query SQL manuali da terminale.
Aderisce agli standard di sicurezza ai-security-governance (query parametrizzate, validazione input, zero leakage).
"""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import sqlite3
import streamlit as st

from config import DATABASE_PATH
from src.adapters.outbound.persistence.sqlite_patrimonio_repo import ensure_year_rollover
from src.ui.theme import format_currency


@st.dialog("✏️ Allinea Saldi Disponibilità Liquide")
def open_edit_liquidity_dialog(default_year: int | None = None):
    st.caption("Aggiorna la consistenza patrimoniale certificata di un rapporto bancario o cassa contanti.")

    conn = sqlite3.connect(str(DATABASE_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row

    try:
        # Recupero anni e conti censiti
        rows_anni = conn.execute("SELECT DISTINCT anno FROM saldi_patrimonio_annuali ORDER BY anno DESC;").fetchall()
        anni_list = [int(r["anno"]) for r in rows_anni] or [date.today().year]
        target_y = default_year if (default_year is not None and default_year in anni_list) else anni_list[0]

        anno_selezionato = st.selectbox(
            "Esercizio di Riferimento:",
            anni_list,
            index=anni_list.index(target_y),
        )

        rows_conti = conn.execute(
            """
            SELECT voce, importo, data_rilevazione 
            FROM saldi_patrimonio_annuali 
            WHERE anno = ? AND sezione = 'disponibilita_liquide' 
            ORDER BY importo DESC;
            """,
            (anno_selezionato,),
        ).fetchall()

        conti_esistenti = {r["voce"]: {"importo": float(r["importo"]), "data": r["data_rilevazione"]} for r in rows_conti}
        nomi_opzioni = list(conti_esistenti.keys()) + ["➕ Aggiungi Nuovo Conto / Rapporto"]

        conto_scelto = st.selectbox("Seleziona Conto o Cassa:", nomi_opzioni)

        today_dt = date.today()
        if conto_scelto == "➕ Aggiungi Nuovo Conto / Rapporto":
            nome_voce_input = st.text_input("Denominazione Nuovo Conto/Rapporto:", placeholder="es. Conto Deposito Illimity").strip()
            saldo_default = 0.0
            data_default = today_dt
        else:
            nome_voce_input = conto_scelto
            saldo_default = conti_esistenti[conto_scelto]["importo"]
            prev_date_str = conti_esistenti[conto_scelto].get("data")
            # Imposta la data odierna per l'esercizio corrente
            if anno_selezionato == today_dt.year:
                data_default = today_dt
            else:
                try:
                    data_default = date.fromisoformat(prev_date_str) if prev_date_str else date(anno_selezionato, 12, 31)
                except Exception:
                    data_default = date(anno_selezionato, 12, 31)

            st.info(
                f"Saldo attuale registrato per **{conto_scelto}** ({anno_selezionato}): **{format_currency(saldo_default)}** "
                f"(Ultima rilevazione contabile: {prev_date_str or 'Non specificata'})"
            )

        with st.form("form_update_liquidity_stock"):
            col_amt, col_dt = st.columns([1.2, 1])
            with col_amt:
                nuovo_importo = st.number_input(
                    "Nuovo Saldo Rilevato (€):",
                    value=float(saldo_default),
                    step=50.0,
                    format="%.2f",
                )
            with col_dt:
                nuova_data = st.date_input("Data Rilevazione:", value=data_default)

            submitted = st.form_submit_button("Conferma e Salva Saldo", use_container_width=True, type="primary")

            if submitted:
                voce_finale = nome_voce_input.strip()
                if not voce_finale:
                    st.error("Inserisci una denominazione valida per il conto o rapporto.")
                elif abs(nuovo_importo) > 1_000_000.0:
                    st.error("Importo fuori scala di ragionevolezza patrimoniale.")
                else:
                    try:
                        importo_dec = float(Decimal(str(nuovo_importo)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                        data_iso = nuova_data.strftime("%Y-%m-%d")

                        # Query rigorosamente parametrizzata contro SQL injection
                        with conn:
                            ensure_year_rollover(conn, anno_selezionato)
                            conn.execute(
                                """
                                INSERT INTO saldi_patrimonio_annuali (
                                    anno, sezione, voce, importo, data_rilevazione, source_file
                                )
                                VALUES (?, 'disponibilita_liquide', ?, ?, ?, 'Modifica Manuale Dashboard')
                                ON CONFLICT(anno, sezione, voce) DO UPDATE SET
                                    importo = excluded.importo,
                                    data_rilevazione = excluded.data_rilevazione,
                                    source_file = excluded.source_file;
                                """,
                                (anno_selezionato, voce_finale, importo_dec, data_iso),
                            )

                        st.cache_data.clear()
                        st.success(f"Saldo aggiornato con successo: {voce_finale} = {importo_dec:,.2f} € al {data_iso}")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Errore durante l'aggiornamento: {e}")
    finally:
        conn.close()
