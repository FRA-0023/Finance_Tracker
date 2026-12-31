"""
Dialog modale Streamlit per creare e gestire le regole di entrate e uscite ricorrenti.
Espone la tipologia fuori dal form per aggiornare dinamicamente categoria spesa o sorgente entrata.
"""

from datetime import date
from decimal import Decimal
import html
import streamlit as st

from src.container import default_container
from src.core.domain.models import (
    FrequenzaRicorrenza,
    StatoRicorrenza,
    TipologiaMovimento,
)
from src.core.usecases.recurring_transactions_usecase import local_today
from src.ui.theme import format_currency, is_privacy_mode


@st.dialog("🔁 Gestione Ricorrenze (Entrate e Spese)", width="medium")
def open_recurring_dialog() -> None:
    tab_new, tab_rules = st.tabs(["➕ Nuova Regola", "📋 Regole Configurate"])
    hide_mode = is_privacy_mode()

    accounts = default_container.account_repo.get_all_accounts()
    active_accounts = [a for a in accounts if a.attivo]
    avail_accounts = active_accounts if active_accounts else accounts
    account_map = {a.nome: a.id for a in avail_accounts}
    account_names = list(account_map.keys())
    all_account_id_to_name = {a.id: a.nome for a in accounts}

    categories = default_container.account_repo.get_all_categories()
    cat_active = sorted([c for c in categories if c.attiva], key=lambda c: c.nome.lower())
    category_map = {c.nome: c.id for c in cat_active}
    category_names = list(category_map.keys())
    all_cat_id_to_name = {c.id: c.nome for c in categories}

    sources = default_container.income_repo.get_all_sources()
    active_sources = [s for s in sources if s.attiva]
    source_map = {s.nome: s.id for s in active_sources}
    all_source_id_to_name = {s.id: s.nome for s in sources}

    freq_options = {
        "Mensile": FrequenzaRicorrenza.MENSILE,
        "Settimanale": FrequenzaRicorrenza.SETTIMANALE,
        "Trimestrale": FrequenzaRicorrenza.TRIMESTRALE,
        "Annuale": FrequenzaRicorrenza.ANNUALE,
    }
    freq_to_label = {v: k for k, v in freq_options.items()}

    with tab_new:
        tipo_label = st.radio(
            "Tipologia Ricorrenza:",
            ["Spesa Ricorrente", "Entrata Ricorrente"],
            horizontal=True,
            key="rec_dlg_tipo",
        )
        selected_tipologia = (
            TipologiaMovimento.SPESA if tipo_label == "Spesa Ricorrente" else TipologiaMovimento.ENTRATA
        )

        with st.form("new_recurring_rule_form"):
            col_n, col_imp = st.columns([1.6, 1.0])
            with col_n:
                nome = st.text_input("Nome / Voce *", placeholder="es. Affitto, Google One, Stipendio").strip()
            with col_imp:
                importo = st.number_input("Importo (€) *", min_value=0.01, max_value=1000000.0, value=10.0, step=1.0, format="%.2f")

            col_acc, col_freq = st.columns([1.2, 1.0])
            with col_acc:
                chosen_account = st.selectbox("Conto *", account_names)
            with col_freq:
                chosen_freq_lbl = st.selectbox("Frequenza *", list(freq_options.keys()), index=0)

            categoria_id = None
            sorgente_id = None
            if selected_tipologia == TipologiaMovimento.SPESA:
                chosen_cat = st.selectbox("Categoria Spesa *", category_names)
                categoria_id = category_map.get(chosen_cat)
            else:
                sorg_opts = ["Non Classificata"] + list(source_map.keys())
                chosen_sorg = st.selectbox("Sorgente Strategica (opzionale)", sorg_opts)
                sorgente_id = source_map.get(chosen_sorg)

            col_start, col_end = st.columns([1, 1])
            with col_start:
                data_inizio = st.date_input("Data Prima Occorrenza *", value=local_today(), min_value=date(2000, 1, 1))
            with col_end:
                has_end = st.checkbox("Imposta data fine", value=False)
                # Dentro st.form la spunta non rilancia il rendering, quindi il campo resta sempre editabile
                data_fine = st.date_input("Data Fine", value=local_today(), min_value=date(2000, 1, 1))

            importo_variabile = st.checkbox(
                "Importo variabile di mese in mese (aggiorna la stima alla conferma)",
                value=False,
            )
            descrizione = st.text_input("Descrizione nel Ledger (opzionale)", placeholder="Se vuota usa il nome regola").strip()

            submitted = st.form_submit_button("Salva Ricorrenza", use_container_width=True, type="primary")
            if submitted:
                if not nome:
                    st.error("Inserisci il nome della ricorrenza.")
                elif selected_tipologia == TipologiaMovimento.SPESA and categoria_id is None:
                    st.error("Seleziona una categoria per la spesa ricorrente.")
                elif has_end and data_fine < data_inizio:
                    st.error("La data di fine non puo precedere la data di inizio.")
                else:
                    try:
                        rule_id = default_container.recurring_usecase.create_rule(
                            nome=nome,
                            tipologia=selected_tipologia,
                            importo=Decimal(f"{importo:.2f}"),
                            conto_id=account_map[chosen_account],
                            categoria_id=categoria_id,
                            sorgente_id=sorgente_id,
                            descrizione=descrizione or nome,
                            frequenza=freq_options[chosen_freq_lbl],
                            data_inizio=data_inizio,
                            data_fine=data_fine if has_end else None,
                            importo_variabile=importo_variabile,
                            generate_immediately=True,
                        )
                        st.cache_data.clear()
                        st.success(f"Ricorrenza #{rule_id} '{nome}' salvata.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Errore salvataggio ricorrenza: {exc}")

    with tab_rules:
        rules = default_container.recurring_usecase.get_all_rules()
        if not rules:
            st.info("Nessuna regola ricorrente configurata.")
            return

        for r in rules:
            badge_color = "#10b981" if r.tipologia == TipologiaMovimento.ENTRATA else "#ef4444"
            stato_color = {
                StatoRicorrenza.ATTIVA: "#10b981",
                StatoRicorrenza.PAUSA: "#f59e0b",
                StatoRicorrenza.TERMINATA: "#71717a",
            }[r.stato]
            c_info, c_act1, c_act2 = st.columns([2.6, 1.0, 1.0])
            with c_info:
                var_tag = " <span style='font-size:10px; color:#f59e0b; font-weight:600;'>(Variabile)</span>" if r.importo_variabile else ""
                st.markdown(
                    f"<div style='padding: 4px 0;'>"
                    f"<span style='font-size:10px; font-weight:700; color:{badge_color}; margin-right:6px;'>{r.tipologia.value.upper()}</span>"
                    f"<b style='color:#f4f4f5;'>{html.escape(r.nome)}</b>{var_tag} · "
                    f"<span style='color:#cbd5e1;'>{format_currency(float(r.importo), hide=hide_mode)}</span> · "
                    f"<span style='font-size:11.5px; color:#94a3b8;'>{r.frequenza.value} | prossima: {r.prossima_data}</span> "
                    f"<span style='font-size:10.5px; font-weight:600; color:{stato_color};'>[{r.stato.value.upper()}]</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with c_act1:
                if r.stato == StatoRicorrenza.ATTIVA and r.id is not None:
                    if st.button("⏸️ Pausa", key=f"rec_pause_{r.id}", use_container_width=True):
                        default_container.recurring_usecase.set_rule_status(r.id, StatoRicorrenza.PAUSA)
                        st.rerun()
                elif r.stato == StatoRicorrenza.PAUSA and r.id is not None:
                    if st.button("▶️ Riprendi", key=f"rec_resume_{r.id}", use_container_width=True):
                        default_container.recurring_usecase.set_rule_status(r.id, StatoRicorrenza.ATTIVA)
                        default_container.recurring_usecase.generate_due_occurrences()
                        st.rerun()
            with c_act2:
                if r.stato != StatoRicorrenza.TERMINATA and r.id is not None:
                    if st.button("🛑 Termina", key=f"rec_term_{r.id}", use_container_width=True):
                        default_container.recurring_usecase.set_rule_status(r.id, StatoRicorrenza.TERMINATA)
                        st.rerun()

            if r.stato != StatoRicorrenza.TERMINATA:
                with st.expander("✏️ Modifica regola", expanded=False):
                    rule_acc_map = dict(account_map)
                    if r.conto_id in all_account_id_to_name and all_account_id_to_name[r.conto_id] not in rule_acc_map:
                        rule_acc_map[all_account_id_to_name[r.conto_id]] = r.conto_id
                    rule_acc_names = list(rule_acc_map.keys())
                    curr_acc_name = all_account_id_to_name.get(r.conto_id)
                    acc_idx = rule_acc_names.index(curr_acc_name) if curr_acc_name in rule_acc_names else 0

                    freq_keys = list(freq_options.keys())
                    curr_freq_lbl = freq_to_label.get(r.frequenza, "Mensile")
                    freq_idx = freq_keys.index(curr_freq_lbl)

                    with st.form(f"edit_recurring_rule_form_{r.id}"):
                        ec1, ec2 = st.columns([1.6, 1.0])
                        with ec1:
                            edit_nome = st.text_input("Nome / Voce *", value=r.nome, key=f"ed_nome_{r.id}").strip()
                        with ec2:
                            edit_importo = st.number_input(
                                "Importo (€) *",
                                min_value=0.01,
                                max_value=1000000.0,
                                value=float(r.importo),
                                step=1.0,
                                format="%.2f",
                                key=f"ed_imp_{r.id}",
                            )

                        ec3, ec4 = st.columns([1.2, 1.0])
                        with ec3:
                            edit_acc_name = st.selectbox("Conto *", rule_acc_names, index=acc_idx, key=f"ed_acc_{r.id}")
                        with ec4:
                            edit_freq_lbl = st.selectbox("Frequenza *", freq_keys, index=freq_idx, key=f"ed_freq_{r.id}")

                        edit_cat_id = None
                        edit_sorg_id = None
                        if r.tipologia == TipologiaMovimento.SPESA:
                            rule_cat_map = dict(category_map)
                            if r.categoria_id in all_cat_id_to_name and all_cat_id_to_name[r.categoria_id] not in rule_cat_map:
                                rule_cat_map[all_cat_id_to_name[r.categoria_id]] = r.categoria_id
                            rule_cat_names = list(rule_cat_map.keys())
                            curr_cat_name = all_cat_id_to_name.get(r.categoria_id) if r.categoria_id is not None else None
                            cat_idx = rule_cat_names.index(curr_cat_name) if curr_cat_name in rule_cat_names else 0
                            edit_cat_name = st.selectbox("Categoria Spesa *", rule_cat_names, index=cat_idx, key=f"ed_cat_{r.id}")
                            edit_cat_id = rule_cat_map.get(edit_cat_name)
                        else:
                            rule_sorg_map = dict(source_map)
                            if r.sorgente_id in all_source_id_to_name and all_source_id_to_name[r.sorgente_id] not in rule_sorg_map:
                                rule_sorg_map[all_source_id_to_name[r.sorgente_id]] = r.sorgente_id
                            sorg_opts = ["Non Classificata"] + list(rule_sorg_map.keys())
                            curr_sorg_name = (
                                all_source_id_to_name.get(r.sorgente_id, "Non Classificata")
                                if r.sorgente_id is not None
                                else "Non Classificata"
                            )
                            sorg_idx = sorg_opts.index(curr_sorg_name) if curr_sorg_name in sorg_opts else 0
                            edit_sorg_name = st.selectbox("Sorgente Strategica (opzionale)", sorg_opts, index=sorg_idx, key=f"ed_sorg_{r.id}")
                            edit_sorg_id = rule_sorg_map.get(edit_sorg_name)

                        ec5, ec6 = st.columns([1, 1])
                        with ec5:
                            edit_next_dt = st.date_input(
                                "Prossima Scadenza *",
                                value=date.fromisoformat(r.prossima_data),
                                min_value=date(2000, 1, 1),
                                key=f"ed_next_{r.id}",
                            )
                        with ec6:
                            edit_has_end = st.checkbox("Imposta data fine", value=bool(r.data_fine), key=f"ed_has_end_{r.id}")
                            edit_end_dt = st.date_input(
                                "Data Fine",
                                value=date.fromisoformat(r.data_fine) if r.data_fine else local_today(),
                                min_value=date(2000, 1, 1),
                                key=f"ed_end_{r.id}",
                            )

                        edit_variabile = st.checkbox(
                            "Importo variabile di mese in mese",
                            value=r.importo_variabile,
                            key=f"ed_var_{r.id}",
                        )
                        edit_desc = st.text_input(
                            "Descrizione nel Ledger (opzionale)",
                            value=r.descrizione,
                            key=f"ed_desc_{r.id}",
                        ).strip()

                        if st.form_submit_button("💾 Salva Modifiche", use_container_width=True, type="primary"):
                            if not edit_nome:
                                st.error("Inserisci il nome della ricorrenza.")
                            elif r.tipologia == TipologiaMovimento.SPESA and edit_cat_id is None:
                                st.error("Seleziona una categoria per la spesa ricorrente.")
                            elif edit_has_end and edit_end_dt < date.fromisoformat(r.data_inizio):
                                st.error(f"La data di fine non puo precedere la data di inizio ({r.data_inizio}).")
                            else:
                                try:
                                    assert r.id is not None
                                    default_container.recurring_usecase.update_rule(
                                        rule_id=r.id,
                                        nome=edit_nome,
                                        importo=Decimal(f"{edit_importo:.2f}"),
                                        conto_id=rule_acc_map[edit_acc_name],
                                        categoria_id=edit_cat_id,
                                        sorgente_id=edit_sorg_id,
                                        descrizione=edit_desc or edit_nome,
                                        frequenza=freq_options[edit_freq_lbl],
                                        prossima_data=edit_next_dt,
                                        data_fine=edit_end_dt if edit_has_end else None,
                                        importo_variabile=edit_variabile,
                                        generate_immediately=True,
                                    )
                                    st.cache_data.clear()
                                    st.success(f"Regola '{edit_nome}' aggiornata.")
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Errore aggiornamento regola: {exc}")
