"""
Scheda Spese & Categorie.
Visualizza la ripartizione percentuale delle uscite per categoria,
la graduatoria delle voci di costo, il prospetto tabellare sintetico,
l'esplorazione di dettaglio per singola voce e il monitoraggio di contratti, micro-uscite e scostamenti.
"""

from typing import Optional
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from src.container import default_container
from src.ui.theme import (
    BG_CARD,
    BORDER_COLOR,
    COLOR_PRIMARY,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_SUBTLE,
    currency_col_formatter,
    percentage_col_formatter,
    clean_text_col_formatter,
    format_currency,
    format_percentage,
    is_privacy_mode,
    style_plotly_figure,
)


def render_expenses_tab(
    filtered_tx: pd.DataFrame,
    titolo_tempo: str = "Tutto lo Storico",
    tipo_filtro_tempo: str = "Tutto lo Storico",
    anno_filtro_singolo: Optional[str] = None,
    mese_filtro_singolo: Optional[str] = None,
    df_tx_all: Optional[pd.DataFrame] = None,
) -> None:
    """
    Punto di ingresso della scheda Spese.
    Espone due sotto-schede: Ripartizione per Categoria e Monitoraggio Flussi & Contratti.
    """
    df_spese_all = filtered_tx[filtered_tx["tipologia"] == "spesa"].copy()
    if df_spese_all.empty:
        st.info("Nessuna spesa ordinaria registrata per la finestra temporale attiva.")
        return

    subtab_cat, subtab_leakage = st.tabs([
        "🏷️ Ripartizione per Categoria",
        "🔍 Contratti, Flussi & Micro-Spese",
    ])

    with subtab_cat:
        _render_categories_breakdown(
            filtered_tx=filtered_tx,
            titolo_tempo=titolo_tempo,
            tipo_filtro_tempo=tipo_filtro_tempo,
            anno_filtro_singolo=anno_filtro_singolo,
            mese_filtro_singolo=mese_filtro_singolo,
        )

    with subtab_leakage:
        _render_leakage_section(
            df_filtered=filtered_tx,
            df_all=df_tx_all,
            titolo_tempo=titolo_tempo,
        )


def _render_categories_breakdown(
    filtered_tx: pd.DataFrame,
    titolo_tempo: str = "Tutto lo Storico",
    tipo_filtro_tempo: str = "Tutto lo Storico",
    anno_filtro_singolo: Optional[str] = None,
    mese_filtro_singolo: Optional[str] = None,
) -> None:
    df_spese_all = filtered_tx[filtered_tx["tipologia"] == "spesa"].copy()
    if df_spese_all.empty:
        st.info("Nessuna spesa ordinaria registrata per la finestra temporale attiva.")
        return

    df_spese_all["periodo_mese"] = df_spese_all["data"].str.slice(0, 7)
    df_spese_all["anno_str"] = df_spese_all["data"].str.slice(0, 4)

    is_mese_mode = (tipo_filtro_tempo == "Singolo Mese") or (mese_filtro_singolo is not None)
    periodo_label = titolo_tempo or "Periodo Selezionato"
    df_spese_periodo = df_spese_all.copy()

    if df_spese_periodo.empty:
        st.info(f"Nessuna spesa ordinaria registrata per il periodo selezionato ({periodo_label}).")
        return

    cat_agg = (
        df_spese_periodo.groupby("categoria")["importo"]
        .sum()
        .reset_index()
        .sort_values(by="importo", ascending=False)
    )
    tot_spese_periodo = cat_agg["importo"].sum()
    cat_agg["incidenza_pct"] = (cat_agg["importo"] / tot_spese_periodo * 100.0).round(1)

    tx_counts = df_spese_periodo.groupby("categoria")["id"].count().reset_index().rename(columns={"id": "n_transazioni"})
    cat_agg = pd.merge(cat_agg, tx_counts, on="categoria")
    cat_agg["spesa_media"] = (cat_agg["importo"] / cat_agg["n_transazioni"]).round(2)

    macro_map = df_spese_periodo.groupby("categoria")["macrocategoria"].first().reset_index()
    cat_agg = pd.merge(cat_agg, macro_map, on="categoria")

    all_categories = list(cat_agg["categoria"])
    tot_n_tx = int(cat_agg["n_transazioni"].sum())
    media_tx = (tot_spese_periodo / tot_n_tx) if tot_n_tx > 0 else 0.0
    top_cat_name = str(cat_agg.iloc[0]["categoria"])
    top_cat_val = float(cat_agg.iloc[0]["importo"])
    hide_exp = is_privacy_mode()

    # Espone il totale speso in apertura per evitare di dover sommare manualmente le categorie nella vista mensile.
    k_tot, k_ops, k_avg, k_top = st.columns(4)
    with k_tot:
        st.metric(f"Totale Speso ({periodo_label})", format_currency(tot_spese_periodo, hide=hide_exp))
    with k_ops:
        st.metric("Operazioni", f"{tot_n_tx:,d}")
    with k_avg:
        st.metric("Spesa Media", format_currency(media_tx, hide=hide_exp))
    with k_top:
        st.metric("Voce Principale", top_cat_name, delta=format_currency(top_cat_val, hide=hide_exp), delta_color="off")

    st.markdown("<div style='margin-top: 0.3rem;'></div>", unsafe_allow_html=True)

    col_c1, col_c2 = st.columns([1, 1], gap="large")

    with col_c1:
        st.subheader("Ripartizione per Categoria")
        st.caption(f"Distribuzione percentuale delle uscite ordinarie | {periodo_label}")
        fig_pie = px.pie(
            cat_agg,
            values="importo",
            names="categoria",
            hole=0.50,
            color_discrete_sequence=px.colors.qualitative.Prism,
        )
        if hide_exp:
            fig_pie.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b>: %{percent}<extra></extra>",
            )
        else:
            fig_pie.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b>: %{value:,.2f} € (%{percent})<extra></extra>",
            )
        fig_pie.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=10, r=10, t=10, b=20)},
            annotations=[
                dict(
                    text=f"<b>{format_currency(tot_spese_periodo, hide=hide_exp)}</b>",
                    x=0.5,
                    y=0.5,
                    font=dict(size=16, color=TEXT_COLOR),
                    showarrow=False,
                )
            ],
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.08,
                xanchor="center",
                x=0.5,
                font=dict(size=11),
                traceorder="normal",
            ),
        )
        style_plotly_figure(fig_pie)
        st.plotly_chart(fig_pie, use_container_width=True)

    with col_c2:
        st.subheader("Graduatoria delle Spese")
        st.caption(f"Importi totali ordinati per voce di costo | {periodo_label}")
        fig_bar = px.bar(
            cat_agg.sort_values(by="importo", ascending=True),
            x="importo",
            y="categoria",
            orientation="h",
            color="importo",
            color_continuous_scale="Purples",
        )
        if hide_exp:
            fig_bar.update_traces(hovertemplate="<b>%{y}</b>: •••• €<extra></extra>")
            fig_bar.update_layout(
                **{**PLOTLY_LAYOUT, "margin": dict(l=10, r=10, t=10, b=20)},
                coloraxis_showscale=False,
                xaxis_title="",
                yaxis_title="",
            )
            fig_bar.update_xaxes(showticklabels=False)
        else:
            fig_bar.update_traces(hovertemplate="<b>%{y}</b>: %{x:,.2f} €<extra></extra>")
            fig_bar.update_layout(
                **{**PLOTLY_LAYOUT, "margin": dict(l=10, r=10, t=10, b=20)},
                coloraxis_showscale=False,
                xaxis_title="Importo Totale (€)",
                yaxis_title="",
            )
        fig_bar.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
        fig_bar.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
        style_plotly_figure(fig_bar)
        st.plotly_chart(fig_bar, use_container_width=True)

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
    st.subheader("Prospetto di Sintesi per Categoria")

    cat_table = cat_agg[["categoria", "macrocategoria", "importo", "incidenza_pct", "n_transazioni", "spesa_media"]].copy()
    cat_table.columns = ["Categoria", "Macrocategoria", "Totale Speso", "Incidenza %", "N. Operazioni", "Spesa Media"]
    tot_row = pd.DataFrame([{
        "Categoria": "TOTALE",
        "Macrocategoria": "—",
        "Totale Speso": tot_spese_periodo,
        "Incidenza %": 100.0,
        "N. Operazioni": tot_n_tx,
        "Spesa Media": media_tx,
    }])
    cat_table_with_total = pd.concat([cat_table, tot_row], ignore_index=True)

    st.dataframe(
        cat_table_with_total.style.format({
            "Totale Speso": currency_col_formatter(),
            "Incidenza %": percentage_col_formatter(),
            "Spesa Media": currency_col_formatter(),
            "N. Operazioni": "{:,d}",
        }),
        use_container_width=True,
        hide_index=True,
    )

    if not is_mese_mode:
        st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
        st.subheader("Confronto Mensile Categorie")
        mesi_disponibili = sorted(list(df_spese_periodo["periodo_mese"].unique()))
        if len(mesi_disponibili) > 1:
            col_m1, col_m2 = st.columns(2)
            with col_m1:
                m1_sel = st.selectbox(
                    "Mese Base (A):",
                    mesi_disponibili,
                    index=len(mesi_disponibili) - 2,
                    key="comp_m1",
                )
            with col_m2:
                m2_sel = st.selectbox(
                    "Mese a Confronto (B):",
                    mesi_disponibili,
                    index=len(mesi_disponibili) - 1,
                    key="comp_m2",
                )

            s1 = (
                df_spese_periodo[df_spese_periodo["periodo_mese"] == m1_sel]
                .groupby("categoria")["importo"]
                .sum()
                .rename(f"Spesa {m1_sel}")
            )
            s2 = (
                df_spese_periodo[df_spese_periodo["periodo_mese"] == m2_sel]
                .groupby("categoria")["importo"]
                .sum()
                .rename(f"Spesa {m2_sel}")
            )
            df_comp = pd.concat([s1, s2], axis=1).fillna(0)
            df_comp["Differenza"] = df_comp[f"Spesa {m2_sel}"] - df_comp[f"Spesa {m1_sel}"]
            df_comp["Variazione %"] = np.where(
                df_comp[f"Spesa {m1_sel}"] > 0,
                (df_comp["Differenza"] / df_comp[f"Spesa {m1_sel}"]) * 100,
                0.0,
            )
            df_comp = df_comp.reset_index().sort_values(by=f"Spesa {m2_sel}", ascending=False)
            df_comp.columns = ["Categoria", f"Mese {m1_sel}", f"Mese {m2_sel}", "Differenza (€)", "Variazione %"]

            st.dataframe(
                df_comp.style.format({
                    f"Mese {m1_sel}": currency_col_formatter(),
                    f"Mese {m2_sel}": currency_col_formatter(),
                    "Differenza (€)": currency_col_formatter(show_sign=True),
                    "Variazione %": percentage_col_formatter(show_sign=True),
                }),
                use_container_width=True,
                hide_index=True,
            )

    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
    st.subheader("Dettaglio Singola Categoria")
    cat_options = ["Tutte le Categorie"] + all_categories
    selected_cat = st.selectbox(
        "Seleziona categoria da esplorare:",
        cat_options,
        key="expenses_cat_selector",
    )

    if selected_cat != "Tutte le Categorie":
        df_target = df_spese_periodo[df_spese_periodo["categoria"] == selected_cat].copy()
        tot_cat = df_target["importo"].sum()
        pct_cat = (tot_cat / tot_spese_periodo * 100) if tot_spese_periodo > 0 else 0
        n_tx = len(df_target)
        avg_tx = tot_cat / n_tx if n_tx > 0 else 0

        hide_exp = is_privacy_mode()
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.metric("Totale Categoria", format_currency(tot_cat, hide=hide_exp))
        with m2:
            st.metric("Incidenza su Spese", format_percentage(pct_cat, hide=hide_exp))
        with m3:
            st.metric("Numero Operazioni", f"{n_tx} movimenti")
        with m4:
            st.metric("Spesa Media", format_currency(avg_tx, hide=hide_exp))

        df_target["periodo"] = df_target["data"].str.slice(0, 7)
        trend_m = df_target.groupby("periodo")["importo"].sum().reset_index()

        if len(trend_m) > 1:
            fig_trend = px.bar(
                trend_m,
                x="periodo",
                y="importo",
                title=f"Evoluzione Mensile Spese - {selected_cat}",
                color_discrete_sequence=[COLOR_PRIMARY],
            )
            if is_privacy_mode():
                fig_trend.update_traces(hovertemplate="<b>%{x}</b>: •••• €<extra></extra>")
                fig_trend.update_layout(
                    **PLOTLY_LAYOUT,
                    height=260,
                    xaxis_title="",
                    yaxis_title="",
                )
                fig_trend.update_yaxes(showticklabels=False)
            else:
                fig_trend.update_traces(hovertemplate="<b>%{x}</b>: %{y:,.2f} €<extra></extra>")
                fig_trend.update_layout(
                    **PLOTLY_LAYOUT,
                    height=260,
                    xaxis_title="",
                    yaxis_title="Importo (€)",
                )
            fig_trend.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
            fig_trend.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
            style_plotly_figure(fig_trend, height=260)
            st.plotly_chart(fig_trend, use_container_width=True)

        mesi_cat_options = ["Tutto il periodo"] + sorted(list(trend_m["periodo"].unique()), reverse=True)
        col_fil_m, col_search, col_sort = st.columns([1.5, 2.2, 1.3])
        with col_fil_m:
            chosen_submonth = st.selectbox(
                "Mese:",
                mesi_cat_options,
                key=f"submonth_filter_{selected_cat}",
            )
        with col_search:
            search_query = st.text_input(
                "Cerca per causale:",
                placeholder="Digita per cercare...",
                key="cat_search_input",
            )
        with col_sort:
            sort_by = st.selectbox("Ordina per:", ["Data decrescente", "Importo maggiore"], key="cat_sort_sel")

        df_display = df_target.copy()
        if chosen_submonth != "Tutto il periodo":
            df_display = df_display[df_display["periodo"] == chosen_submonth]

        if search_query:
            df_display = df_display[df_display["descrizione"].str.contains(search_query, case=False, na=False)]

        if sort_by == "Data decrescente":
            df_display = df_display.sort_values(by="data", ascending=False)
        else:
            df_display = df_display.sort_values(by="importo", ascending=False)

        cols_display = ["data", "importo", "descrizione", "conto", "macrocategoria"]
        df_render = df_display.copy()
        for col in cols_display:
            if col != "importo":
                df_render[col] = df_render[col].apply(clean_text_col_formatter())

        st.dataframe(
            df_render[cols_display].rename(columns={
                "data": "Data",
                "importo": "Importo",
                "descrizione": "Causale / Descrizione",
                "conto": "Conto",
                "macrocategoria": "Macrocategoria",
            }).style.format({"Importo": currency_col_formatter()}),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
        st.subheader("Top Spese nel Periodo Selezionato")
        top_spese_periodo = df_spese_periodo.sort_values(by="importo", ascending=False).head(20).copy()
        cols_top = ["data", "categoria", "macrocategoria", "importo", "descrizione"]
        for col in cols_top:
            if col != "importo":
                top_spese_periodo[col] = top_spese_periodo[col].apply(clean_text_col_formatter())

        st.dataframe(
            top_spese_periodo[cols_top].rename(columns={
                "data": "Data",
                "categoria": "Categoria",
                "macrocategoria": "Macrocategoria",
                "importo": "Importo",
                "descrizione": "Descrizione",
            }).style.format({"Importo": currency_col_formatter()}),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("<div style='margin-bottom: 0.5rem;'></div>", unsafe_allow_html=True)


def _render_tab_header(title: str, subtitle: str) -> None:
    """Header compatto per le sotto-schede con margini verticali minimizzati."""
    st.markdown(
        f"""
        <div style="margin: 0.15rem 0 0.55rem 0; padding: 0;">
            <div style="font-size: 1.12rem; font-weight: 600; color: #f1f5f9; line-height: 1.25; margin: 0 0 2px 0;">{title}</div>
            <div style="font-size: 0.83rem; color: #94a3b8; line-height: 1.3; margin: 0;">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_leakage_section(
    df_filtered: pd.DataFrame,
    df_all: Optional[pd.DataFrame] = None,
    titolo_tempo: str = "Tutto lo Storico",
) -> None:
    """
    Rende l'interfaccia di monitoraggio contratti, micro-spese e variazioni di spesa.
    Tutti i calcoli rispettano rigorosamente il filtro temporale attivo.
    """
    hide = is_privacy_mode()
    periodo_label = titolo_tempo or "Periodo Attivo"

    df_spese_periodo = df_filtered[df_filtered["tipologia"] == "spesa"].copy()
    if df_spese_periodo.empty:
        st.info(f"Nessuna spesa registrata per il periodo selezionato ({periodo_label}).")
        return

    # Controlli filtri del modulo
    c_flt1, c_flt2 = st.columns([1.5, 1])
    with c_flt1:
        mesi_disponibili = sorted(list(df_spese_periodo["data"].str.slice(0, 7).unique()), reverse=True)
        target_month = st.selectbox(
            "Mese di riferimento per confronto variazioni:",
            mesi_disponibili,
            index=0,
            key="audit_month_select",
        )
    with c_flt2:
        micro_thresh = st.slider(
            "Soglia Micro-Spesa (€):",
            min_value=5.0,
            max_value=30.0,
            value=12.0,
            step=1.0,
            key="audit_micro_thresh",
        )

    summary = default_container.detect_leakage_usecase.execute(
        df_filtered=df_filtered,
        df_all=df_all,
        target_month=target_month,
        micro_threshold=micro_thresh,
        periodo_label=periodo_label,
    )

    # 4 Indicatori Chiave (KPI Cards)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric(
            "Contratti & Canoni Attivi",
            format_currency(summary.totale_canoni_mensili_attivi, hide=hide) + "/m",
            f"{summary.numero_contratti_attivi} canoni ({format_currency(summary.totale_canoni_annui_attivi, hide=hide)}/anno)",
            delta_color="off",
        )
    with k2:
        st.metric(
            f"Micro-Spese ≤ {micro_thresh:,.0f} € ({periodo_label})",
            format_currency(summary.totale_micro_spese, hide=hide),
            f"{summary.incidenza_micro_tx_pct}% delle operazioni ({summary.conteggio_micro_spese} tx)",
            delta_color="off",
        )
    with k3:
        var_incrementi = len([d for d in summary.drifts if d.stato_variazione == "INCREMENTO"])
        st.metric(
            f"Scostamenti Consumi ({target_month})",
            f"{var_incrementi} incrementi",
            "Rispetto ai 3 mesi precedenti",
            delta_color="off",
        )
    with k4:
        st.metric(
            f"Spese in 'Altro' ({periodo_label})",
            format_currency(summary.totale_voci_da_riclassificare, hide=hide),
            f"{summary.conteggio_voci_da_riclassificare} voci da verificare",
            delta_color="off",
        )

    # 4 Sotto-Schede Strutturate
    tab_contratti, tab_micro, tab_drifts, tab_qualita = st.tabs([
        "📑 Contratti & Abbonamenti",
        "☕ Micro-Spese (≤ Soglia)",
        "📈 Variazioni di Spesa (Trailing 3M)",
        "🧹 Controllo Categoria 'Altro'",
    ])

    # 1. Contratti & Canoni Fissi
    with tab_contratti:
        _render_tab_header(
            "Contratti & Servizi Ricorrenti",
            "Tracciamento dei contratti continuativi (alloggio, utenze, palestra, connettività, cloud).",
        )

        contratti_attivi = [c for c in summary.contratti if c.is_active]
        contratti_cessati = [c for c in summary.contratti if not c.is_active]

        if not contratti_attivi:
            st.info("Nessun contratto attivo identificato negli ultimi 60 giorni.")
        else:
            st.markdown("**Canoni e Contratti Attivi Oggi**")
            rows_attivi = []
            for c in contratti_attivi:
                cadenza_str = "Mensile" if c.cadenza_mesi == 1 else f"Ogni {c.cadenza_mesi} mesi"
                rows_attivi.append({
                    "Servizio / Contratto": c.nome_servizio,
                    "Categoria": c.categoria,
                    "Costo Mensile": c.costo_mensile_normalizzato,
                    "Ultimo Importo": c.importo_recente,
                    "Cadenza": cadenza_str,
                    "Costo Annuo Impegnato": c.costo_annuo_stimato,
                    "Ultimo Pagamento": c.data_recente,
                    "Stato": "ATTIVO",
                })

            df_attivi = pd.DataFrame(rows_attivi)
            st.dataframe(
                df_attivi.style.format({
                    "Costo Mensile": currency_col_formatter(),
                    "Ultimo Importo": currency_col_formatter(),
                    "Costo Annuo Impegnato": currency_col_formatter(),
                }),
                use_container_width=True,
                hide_index=True,
            )

        if contratti_attivi:
            with st.expander("🔁 Regole Ricorrenti & Crea Nuova Regola", expanded=False):
                st.caption("Le regole dei canoni attivi vengono generate in automatico nella coda di approvazione in Panoramica.")
                if st.button("➕ Crea / Gestisci Regola Ricorrente", key="btn_exp_recurring_mgr"):
                    from src.ui.dialogs.recurring_dialog import open_recurring_dialog
                    open_recurring_dialog()

        if contratti_cessati:
            with st.expander(f"Mostra contratti storici conclusi ({len(contratti_cessati)} servizi)"):
                rows_cessati = []
                for c in contratti_cessati:
                    cadenza_str = "Mensile" if c.cadenza_mesi == 1 else f"Ogni {c.cadenza_mesi} mesi"
                    rows_cessati.append({
                        "Servizio / Contratto": c.nome_servizio,
                        "Categoria": c.categoria,
                        "Ultimo Importo": c.importo_recente,
                        "Cadenza": cadenza_str,
                        "Ultimo Pagamento": c.data_recente,
                        "Data Inizio": c.data_inizio,
                        "N. Pagamenti": c.totale_pagamenti,
                        "Stato": "CESSATO / STORICO",
                    })
                df_cessati = pd.DataFrame(rows_cessati)
                st.dataframe(
                    df_cessati.style.format({
                        "Ultimo Importo": currency_col_formatter(),
                    }),
                    use_container_width=True,
                    hide_index=True,
                )

    # 2. Micro-Spese nel periodo selezionato
    with tab_micro:
        _render_tab_header(
            f"Distribuzione Micro-Spese (≤ {micro_thresh:,.2f} €)",
            f"Frequenza e importi cumulati delle piccole uscite nel periodo selezionato ({periodo_label}).",
        )

        if not summary.micro_spese:
            st.info(f"Nessuna spesa inferiore a {micro_thresh:,.2f} € nel periodo selezionato.")
        else:
            col_g1, col_g2 = st.columns([1.4, 1], gap="medium")

            with col_g1:
                df_micro_chart = pd.DataFrame([
                    {
                        "Voce": m.nucleo,
                        "Totale (€)": m.importo_totale,
                        "Operazioni": m.conteggio,
                    }
                    for m in summary.micro_spese[:10]
                ]).sort_values(by="Totale (€)", ascending=True)

                fig_micro = px.bar(
                    df_micro_chart,
                    x="Totale (€)",
                    y="Voce",
                    orientation="h",
                    color="Totale (€)",
                    color_continuous_scale="Blues",
                )
                if hide:
                    fig_micro.update_traces(hovertemplate="<b>%{y}</b>: •••• €<extra></extra>")
                    fig_micro.update_layout(
                        **{**PLOTLY_LAYOUT, "margin": dict(l=10, r=10, t=10, b=10)},
                        height=240,
                        coloraxis_showscale=False,
                        xaxis_title="",
                        yaxis_title="",
                    )
                    fig_micro.update_xaxes(showticklabels=False)
                else:
                    fig_micro.update_traces(hovertemplate="<b>%{y}</b>: %{x:,.2f} € (%{customdata[0]} tx)<extra></extra>", customdata=df_micro_chart[["Operazioni"]])
                    fig_micro.update_layout(
                        **{**PLOTLY_LAYOUT, "margin": dict(l=10, r=10, t=10, b=10)},
                        height=240,
                        coloraxis_showscale=False,
                        xaxis_title="Totale Speso (€)",
                        yaxis_title="",
                    )
                fig_micro.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
                fig_micro.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
                style_plotly_figure(fig_micro)
                st.plotly_chart(fig_micro, use_container_width=True)

            with col_g2:
                st.markdown(
                    f"""
                    <div style="background: {BG_CARD}; border: 1px solid {BORDER_COLOR}; border-radius: 10px; padding: 14px 16px; margin-top: 4px;">
                        <span style="font-size: 11px; font-weight: 600; text-transform: uppercase; color: {TEXT_SUBTLE}; letter-spacing: 0.05em;">Sintesi Micro-Uscite</span>
                        <div class="ft-tabular" style="font-size: 22px; font-weight: 700; color: {COLOR_PRIMARY}; margin: 6px 0;">
                            {format_currency(summary.totale_micro_spese, hide=hide)}
                        </div>
                        <p class="ft-tabular" style="color: {TEXT_MUTED}; font-size: 12.5px; line-height: 1.48; margin: 0;">
                            Nel periodo <b>{periodo_label}</b>, le uscite fino a {micro_thresh:,.0f} € rappresentano il <b>{summary.incidenza_micro_tx_pct}%</b> delle operazioni di spesa
                            e assorbono il <b>{summary.incidenza_micro_vol_pct}%</b> dell'esborso totale.
                        </p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            df_micro_table = pd.DataFrame([
                {
                    "Voce": m.nucleo,
                    "Categoria": m.categoria,
                    "N. Operazioni": m.conteggio,
                    "Spesa Media": m.importo_medio,
                    "Totale Speso": m.importo_totale,
                    "Incidenza su Micro %": m.incidenza_micro_pct,
                    "Esempio Causale": m.esempio_causale,
                }
                for m in summary.micro_spese
            ])
            st.dataframe(
                df_micro_table.style.format({
                    "N. Operazioni": "{:,d}",
                    "Spesa Media": currency_col_formatter(),
                    "Totale Speso": currency_col_formatter(),
                    "Incidenza su Micro %": percentage_col_formatter(),
                }),
                use_container_width=True,
                hide_index=True,
            )

    # 3. Variazioni rispetto ai 3 mesi precedenti
    with tab_drifts:
        _render_tab_header(
            f"Variazioni di Spesa ({target_month})",
            "Confronto della spesa per categoria rispetto alla media dei 3 mesi precedenti (trailing 3 mesi). I costi fissi di alloggio sono classificati come strutturali.",
        )

        if not summary.drifts:
            st.info(f"Nessun dato comparativo disponibile per {target_month}.")
        else:
            df_drift_table = pd.DataFrame([
                {
                    "Categoria": d.categoria,
                    "Macrocategoria": d.macrocategoria,
                    f"Spesa {target_month}": d.spesa_mese,
                    "Media 3 Mesi Prec.": d.media_recente_3m,
                    "Scostamento (€)": d.scostamento_euro,
                    "Variazione %": d.variazione_pct,
                    "Tipologia Variazione": d.stato_variazione,
                }
                for d in summary.drifts
            ])
            st.dataframe(
                df_drift_table.style.format({
                    f"Spesa {target_month}": currency_col_formatter(),
                    "Media 3 Mesi Prec.": currency_col_formatter(),
                    "Scostamento (€)": currency_col_formatter(show_sign=True),
                    "Variazione %": percentage_col_formatter(show_sign=True),
                }),
                use_container_width=True,
                hide_index=True,
            )

    # 4. Controllo Categoria 'Altro'
    with tab_qualita:
        _render_tab_header(
            f"Verifica Categoria 'Altro' ({periodo_label})",
            "Elenco delle spese assegnate alla categoria generica 'Altro' con suggerimenti per una riclassificazione più precisa.",
        )

        categories_list = default_container.tx_repo.get_all_categories()
        cat_map = {c.nome: c.id for c in categories_list if c.attiva}
        cat_names = sorted(list(cat_map.keys()))

        voci_visibili = summary.voci_da_riclassificare
        df_spese_hist = (
            df_all[df_all["tipologia"] == "spesa"]
            if df_all is not None and not df_all.empty and "tipologia" in df_all.columns
            else df_filtered[df_filtered["tipologia"] == "spesa"]
        )
        tot_altro_hist = (
            len(df_spese_hist[df_spese_hist["categoria"].str.lower().isin(["altro", "varie"])])
            if not df_spese_hist.empty
            else 0
        )

        # Selettore di perimetro se esistono altre voci nello storico
        if tot_altro_hist > len(voci_visibili):
            mostra_tutto = st.checkbox(
                f"Mostra spese in 'Altro' di tutto lo storico ({tot_altro_hist} voci) invece che solo del periodo attivo ({len(voci_visibili)} voci)",
                value=(len(voci_visibili) == 0),
                key="chk_mostra_tutto_altro",
            )
            if mostra_tutto:
                voci_visibili = default_container.detect_leakage_usecase._audit_unclassified(df_spese_hist)

        if not voci_visibili:
            st.success(f"Nessuna spesa assegnata alla categoria 'Altro' nel periodo attivo ({periodo_label}). Tutte le uscite sono categorizzate.")
        else:
            # Riquadro di Modifica & Azione Rapida POSIZIONATO IN CIMA ALLA SCHEDA
            st.markdown(
                f"""
                <div style="background: #111827; border: 1px solid #374151; border-left: 4px solid #3b82f6; border-radius: 6px; padding: 10px 14px; margin: 4px 0 10px 0;">
                    <div style="font-size: 13px; font-weight: 600; color: #60a5fa; letter-spacing: 0.02em;">
                        ✏️ MODIFICA RAPIDA CATEGORIA IN LINEA
                    </div>
                    <div style="font-size: 12px; color: #9ca3af; margin-top: 2px;">
                        Trovate <b>{len(voci_visibili)}</b> operazioni in 'Altro' per un totale di <b>{format_currency(sum(v.importo for v in voci_visibili), hide=hide)}</b>.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            tx_options = {
                v.tx_id: f"#{v.tx_id} | {v.data} | {format_currency(v.importo, hide=hide)} — {v.descrizione}"
                for v in voci_visibili
            }

            col_sel_tx, col_sel_cat, col_btn_act = st.columns([2.6, 1.6, 1.4], gap="small")
            with col_sel_tx:
                chosen_id = st.selectbox(
                    "Operazione da riclassificare:",
                    options=list(tx_options.keys()),
                    format_func=lambda x: tx_options[x],
                    key="reclassify_tx_select",
                )

            target_item = next((v for v in voci_visibili if v.tx_id == chosen_id), None)
            suggested_cat = (
                target_item.categoria_consigliata
                if (target_item and target_item.categoria_consigliata in cat_map)
                else "Trasporto"
            )
            default_cat_idx = cat_names.index(suggested_cat) if suggested_cat in cat_names else 0

            with col_sel_cat:
                new_cat_name = st.selectbox(
                    "Nuova categoria:",
                    options=cat_names,
                    index=default_cat_idx,
                    key=f"reclassify_cat_{chosen_id}",
                )

            with col_btn_act:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("💾 Salva Modifica", type="primary", use_container_width=True, key=f"btn_reclassify_{chosen_id}"):
                    new_cat_id = cat_map[new_cat_name]
                    if default_container.tx_repo.update_categoria(chosen_id, new_cat_id):
                        st.cache_data.clear()
                        st.toast(f"Transazione #{chosen_id} spostata in '{new_cat_name}'!", icon="✅")
                        st.rerun()

            # Batch suggestions
            voci_auto = [
                v for v in voci_visibili
                if v.categoria_consigliata and v.categoria_consigliata in cat_map and v.categoria_consigliata != "Altro"
            ]
            if voci_auto:
                col_b1, col_b2 = st.columns([2.8, 1.4], gap="small")
                with col_b1:
                    st.caption(f"⚡ Riconosciuti **{len(voci_auto)} suggerimenti automatici** basati sul testo della causale.")
                with col_b2:
                    if st.button(f"⚡ Applica Tutti ({len(voci_auto)})", use_container_width=True, key="btn_apply_all_cat_sugg"):
                        aggiornate = 0
                        for v in voci_auto:
                            if v.categoria_consigliata is None:
                                continue
                            c_id = cat_map[v.categoria_consigliata]
                            if default_container.tx_repo.update_categoria(v.tx_id, c_id):
                                aggiornate += 1
                        st.cache_data.clear()
                        st.toast(f"{aggiornate} operazioni aggiornate con successo!", icon="✅")
                        st.rerun()

            st.markdown("<div style='margin-top: 6px;'></div>", unsafe_allow_html=True)

            df_unclass = pd.DataFrame([
                {
                    "ID": v.tx_id,
                    "Data": v.data,
                    "Importo": v.importo,
                    "Descrizione": v.descrizione,
                    "Categoria Suggerita": v.categoria_consigliata,
                }
                for v in voci_visibili
            ])
            st.dataframe(
                df_unclass.style.format({
                    "Importo": currency_col_formatter(),
                }),
                use_container_width=True,
                hide_index=True,
            )
