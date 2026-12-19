"""
Dialog modale Streamlit per l'inserimento di nuove transazioni contabili.
Esegue la compilazione guidata deterministica con selezione del conto reale,
validazione dei vincoli relazionali e allineamento automatico dei saldi di cassa.
"""

from datetime import date
from decimal import Decimal
import hashlib
from typing import Optional
import streamlit as st

from src.container import default_container
from src.core.domain.models import Transazione, TipologiaMovimento


@st.dialog("➕ Inserisci Nuova Transazione", width="medium")
def open_new_transaction_dialog(default_tipologia: Optional[TipologiaMovimento] = None):
    accounts = default_container.account_repo.get_all_accounts()
    active_accounts = [a for a in accounts if a.attivo]
    account_names = [a.nome for a in active_accounts] if active_accounts else ["Conto Principale"]
    account_map = {a.nome: a.id for a in accounts}

    categories = default_container.account_repo.get_all_categories()
    cat_active = [c for c in categories if c.attiva]
    category_map = {c.nome: c.id for c in cat_active}
    category_names = sorted(list(category_map.keys()))

    income_sources = default_container.income_repo.get_all_sources()
    active_sources = [s for s in income_sources if s.attiva]
    source_map = {s.nome: s.id for s in active_sources}
    source_options = ["Non Classificata"] + list(source_map.keys())

    # Mantenere la tipologia fuori dal form permette il ri-rendering immediato di categoria/controparte/sorgente
    tipologia_options = [
        ("Spesa Ordinaria", TipologiaMovimento.SPESA),
        ("Entrata / Ricavo", TipologiaMovimento.ENTRATA),
        ("Investimento / PAC", TipologiaMovimento.INVESTIMENTO),
        ("Credito verso Terzi (Prestato)", TipologiaMovimento.CREDITO),
        ("Rimborso Credito (Incassato)", TipologiaMovimento.RIMBORSO_CREDITO),
        ("Beneficienza / Donazione", TipologiaMovimento.BENEFICIENZA),
    ]
    tipologia_labels = [label for label, _ in tipologia_options]
    default_idx = 0
    if default_tipologia is not None:
        for idx, (_, tipo) in enumerate(tipologia_options):
            if tipo == default_tipologia:
                default_idx = idx
                break

    select_key = f"new_tx_tipologia_select_{default_tipologia.value if default_tipologia else 'default'}"
    selected_label = st.selectbox(
        "Tipologia Movimento",
        tipologia_labels,
        index=default_idx,
        key=select_key,
    )
    selected_tipologia = dict(tipologia_options)[selected_label]

    with st.form("guided_entry_modal_form"):
        col_d, col_a = st.columns([1, 1])
        with col_d:
            tx_date = st.date_input("Data Transazione", value=date.today())
        with col_a:
            amount = st.number_input("Importo (€)", min_value=0.01, max_value=1000000.0, step=1.0, format="%.2f")

        chosen_account = st.selectbox("Conto di Addebito / Accredito", account_names)
        conto_id = account_map.get(chosen_account, 1)

        categoria_id = None
        sorgente_id = None
        if selected_tipologia == TipologiaMovimento.SPESA:
            chosen_cat = st.selectbox("Categoria Spesa", category_names)
            categoria_id = category_map.get(chosen_cat)
        elif selected_tipologia == TipologiaMovimento.ENTRATA:
            chosen_source = st.selectbox("Sorgente Strategica di Entrata (opzionale)", source_options)
            sorgente_id = source_map.get(chosen_source)

        controparte = None
        if selected_tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO):
            controparte = st.text_input("Controparte (Obbligatoria)", placeholder="es. Mario Rossi").strip()

        descrizione = st.text_input("Descrizione / Causale", placeholder="es. Spesa settimanale supermercato").strip()

        submitted_guided = st.form_submit_button("Salva nel Database", use_container_width=True, type="primary")

        if submitted_guided:
            if selected_tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO) and not controparte:
                st.error("Per la tipologia selezionata la controparte è obbligatoria.")
            elif selected_tipologia == TipologiaMovimento.SPESA and not categoria_id:
                st.error("Per le spese ordinarie la categoria è obbligatoria.")
            elif amount <= 0:
                st.error("L'importo deve essere positivo.")
            else:
                try:
                    date_str = tx_date.strftime("%Y-%m-%d")
                    importo_dec = Decimal(str(amount)).quantize(Decimal("0.01"))
                    source_hash = hashlib.sha256(
                        f"{date_str}|{selected_tipologia.value}|{importo_dec:.2f}|{conto_id}|{categoria_id}|{controparte}|{descrizione}".encode()
                    ).hexdigest()

                    tx_new = Transazione(
                        id=None,
                        data=date_str,
                        tipologia=selected_tipologia,
                        importo=importo_dec,
                        conto_id=conto_id,
                        categoria_id=categoria_id,
                        controparte=controparte,
                        descrizione=descrizione,
                        source_hash=source_hash,
                    )
                    new_id = default_container.tx_repo.add(tx_new)
                    if selected_tipologia == TipologiaMovimento.ENTRATA and sorgente_id is not None:
                        default_container.income_repo.classify_transaction(new_id, sorgente_id)
                    st.cache_data.clear()
                    st.success(f"Transazione salvata con successo (ID #{new_id}) su {chosen_account}!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore durante il salvataggio: {e}")
