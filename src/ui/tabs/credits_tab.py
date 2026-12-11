"""
Scheda Partite Crediti.
Monitora le partite creditorie aperte verso terzi, i rimborsi storici incassati,
la posizione netta per controparte con filtro analitico per persona e storico movimenti.
"""

from typing import Optional
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.ui.theme import (
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    currency_col_formatter,
    clean_text_col_formatter,
    format_currency,
    format_percentage,
    is_privacy_mode,
    style_plotly_figure,
)


def render_credits_tab(
    df_cred: pd.DataFrame,
    df_tx: Optional[pd.DataFrame] = None,
) -> None:
    # Esclusione sistematica delle partite domestiche o riporti pregressi non pertinenti
    df_c = df_cred.copy()
    if not df_c.empty:
        df_c = df_c[
            ~df_c["controparte"].isin(["Riporto Crediti Pregressi (2022)", "Familiare"])
        ].copy()

    if df_c.empty:
        st.info("Nessuna partita di credito attiva registrata a sistema.")
        return

    hide_val = is_privacy_mode()

    tot_erogato = float(df_c["importo_erogato"].sum())
    tot_rimborsato = float(df_c["totale_rimborsato"].sum())
    tot_residuo = float(df_c["debito_residuo"].sum())
    tasso_rientro_globale = (tot_rimborsato / tot_erogato * 100.0) if tot_erogato > 0 else 100.0

    st.subheader("Monitoraggio Partite di Credito Verso Terzi")
    st.caption("Quadro consolidato delle erogazioni verso terzi, dei rientri storici e delle posizioni aperte")

    # Banner KPI di Sintesi Globale (4 cards armoniche)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric(
            "Totale Erogato",
            format_currency(tot_erogato, hide=hide_val),
            help="Somma complessiva di tutti i prestiti storici concessi verso terzi.",
        )
    with k2:
        st.metric(
            "Rimborsi Incassati",
            format_currency(tot_rimborsato, hide=hide_val),
            f"{tasso_rientro_globale:.1f}% rientrato",
            help="Totale dei rimborsi effettivi ricevuti a fronte dei prestiti concessi.",
        )
    with k3:
        st.metric(
            "Residuo da Riscuotere",
            format_currency(tot_residuo, hide=hide_val),
            delta="Credito attivo" if tot_residuo > 0 else "Nessuna pendenza",
            delta_color="inverse" if tot_residuo > 0 else "normal",
            help="Capitale residuo ancora da riscuotere dalle controparti.",
        )
    with k4:
        st.metric(
            "Tasso di Rientro",
            format_percentage(tasso_rientro_globale, hide=hide_val),
            help="Percentuale di capitale recuperato rispetto al totale erogato.",
        )

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

    # Aggregazione per Controparte
    cred_summary = (
        df_c.groupby("controparte")
        .agg(
            erogato=("importo_erogato", "sum"),
            rimborsato=("totale_rimborsato", "sum"),
            residuo=("debito_residuo", "sum"),
            n_partite=("credito_id", "count"),
        )
        .reset_index()
        .sort_values(by="residuo", ascending=False)
    )
    cred_summary["rientro_pct"] = (
        cred_summary["rimborsato"] / cred_summary["erogato"] * 100.0
    ).fillna(0.0)

    col_cr1, col_cr2 = st.columns([1.1, 0.9], gap="large")

    with col_cr1:
        st.markdown("**Composizione Partite per Persona (Rimborsato vs Residuo)**")
        df_chart = cred_summary.sort_values(by="erogato", ascending=True)

        fig_cred_bar = go.Figure()
        fig_cred_bar.add_trace(
            go.Bar(
                y=df_chart["controparte"],
                x=df_chart["rimborsato"],
                name="Rimborsato",
                orientation="h",
                marker_color=COLOR_SUCCESS,
                hovertemplate="<b>%{y}</b><br>Rimborsato: %{x:,.2f} €<extra></extra>" if not hide_val else "<b>%{y}</b>: •••• €<extra></extra>",
            )
        )
        fig_cred_bar.add_trace(
            go.Bar(
                y=df_chart["controparte"],
                x=df_chart["residuo"],
                name="Residuo Aperto",
                orientation="h",
                marker_color=COLOR_WARNING,
                hovertemplate="<b>%{y}</b><br>Residuo: %{x:,.2f} €<extra></extra>" if not hide_val else "<b>%{y}</b>: •••• €<extra></extra>",
            )
        )
        fig_cred_bar.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=90, r=20, t=30, b=30)},
            barmode="stack",
            height=340,
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(size=10.5)),
            xaxis=dict(
                gridcolor=GRID_COLOR,
                zerolinecolor=GRID_COLOR,
                showticklabels=not hide_val,
                title="Importo (€)" if not hide_val else "",
            ),
            yaxis=dict(gridcolor=GRID_COLOR),
        )
        style_plotly_figure(fig_cred_bar, height=340)
        st.plotly_chart(fig_cred_bar, use_container_width=True)

    with col_cr2:
        st.markdown("**Graduatoria Esposizione Debitori (Saldo Residuo)**")
        df_open_debtors = cred_summary[cred_summary["residuo"] > 0.01].sort_values(by="residuo", ascending=True)
        if not df_open_debtors.empty:
            fig_open = px.bar(
                df_open_debtors,
                x="residuo",
                y="controparte",
                orientation="h",
                text=df_open_debtors["residuo"].apply(lambda v: format_currency(v, hide=hide_val)),
                color="residuo",
                color_continuous_scale="Reds",
            )
            fig_open.update_traces(
                textposition="auto",
                hovertemplate="<b>%{y}</b><br>Debito Residuo: " + ("•••• €" if hide_val else "%{x:,.2f} €") + "<extra></extra>",
            )
            fig_open.update_layout(
                **{**PLOTLY_LAYOUT, "margin": dict(l=90, r=20, t=30, b=30)},
                height=340,
                coloraxis_showscale=False,
                xaxis=dict(
                    gridcolor=GRID_COLOR,
                    zerolinecolor=GRID_COLOR,
                    showticklabels=not hide_val,
                    title="Residuo Aperto (€)" if not hide_val else "",
                ),
                yaxis=dict(gridcolor=GRID_COLOR, title=""),
                uniformtext=dict(minsize=9, mode="hide"),
            )
            style_plotly_figure(fig_open, height=340)
            st.plotly_chart(fig_open, use_container_width=True)
        else:
            st.success("Tutte le partite di credito risultano integralmente rimborsate.")

    st.markdown("---")

    # Sezione Dettaglio Analitico con Filtro Granulare per Persona
    st.subheader("🔍 Dettaglio Singoli Prestiti & Cronologia Movimenti")
    st.caption("Seleziona una persona specifica per visualizzare la scheda analitica, il grafico istantaneo e la cronologia contabile")

    open_debtors = list(cred_summary[cred_summary["residuo"] > 0.01]["controparte"])
    other_debtors = [p for p in cred_summary["controparte"] if p not in open_debtors]

    col_filter_mode, col_sel_p = st.columns([1.5, 2.5])
    with col_filter_mode:
        filtro_vista = st.radio(
            "Filtro Controparti:",
            ["Solo con debito aperto", "Tutti i debitori storici"],
            horizontal=True,
            key="credits_view_filter_mode",
        )

    opzioni_persone = open_debtors if filtro_vista == "Solo con debito aperto" else (open_debtors + other_debtors)
    if not opzioni_persone:
        opzioni_persone = open_debtors + other_debtors

    with col_sel_p:
        persona_sel = st.selectbox(
            "Seleziona Soggetto da Ispezionare:",
            opzioni_persone,
            key="credits_person_select",
        )

    if persona_sel:
        df_p_cred = df_c[df_c["controparte"] == persona_sel].sort_values(
            by="data_erogazione", ascending=False
        )

        p_erogato = float(df_p_cred["importo_erogato"].sum())
        p_rimborsato = float(df_p_cred["totale_rimborsato"].sum())
        p_residuo = float(df_p_cred["debito_residuo"].sum())
        p_rientro = (p_rimborsato / p_erogato * 100.0) if p_erogato > 0 else 100.0

        # KPI specifici per la persona selezionata
        kp1, kp2, kp3, kp4 = st.columns(4)
        with kp1:
            st.metric("Totale Prestato", format_currency(p_erogato, hide=hide_val))
        with kp2:
            st.metric(
                "Totale Rimborsato",
                format_currency(p_rimborsato, hide=hide_val),
                f"{p_rientro:.1f}% estinto",
            )
        with kp3:
            st.metric(
                "Residuo da Incassare",
                format_currency(p_residuo, hide=hide_val),
                delta="Partita aperta" if p_residuo > 0 else "Conto pareggiato",
                delta_color="inverse" if p_residuo > 0 else "normal",
            )
        with kp4:
            st.metric(
                "Tasso di Rientro",
                f"{p_rientro:.1f}%" if not hide_val else "••••%",
            )

        st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

        col_g_p, col_t_p = st.columns([1, 1], gap="large")

        with col_g_p:
            st.markdown(f"**Stato Partita: {persona_sel}**")
            fig_p = go.Figure()
            fig_p.add_trace(
                go.Bar(
                    x=["Erogato", "Rimborsato", "Residuo"],
                    y=[p_erogato, p_rimborsato, p_residuo],
                    marker_color=[COLOR_PRIMARY, COLOR_SUCCESS, COLOR_WARNING if p_residuo > 0 else COLOR_SUCCESS],
                    text=[
                        format_currency(p_erogato, hide=hide_val),
                        format_currency(p_rimborsato, hide=hide_val),
                        format_currency(p_residuo, hide=hide_val),
                    ],
                    textposition="auto",
                    hovertemplate="<b>%{x}</b>: %{y:,.2f} €<extra></extra>" if not hide_val else "<b>%{x}</b>: •••• €<extra></extra>",
                )
            )
            fig_p.update_layout(
                **PLOTLY_LAYOUT,
                height=260,
                xaxis=dict(gridcolor=GRID_COLOR),
                yaxis=dict(gridcolor=GRID_COLOR, showticklabels=not hide_val),
            )
            style_plotly_figure(fig_p)
        st.plotly_chart(fig_p, use_container_width=True)

        with col_t_p:
            st.markdown(f"**Singole Voci di Credito ({len(df_p_cred)} registrate)**")
            df_p_display = df_p_cred[[
                "data_erogazione", "descrizione", "importo_erogato", "totale_rimborsato", "debito_residuo", "stato_credito"
            ]].rename(columns={
                "data_erogazione": "Data",
                "descrizione": "Causale / Oggetto",
                "importo_erogato": "Erogato",
                "totale_rimborsato": "Rimborsato",
                "debito_residuo": "Residuo",
                "stato_credito": "Stato",
            }).copy()
            for col in ["Causale / Oggetto", "Stato"]:
                df_p_display[col] = df_p_display[col].apply(clean_text_col_formatter())

            st.dataframe(
                df_p_display.style.format({
                    "Erogato": currency_col_formatter(),
                    "Rimborsato": currency_col_formatter(),
                    "Residuo": currency_col_formatter(),
                }),
                use_container_width=True,
                hide_index=True,
                height=260,
            )

        # Storico completo di tutti i movimenti contabili della persona
        if df_tx is not None and not df_tx.empty:
            df_tx_clean = df_tx[
                ~df_tx["controparte"].isin(["Riporto Crediti Pregressi (2022)", "Familiare"])
            ]
            df_tx_persona = df_tx_clean[
                (df_tx_clean["controparte"] == persona_sel)
                & (df_tx_clean["tipologia"].isin(["credito", "rimborso_credito"]))
            ].sort_values(by="data", ascending=False).copy()

            if not df_tx_persona.empty:
                st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
                st.markdown(f"**Cronologia Movimenti Contabili ({persona_sel})**")

                df_tx_persona_view = df_tx_persona[[
                    "data", "tipologia", "descrizione", "importo", "conto"
                ]].rename(columns={
                    "data": "Data Movimento",
                    "tipologia": "Tipo Flusso",
                    "descrizione": "Descrizione",
                    "importo": "Importo",
                    "conto": "Conto Utilizzato",
                }).copy()
                for col in ["Tipo Flusso", "Descrizione", "Conto Utilizzato"]:
                    df_tx_persona_view[col] = df_tx_persona_view[col].apply(clean_text_col_formatter())

                st.dataframe(
                    df_tx_persona_view.style.format({
                        "Importo": currency_col_formatter(),
                    }),
                    use_container_width=True,
                    hide_index=True,
                )

    # Archivio storico completo facoltativo in expander
    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
    with st.expander("📁 Visualizza Archivio Storico Completo (Tutte le Posizioni)", expanded=False):
        df_all_display = df_c[[
            "data_erogazione", "controparte", "descrizione", "importo_erogato",
            "totale_rimborsato", "debito_residuo", "stato_credito", "ultima_data_rimborso"
        ]].rename(columns={
            "data_erogazione": "Data Erogazione",
            "controparte": "Persona",
            "descrizione": "Causale",
            "importo_erogato": "Importo Concesso",
            "totale_rimborsato": "Totale Rientrato",
            "debito_residuo": "Residuo Aperto",
            "stato_credito": "Stato",
            "ultima_data_rimborso": "Ultimo Rimborso",
        }).copy()
        for col in ["Persona", "Causale", "Stato", "Ultimo Rimborso"]:
            df_all_display[col] = df_all_display[col].apply(clean_text_col_formatter())

        st.dataframe(
            df_all_display.style.format({
                "Importo Concesso": currency_col_formatter(),
                "Totale Rientrato": currency_col_formatter(),
                "Residuo Aperto": currency_col_formatter(),
            }),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)
