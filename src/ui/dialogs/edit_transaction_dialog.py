"""
Dialog modale Streamlit per la modifica di transazioni contabili passate.
Consente la ricerca libera sull'intero storico, adatta dinamicamente i campi condizionali
alla tipologia scelta e delega la validazione al caso d'uso UpdateTransactionUseCase.
"""

from datetime import date
from decimal import Decimal
from typing import Dict, Any, List, Optional
import streamlit as st

from src.container import default_container
from src.core.domain.models import TipologiaMovimento
from src.ui.theme import format_currency

TIPOLOGIA_OPTIONS = [
    ("Spesa Ordinaria", TipologiaMovimento.SPESA),
    ("Entrata / Ricavo", TipologiaMovimento.ENTRATA),
    ("Investimento / PAC", TipologiaMovimento.INVESTIMENTO),
    ("Credito verso Terzi (Prestato)", TipologiaMovimento.CREDITO),
    ("Rimborso Credito (Incassato)", TipologiaMovimento.RIMBORSO_CREDITO),
    ("Beneficienza / Donazione", TipologiaMovimento.BENEFICIENZA),
]


def _format_tx_option(row: Dict[str, Any], sort_by: str = "data") -> str:
    target = row.get("categoria_nome") or row.get("controparte") or row.get("conto_nome") or ""
    desc = (row.get("descrizione") or "").strip()
    if len(desc) > 38:
        desc = desc[:35] + "..."
    
    # Allinea l'etichetta visiva al criterio di ordinamento per rendere immediata la sequenza
    if sort_by == "id":
        parts = [
            f"#{row['id']}",
            str(row["data"]),
            str(row["tipologia"]).upper(),
            format_currency(float(row["importo"])),
        ]
    else:
        parts = [
            str(row["data"]),
            f"#{row['id']}",
            str(row["tipologia"]).upper(),
            format_currency(float(row["importo"])),
        ]
    if target:
        parts.append(str(target))
    if desc:
        parts.append(desc)
    return " | ".join(parts)


@st.dialog("✏️ Modifica Transazione Passata", width="medium")
def open_edit_transaction_dialog(preselected_tx_id: Optional[int] = None) -> None:
    st.caption(
        "Cerca un movimento storico per ID, data, causale o controparte e aggiorna i parametri contabili."
    )

    col_search, col_sort = st.columns([2.8, 1.2])
    with col_search:
        search_filter = st.text_input(
            "Cerca nello storico:",
            placeholder="es. #412, 2026-11, supermercato, Rossi...",
            key="edit_tx_modal_search",
        )
    with col_sort:
        sort_mode = st.radio(
            "Ordina per:",
            options=["Data", "ID"],
            horizontal=True,
            key="edit_tx_sort_mode",
            help="Data: cronologico decrescente. ID: ordine di inserimento decrescente.",
        )

    order_field = "id" if sort_mode == "ID" else "data"
    matches: List[Dict[str, Any]] = default_container.tx_repo.search_transactions(
        query=search_filter,
        limit=150,
        order_by=order_field,
    )

    # Garantisce che la riga cliccata dalla tabella sia sempre presente anche se antecedente alle prime 150
    if preselected_tx_id is not None and not search_filter.strip():
        if not any(int(m["id"]) == int(preselected_tx_id) for m in matches):
            exact_rows = default_container.tx_repo.search_transactions(
                query=str(preselected_tx_id),
                limit=1,
                order_by=order_field,
            )
            if exact_rows:
                matches.append(exact_rows[0])

    if not matches:
        st.warning("Nessuna transazione corrisponde ai criteri di ricerca inseriti.")
        return

    # Preserva rigorosamente l'ordinamento decrescente sul criterio selezionato
    if order_field == "id":
        matches.sort(key=lambda m: int(m["id"]), reverse=True)
    else:
        matches.sort(key=lambda m: (str(m["data"]), int(m["id"])), reverse=True)

    option_ids = [int(m["id"]) for m in matches]
    label_by_id = {int(m["id"]): _format_tx_option(m, sort_by=order_field) for m in matches}

    default_idx = 0
    if preselected_tx_id is not None and int(preselected_tx_id) in option_ids:
        default_idx = option_ids.index(int(preselected_tx_id))

    selected_id = st.selectbox(
        "Transazione da modificare:",
        options=option_ids,
        index=default_idx,
        format_func=lambda tid: label_by_id.get(tid, f"#{tid}"),
        key="edit_tx_modal_selected_id",
    )

    tx = default_container.tx_repo.get_by_id(int(selected_id))
    if tx is None:
        st.error(f"Transazione #{selected_id} non trovata.")
        return

    # Include eventuali conti o categorie disattivati in passato ma ancora riferiti dal record storico,
    # evitando errori di indicizzazione sui movimenti di esercizi chiusi.
    accounts = default_container.account_repo.get_all_accounts()
    available_accounts = [a for a in accounts if a.attivo or a.id == tx.conto_id]
    account_id_by_name = {a.nome: a.id for a in available_accounts}
    account_names = list(account_id_by_name.keys())
    current_acc_name = next((a.nome for a in available_accounts if a.id == tx.conto_id), account_names[0])

    categories = default_container.account_repo.get_all_categories()
    available_categories = sorted(
        [c for c in categories if c.attiva or c.id == tx.categoria_id],
        key=lambda c: c.nome.lower(),
    )
    category_id_by_name = {c.nome: c.id for c in available_categories}
    category_names = list(category_id_by_name.keys())
    current_cat_name = next(
        (c.nome for c in available_categories if c.id == tx.categoria_id),
        category_names[0] if category_names else "",
    )

    label_by_tipo = {t: lbl for lbl, t in TIPOLOGIA_OPTIONS}
    tipo_by_label = dict(TIPOLOGIA_OPTIONS)
    tipo_labels = [lbl for lbl, _ in TIPOLOGIA_OPTIONS]
    current_tipo_label = label_by_tipo.get(tx.tipologia, tipo_labels[0])

    # Posizionare la tipologia fuori dal form permette a Streamlit di adattare subito i campi condizionali
    # senza attendere il submit, mentre la chiave legata a tx.id azzera lo stato al cambio transazione.
    selected_tipo_label = st.selectbox(
        "Tipologia Movimento:",
        options=tipo_labels,
        index=tipo_labels.index(current_tipo_label),
        key=f"edit_tx_tipo_{tx.id}",
    )
    selected_tipologia = tipo_by_label[selected_tipo_label]

    try:
        default_date = date.fromisoformat(tx.data)
    except ValueError:
        default_date = date.today()

    with st.form(f"edit_tx_form_{tx.id}"):
        col_d, col_c = st.columns([1, 1])
        with col_d:
            new_date = st.date_input(
                "Data Transazione:",
                value=default_date,
                min_value=date(2000, 1, 1),
                key=f"edit_tx_date_{tx.id}",
            )
        with col_c:
            chosen_account = st.selectbox(
                "Conto Finanziario:",
                options=account_names,
                index=account_names.index(current_acc_name),
                key=f"edit_tx_account_{tx.id}",
            )

        # Il limite inferiore negativo consente di preservare o registrare storni di spesa e disinvestimenti
        new_amount = st.number_input(
            "Importo (€) (segno negativo ammesso per storni e disinvestimenti):",
            min_value=-1000000.0,
            max_value=1000000.0,
            value=float(tx.importo),
            step=1.0,
            format="%.2f",
            key=f"edit_tx_amount_{tx.id}",
        )

        chosen_categoria_id: Optional[int] = None
        new_controparte: Optional[str] = None
        chosen_sorgente_id: Optional[int] = None
        update_income_cls = False

        if selected_tipologia == TipologiaMovimento.SPESA and category_names:
            chosen_cat_name = st.selectbox(
                "Categoria Spesa:",
                options=category_names,
                index=category_names.index(current_cat_name) if current_cat_name in category_names else 0,
                key=f"edit_tx_cat_{tx.id}",
            )
            chosen_categoria_id = category_id_by_name.get(chosen_cat_name)

        elif selected_tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO):
            new_controparte = st.text_input(
                "Controparte (Obbligatoria):",
                value=tx.controparte or "",
                placeholder="es. Mario Rossi",
                key=f"edit_tx_cp_{tx.id}",
            ).strip()

        elif selected_tipologia == TipologiaMovimento.ENTRATA:
            update_income_cls = True
            current_cls = (
                default_container.income_repo.get_classification_by_tx_id(tx.id)
                if tx.id is not None
                else None
            )
            current_sorg_id = current_cls.get("sorgente_id") if current_cls else None
            all_sources = default_container.income_repo.get_all_sources()
            avail_sources = [s for s in all_sources if s.attiva or s.id == current_sorg_id]
            unclassified_label = "Non Classificata"
            source_options = [unclassified_label] + [s.nome for s in avail_sources]
            source_id_map = {s.nome: s.id for s in avail_sources}
            current_sorg_name = next(
                (s.nome for s in avail_sources if s.id == current_sorg_id),
                unclassified_label,
            )
            chosen_sorg_label = st.selectbox(
                "Sorgente Strategica di Entrata:",
                options=source_options,
                index=source_options.index(current_sorg_name),
                key=f"edit_tx_sorg_{tx.id}",
            )
            chosen_sorgente_id = source_id_map.get(chosen_sorg_label)

        new_descrizione = st.text_input(
            "Descrizione / Causale:",
            value=tx.descrizione or "",
            placeholder="es. Spesa settimanale supermercato",
            key=f"edit_tx_desc_{tx.id}",
        ).strip()

        submitted = st.form_submit_button(
            f"Salva Modifiche (#{tx.id})",
            use_container_width=True,
            type="primary",
        )

        if submitted:
            if abs(new_amount) < 0.005:
                st.error("L'importo non puo essere pari a zero.")
            elif selected_tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO) and not new_controparte:
                st.error("Per crediti e rimborsi la controparte e obbligatoria.")
            else:
                try:
                    assert tx.id is not None
                    updated = default_container.update_transaction_usecase.execute(
                        tx_id=tx.id,
                        data=new_date.strftime("%Y-%m-%d"),
                        tipologia=selected_tipologia,
                        importo=Decimal(f"{new_amount:.2f}"),
                        conto_id=account_id_by_name[chosen_account],
                        categoria_id=chosen_categoria_id,
                        controparte=new_controparte,
                        descrizione=new_descrizione,
                        sorgente_id=chosen_sorgente_id,
                        update_income_source=update_income_cls,
                    )
                    st.cache_data.clear()
                    st.success(
                        f"Transazione #{updated.id} aggiornata ({updated.data} | {updated.importo:.2f} € | {updated.tipologia.value.upper()})."
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Errore durante l'aggiornamento: {exc}")
