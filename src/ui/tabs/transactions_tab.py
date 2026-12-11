"""
Scheda Registro Transazioni.
Consente la ricerca testuale libera su descrizioni e controparti,
l'ispezione tabellare paginata dei movimenti contabili per massimizzare la reattivita dell'interfaccia,
l'espansione su richiesta dello storico completo e l'esportazione in formato CSV.
"""

from datetime import datetime
from typing import Optional
import pandas as pd
import streamlit as st
from src.container import default_container
from src.ui.theme import currency_col_formatter, clean_text_col_formatter


def render_transactions_tab(
    filtered_tx: pd.DataFrame,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    server_side: bool = False,
) -> None:
    col_hdr1, col_hdr2, col_hdr3 = st.columns([2.8, 1.1, 1.1])
    with col_hdr1:
        st.subheader("Registro Completo Transazioni")
    with col_hdr2:
        if st.button("➕ Nuova Transazione", key="btn_add_tx_page", use_container_width=True, type="primary"):
            from src.ui.dialogs.new_transaction_dialog import open_new_transaction_dialog
            open_new_transaction_dialog()
    with col_hdr3:
        open_header_edit = st.button(
            "✏️ Modifica",
            key="btn_edit_tx_page",
            use_container_width=True,
            help="Modifica una transazione passata selezionandola dalla tabella o cercandola nello storico",
        )

    search_query = st.text_input(
        "Cerca per causale, categoria, conto o controparte...",
        placeholder="Digita per filtrare i movimenti...",
        key="tx_tab_search_input",
    )

    if "expand_all_transactions" not in st.session_state:
        st.session_state["expand_all_transactions"] = False
    is_expanded = st.session_state["expand_all_transactions"]

    if "tx_tab_page" not in st.session_state:
        st.session_state["tx_tab_page"] = 1
    filter_sig = f"{start_date}|{end_date}|{search_query.strip()}"
    if st.session_state.get("_tx_tab_filter_sig") != filter_sig:
        st.session_state["_tx_tab_filter_sig"] = filter_sig
        st.session_state["tx_tab_page"] = 1

    page_size = 10
    if server_side:
        current_page = max(1, int(st.session_state["tx_tab_page"]))
        query_limit = None if is_expanded else page_size
        query_offset = 0 if is_expanded else (current_page - 1) * page_size
        rows, tot_movimenti = default_container.tx_repo.search_transactions_paginated(
            query=search_query,
            start_date=start_date,
            end_date=end_date,
            limit=query_limit,
            offset=query_offset,
            order_by="data",
        )
        df_view = pd.DataFrame(rows)
        if not df_view.empty:
            df_view = df_view.rename(columns={
                "conto_nome": "conto",
                "categoria_nome": "categoria",
            })
        df_export = None
    else:
        df_display = filtered_tx.copy()
        if search_query and not df_display.empty:
            df_display = df_display[
                df_display["descrizione"].str.contains(search_query, case=False, na=False) |
                df_display["controparte"].str.contains(search_query, case=False, na=False)
            ]
        tot_movimenti = len(df_display)
        current_page = max(1, int(st.session_state["tx_tab_page"]))
        if not is_expanded and tot_movimenti > page_size:
            start_idx = (current_page - 1) * page_size
            df_view = df_display.iloc[start_idx:start_idx + page_size]
        else:
            df_view = df_display
        df_export = df_display

    if tot_movimenti == 0:
        if open_header_edit:
            from src.ui.dialogs.edit_transaction_dialog import open_edit_transaction_dialog
            open_edit_transaction_dialog()
        st.info("Nessuna transazione risponde ai criteri di ricerca o ai filtri impostati.")
        return

    total_pages = max(1, (tot_movimenti + page_size - 1) // page_size)
    if not is_expanded and tot_movimenti > page_size:
        shown_from = (current_page - 1) * page_size + 1
        shown_to = min(current_page * page_size, tot_movimenti)
        st.caption(
            f"Pagina **{current_page}/{total_pages}** · mostrati movimenti **{shown_from}-{shown_to}** su **{tot_movimenti}** filtrati."
        )
    elif tot_movimenti > page_size:
        st.caption(f"Visualizzazione estesa attiva: tutti i **{tot_movimenti}** movimenti caricati a display.")

    cols_table = ["id", "data", "tipologia", "importo", "categoria", "controparte", "descrizione"]
    df_tbl = df_view[cols_table].copy()
    df_tbl["tipologia"] = df_tbl["tipologia"].astype(str).str.upper()

    table_event = st.dataframe(
        df_tbl.rename(columns={
            "id": "ID",
            "data": "Data",
            "tipologia": "Tipo",
            "importo": "Importo",
            "categoria": "Categoria",
            "controparte": "Controparte",
            "descrizione": "Descrizione",
        }).style.format({
            "Importo": currency_col_formatter(),
            "Categoria": clean_text_col_formatter(),
            "Controparte": clean_text_col_formatter(),
            "Descrizione": clean_text_col_formatter(),
        }),
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="tx_register_table",
    )

    selected_rows = table_event.selection.rows if table_event and hasattr(table_event, "selection") else []
    selected_tx_id = (
        int(df_view.iloc[selected_rows[0]]["id"])
        if selected_rows and 0 <= selected_rows[0] < len(df_view)
        else None
    )

    if open_header_edit:
        from src.ui.dialogs.edit_transaction_dialog import open_edit_transaction_dialog
        open_edit_transaction_dialog(preselected_tx_id=selected_tx_id)

    if selected_tx_id is not None:
        sel_row = df_view.iloc[selected_rows[0]]
        col_sel_info, col_sel_action = st.columns([3.6, 1.4])
        with col_sel_info:
            st.info(
                f"Selezionata transazione **#{selected_tx_id}** del **{sel_row['data']}** "
                f"({str(sel_row['tipologia']).upper()}, {sel_row['descrizione'] or 'senza causale'})"
            )
        with col_sel_action:
            if st.button(
                f"✏️ Modifica #{selected_tx_id}",
                key="btn_edit_selected_tx_inline",
                use_container_width=True,
                type="primary",
            ):
                from src.ui.dialogs.edit_transaction_dialog import open_edit_transaction_dialog
                open_edit_transaction_dialog(preselected_tx_id=selected_tx_id)

    st.markdown("<div style='margin-top: 0.25rem;'></div>", unsafe_allow_html=True)

    # Controlli: Paginazione lato server, Espandi/Riduci storico ed Esportazione CSV
    if not is_expanded and total_pages > 1:
        c_p1, c_p2, c_p3 = st.columns([1, 1.5, 1])
        with c_p1:
            if st.button("◀ Precedente", key="btn_tx_prev_page", disabled=(current_page <= 1), use_container_width=True):
                st.session_state["tx_tab_page"] = max(1, current_page - 1)
                st.rerun()
        with c_p2:
            st.markdown(
                f"<div style='text-align:center; font-size:12.5px; color:#94a3b8; padding-top:6px;'>Pagina <b>{current_page}</b> di <b>{total_pages}</b></div>",
                unsafe_allow_html=True,
            )
        with c_p3:
            if st.button("Successiva ▶", key="btn_tx_next_page", disabled=(current_page >= total_pages), use_container_width=True):
                st.session_state["tx_tab_page"] = min(total_pages, current_page + 1)
                st.rerun()

    col_expand, col_csv = st.columns([1, 1], gap="medium")

    with col_expand:
        if tot_movimenti > page_size:
            if not is_expanded:
                if st.button(
                    f"📂 Espandi Storico Completo ({tot_movimenti} movimenti)",
                    key="btn_expand_tx",
                    use_container_width=True,
                    help="Carica l'intero elenco delle transazioni filtrate a display",
                ):
                    st.session_state["expand_all_transactions"] = True
                    st.rerun()
            else:
                if st.button(
                    "📁 Riduci a 10 per Pagina",
                    key="btn_collapse_tx",
                    use_container_width=True,
                    help="Ripristina la visualizzazione paginata a 10 transazioni",
                ):
                    st.session_state["expand_all_transactions"] = False
                    st.rerun()

    with col_csv:
        if df_export is None:
            all_rows, _ = default_container.tx_repo.search_transactions_paginated(
                query=search_query,
                start_date=start_date,
                end_date=end_date,
                limit=None,
                offset=0,
                order_by="data",
            )
            df_export = pd.DataFrame(all_rows)
        csv_data = df_export.to_csv(index=False).encode("utf-8")
        st.download_button(
            label=f"📥 Scarica CSV Filtrato ({tot_movimenti} righe)",
            data=csv_data,
            file_name=f"finance_tracker_export_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)
