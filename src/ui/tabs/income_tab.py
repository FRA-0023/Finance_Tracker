"""
Scheda Entrate & Generazione Economica.
Monitora le sorgenti di ricavo, la stabilita dei flussi (ricorrenti vs una tantum),
l'indice di concentrazione HHI e la pendenza della forbice di ricchezza (Wealth Wedge).
"""

import html
from typing import Optional
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.container import default_container
from src.ui.theme import (
    BG_CARD,
    BORDER_COLOR,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_DANGER,
    COLOR_PURPLE,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    TEXT_COLOR,
    TEXT_SUBTLE,
    format_currency,
    format_percentage,
    currency_col_formatter,
    clean_text_col_formatter,
    is_privacy_mode,
    style_plotly_figure,
)

CANALE_SHORT_MAP = {
    "borse_studio": "Borse Studio",
    "consulenza_progetti": "Consulenza",
    "lavoro_dipendente": "Dipendente",
    "trasferimenti_familiari": "Regali Famiglia",
    "side_business": "Side Business",
    "investimenti": "Investimenti",
    "straordinarie": "Straordinarie",
}

CANALE_CLEAN_MAP = {
    "borse_studio": "Borse di Studio",
    "consulenza_progetti": "Consulenza & Progetti",
    "lavoro_dipendente": "Lavoro Dipendente",
    "trasferimenti_familiari": "Famiglia & Regali",
    "side_business": "Side Business",
    "investimenti": "Investimenti & Capitale",
    "straordinarie": "Entrate Straordinarie",
}

CANALE_LONG_MAP = {
    "borse_studio": "Borse di Studio & Sussidi Accademici",
    "consulenza_progetti": "Consulenza & Progetti",
    "lavoro_dipendente": "Lavoro Dipendente",
    "trasferimenti_familiari": "Trasferimenti Familiari & Regali",
    "side_business": "Side Business & Usato",
    "investimenti": "Investimenti & Capitale",
    "straordinarie": "Entrate Straordinarie / Varie",
}


def render_income_tab(
    filtered_tx: Optional[pd.DataFrame] = None,
    titolo_tempo: Optional[str] = None,
    tipo_filtro_tempo: str = "Tutto lo Storico",
    anno_filtro_singolo: Optional[str] = None,
    mese_filtro_singolo: Optional[str] = None,
    data_inizio_filtro: Optional[str] = None,
) -> None:
    col_hdr_inc, col_btn_inc = st.columns([3.8, 1.2])
    with col_hdr_inc:
        st.subheader("Entrate & Generazione Economica")
    with col_btn_inc:
        if st.button("➕ Nuova Entrata", key="btn_add_income_page", use_container_width=True, type="primary"):
            from src.core.domain.models import TipologiaMovimento
            from src.ui.dialogs.new_transaction_dialog import open_new_transaction_dialog
            open_new_transaction_dialog(default_tipologia=TipologiaMovimento.ENTRATA)

    df_raw = pd.DataFrame(default_container.income_repo.get_income_details())
    if df_raw.empty:
        st.info("Nessuna transazione di entrata registrata nel database.")
        return

    # Allineamento deterministico al controller temporale globale della dashboard
    if tipo_filtro_tempo == "Singolo Mese" and mese_filtro_singolo:
        df_periodo = df_raw[df_raw["periodo"] == str(mese_filtro_singolo)].copy()
        periodo_label = titolo_tempo or str(mese_filtro_singolo)
    elif tipo_filtro_tempo == "Singolo Esercizio" and anno_filtro_singolo:
        df_periodo = df_raw[df_raw["anno"] == str(anno_filtro_singolo)].copy()
        periodo_label = f"Esercizio {anno_filtro_singolo}"
    elif tipo_filtro_tempo == "A partire da un anno..." and data_inizio_filtro:
        df_periodo = df_raw[df_raw["data"] >= data_inizio_filtro].copy()
        periodo_label = titolo_tempo or f"dal {data_inizio_filtro[:4]} ad oggi"
    else:
        df_periodo = df_raw.copy()
        periodo_label = "Intero Storico"

    if df_periodo.empty:
        st.info(f"Nessuna entrata registrata per {periodo_label}.")
        return

    # Calcolo metriche di sintesi e concentrazione HHI
    tot_entrate = df_periodo["importo"].sum()
    tot_ricorrenti = df_periodo[df_periodo["natura"] == "ricorrente"]["importo"].sum()
    tot_unatantum = df_periodo[df_periodo["natura"] == "una_tantum"]["importo"].sum()
    tot_capitale = df_periodo[df_periodo["natura"] == "capitale"]["importo"].sum()

    pct_ricorrente = (tot_ricorrenti / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
    pct_unatantum = (tot_unatantum / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
    pct_capitale = (tot_capitale / tot_entrate * 100.0) if tot_entrate > 0 else 0.0

    # Calcolo Indice HHI sulle sorgenti nel periodo
    agg_sorgenti = df_periodo.groupby("sorgente_nome")["importo"].sum().reset_index()
    agg_sorgenti["quota_pct"] = (agg_sorgenti["importo"] / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
    hhi_score = (agg_sorgenti["quota_pct"] ** 2).sum()

    hide_val = is_privacy_mode()

    # KPI Banner Modulo Entrate
    st.caption(f"Analisi strategica della capacità generativa economica | {periodo_label}")
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        st.metric("Entrate Totali", format_currency(tot_entrate, hide=hide_val))
    with k2:
        st.metric(
            "Floor Ricorrente",
            format_currency(tot_ricorrenti, hide=hide_val),
            f"{pct_ricorrente:.1f}% totale" if not hide_val else "•••• %",
            help="Sussidi, borse di studio e compensi contrattualmente continuativi.",
        )
    with k3:
        st.metric(
            "Flussi Variabili / Spot",
            format_currency(tot_unatantum, hide=hide_val),
            f"{pct_unatantum:.1f}% totale" if not hide_val else "•••• %",
            help="Consulenze spot, progetti chiusi una tantum e vendita beni personali.",
        )
    with k4:
        st.metric(
            "Rendite da Capitale",
            format_currency(tot_capitale, hide=hide_val),
            f"{pct_capitale:.1f}% totale" if not hide_val else "•••• %",
            help="Dividendi azionari, cedole obbligazionarie e interessi attivi maturati.",
        )

    # Metrica HHI armonizzata graficamente
    if hhi_score < 1500:
        hhi_label = "Diversificato"
    elif hhi_score <= 2500:
        hhi_label = "Moderata Conc."
    else:
        hhi_label = "Elevata Conc."

    with k5:
        st.metric(
            "Concentrazione HHI",
            f"{hhi_score:,.0f} pt",
            delta=hhi_label,
            delta_color="off",
            help=(
                "L'Indice Herfindahl-Hirschman (HHI) misura il grado di diversificazione economica "
                "da 0 a 10.000 pt sommando i quadrati delle quote percentuali di ciascuna sorgente di entrata:\n\n"
                "• < 1.500 pt: Diversificato (basso rischio committente)\n"
                "• 1.500 – 2.500 pt: Moderata concentrazione\n"
                "• > 2.500 pt: Elevata concentrazione (dipendenza da poche sorgenti)\n\n"
                "Target ottimale: 1.200 – 1.700 pt (3-4 pilastri solidi senza single point of failure)."
            ),
        )

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

    # Sezione Grafica 1: Ripartizione per Canale e Stabilità Flussi
    col_g1, col_g2 = st.columns([1, 1], gap="large")

    with col_g1:
        st.subheader("Ripartizione per Canale Operativo")
        st.caption("Incidenza economica aggregata per cluster di attività")
        agg_canale = df_periodo.groupby("canale")["importo"].sum().reset_index()
        agg_canale["canale_display"] = agg_canale["canale"].map(CANALE_SHORT_MAP).fillna(agg_canale["canale"])
        agg_canale["canale_full"] = agg_canale["canale"].map(CANALE_LONG_MAP).fillna(agg_canale["canale"])

        fig_canale = px.pie(
            agg_canale,
            values="importo",
            names="canale_display",
            custom_data=["canale_full"],
            hole=0.45,
            color_discrete_sequence=px.colors.qualitative.Safe,
        )
        if hide_val:
            fig_canale.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{customdata[0]}</b>: %{percent}<extra></extra>",
            )
        else:
            fig_canale.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{customdata[0]}</b><br>Importo: <b>%{value:,.2f} €</b> (%{percent})<extra></extra>",
            )
        fig_canale.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=15, r=15, t=30, b=30)},
            height=360,
            showlegend=True,
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.08,
                xanchor="center",
                x=0.5,
                font=dict(size=10.5),
            ),
            uniformtext=dict(minsize=10, mode="hide"),
        )
        style_plotly_figure(fig_canale, height=360)
        st.plotly_chart(fig_canale, use_container_width=True)

    with col_g2:
        st.subheader("Stabilità & Natura dei Flussi")
        st.caption("Ripartizione tra flussi ricorrenti di base, flussi spot e rendite")
        df_natura = pd.DataFrame([
            {"natura_label": "Floor Ricorrente", "importo": tot_ricorrenti},
            {"natura_label": "Flussi Variabili / Spot", "importo": tot_unatantum},
            {"natura_label": "Rendite da Capitale", "importo": tot_capitale},
        ])
        df_natura = df_natura[df_natura["importo"] > 0]

        fig_natura = px.pie(
            df_natura,
            values="importo",
            names="natura_label",
            hole=0.45,
            color="natura_label",
            color_discrete_map={
                "Floor Ricorrente": COLOR_SUCCESS,
                "Flussi Variabili / Spot": COLOR_PRIMARY,
                "Rendite da Capitale": COLOR_PURPLE,
            },
        )
        if hide_val:
            fig_natura.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b>: %{percent}<extra></extra>",
            )
        else:
            fig_natura.update_traces(
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertemplate="<b>%{label}</b><br>Totale: <b>%{value:,.2f} €</b> (%{percent})<extra></extra>",
            )
        fig_natura.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=15, r=15, t=30, b=30)},
            height=360,
            showlegend=True,
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.08,
                xanchor="center",
                x=0.5,
                font=dict(size=10.5),
            ),
            uniformtext=dict(minsize=10, mode="hide"),
        )
        style_plotly_figure(fig_natura, height=360)
        st.plotly_chart(fig_natura, use_container_width=True)

    # Sezione Grafica 2: Dinamica Temporale e Wealth Wedge
    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
    st.subheader("Forbice di Ricchezza & Capacità Generativa (Wealth Wedge)")

    df_wedge = pd.DataFrame(default_container.income_repo.get_wealth_wedge_series())
    if not df_wedge.empty:
        # Filtraggio coerente con la finestra temporale attiva
        if tipo_filtro_tempo == "Singolo Esercizio" and anno_filtro_singolo:
            df_wedge_filtered = df_wedge[df_wedge["periodo"].str.slice(0, 4) == str(anno_filtro_singolo)].copy()
            st.caption(f"Media mobile a 12 mesi di entrate e uscite ordinarie a confronto (Esercizio {anno_filtro_singolo})")
        elif tipo_filtro_tempo == "Singolo Mese" and mese_filtro_singolo:
            df_wedge_filtered = df_wedge[df_wedge["periodo"] <= str(mese_filtro_singolo)].tail(12).copy()
            st.caption(f"Traiettoria mobile rolling a 12 mesi fino a {periodo_label}")
        elif tipo_filtro_tempo == "A partire da un anno..." and data_inizio_filtro:
            df_wedge_filtered = df_wedge[df_wedge["periodo"] >= data_inizio_filtro[:7]].copy()
            st.caption(f"Media mobile rolling a 12 mesi dal {data_inizio_filtro[:4]} ad oggi")
        else:
            df_wedge_filtered = df_wedge.copy()
            st.caption("Media mobile a 12 mesi di entrate e uscite ordinarie sull'intero storico")

        if not df_wedge_filtered.empty:
            fig_wedge = go.Figure()
            fig_wedge.add_trace(
                go.Scatter(
                    x=df_wedge_filtered["periodo"],
                    y=df_wedge_filtered["entrate_rolling_12m"],
                    name="Entrate (Media 12M)",
                    mode="lines",
                    line=dict(color=COLOR_SUCCESS, width=2.5),
                    hovertemplate="<b>%{x}</b><br>Entrate 12M: %{y:,.2f} €<extra></extra>" if not hide_val else "<b>%{x}</b><br>Entrate 12M: •••• €<extra></extra>",
                )
            )
            fig_wedge.add_trace(
                go.Scatter(
                    x=df_wedge_filtered["periodo"],
                    y=df_wedge_filtered["spese_rolling_12m"],
                    name="Spese (Media 12M)",
                    mode="lines",
                    line=dict(color=COLOR_DANGER, width=2.5),
                    hovertemplate="<b>%{x}</b><br>Spese 12M: %{y:,.2f} €<extra></extra>" if not hide_val else "<b>%{x}</b><br>Spese 12M: •••• €<extra></extra>",
                )
            )
            fig_wedge.add_trace(
                go.Scatter(
                    x=df_wedge_filtered["periodo"],
                    y=df_wedge_filtered["wealth_wedge_12m"],
                    name="Wealth Wedge (Margine 12M)",
                    mode="lines",
                    line=dict(color=COLOR_PRIMARY, width=3, dash="dot"),
                    fill="tozeroy",
                    fillcolor="rgba(59, 130, 246, 0.10)",
                    hovertemplate="<b>%{x}</b><br>Wealth Wedge: %{y:+,.2f} €<extra></extra>" if not hide_val else "<b>%{x}</b><br>Wealth Wedge: •••• €<extra></extra>",
                )
            )
            fig_wedge.update_layout(
                **PLOTLY_LAYOUT,
                height=340,
                xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
                yaxis=dict(
                    gridcolor=GRID_COLOR,
                    zerolinecolor=GRID_COLOR,
                    ticksuffix=" €" if not hide_val else "",
                    showticklabels=not hide_val,
                    title="",
                ),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            style_plotly_figure(fig_wedge, height=340)
            st.plotly_chart(fig_wedge, use_container_width=True)

    # Riepilogo Visivo Sorgenti di Reddito
    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
    st.subheader(f"📊 Riepilogo Sorgenti di Reddito ({periodo_label})")
    st.caption("Visualizzazione immediata dei flussi di cassa generati per singola sorgente e canale operativo")

    df_sorg_table = df_periodo.groupby(["sorgente_nome", "canale", "natura"]).agg(
        totale=("importo", "sum"),
        n_movimenti=("transazione_id", "count"),
    ).reset_index()
    df_sorg_table["canale_display"] = df_sorg_table["canale"].map(CANALE_LONG_MAP).fillna(df_sorg_table["canale"])
    df_sorg_table["canale_legend"] = df_sorg_table["canale"].map(CANALE_CLEAN_MAP).fillna(df_sorg_table["canale"])
    df_sorg_table["incidenza_pct"] = (df_sorg_table["totale"] / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
    df_sorg_table["media_movimento"] = (df_sorg_table["totale"] / df_sorg_table["n_movimenti"]).round(2)
    df_sorg_chart = df_sorg_table.sort_values(by="totale", ascending=True)
    sources_ordered = df_sorg_chart["sorgente_nome"].tolist()

    if len(df_sorg_chart) == 1:
        row_s = df_sorg_chart.iloc[0]
        st.markdown(
            f"""
            <div style="background: {BG_CARD}; border: 1px solid {BORDER_COLOR}; border-left: 3px solid {COLOR_SUCCESS}; border-radius: 10px; padding: 14px 20px; margin-top: 0.5rem; margin-bottom: 1.2rem;">
                <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
                    <div style="display: flex; align-items: center; gap: 10px;">
                        <span style="font-size: 20px;">💰</span>
                        <div>
                            <div style="font-weight: 700; color: {TEXT_COLOR}; font-size: 14px;">{html.escape(str(row_s['sorgente_nome']))}</div>
                            <div style="font-size: 11.5px; color: {TEXT_SUBTLE};">{html.escape(str(row_s['canale_display']))} • {html.escape(str(row_s['natura']))}</div>
                        </div>
                    </div>
                    <div style="text-align: right;">
                        <div class="ft-tabular" style="font-size: 17px; font-weight: 700; color: {COLOR_SUCCESS};">{format_currency(row_s['totale'], hide=hide_val)}</div>
                        <div class="ft-tabular" style="font-size: 11px; font-weight: 600; color: {COLOR_SUCCESS};">100.0% delle entrate del periodo</div>
                    </div>
                </div>
                <div class="ft-tabular" style="font-size: 12px; color: {TEXT_SUBTLE}; border-top: 1px solid {BORDER_COLOR}; padding-top: 8px; margin-top: 6px;">
                    Flusso concentrato su una singola sorgente per la finestra attiva ({row_s['n_movimenti']} accredito/i, media per movimento: {format_currency(row_s['media_movimento'], hide=hide_val)}).
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif len(df_sorg_chart) > 1:
        chart_height = max(200, min(500, len(df_sorg_chart) * 45))
        fig_riepilogo_sorg = px.bar(
            df_sorg_chart,
            x="totale",
            y="sorgente_nome",
            color="canale_legend",
            orientation="h",
            text=df_sorg_chart.apply(
                lambda r: f"{r['totale']:,.2f} € ({r['incidenza_pct']:.1f}%)" if not hide_val else "•••• €",
                axis=1,
            ),
            custom_data=["canale_display", "natura", "incidenza_pct", "n_movimenti", "media_movimento"],
            color_discrete_sequence=px.colors.qualitative.Safe,
        )
        if hide_val:
            fig_riepilogo_sorg.update_traces(
                textposition="inside",
                hovertemplate="<b>%{y}</b><br>Canale: %{customdata[0]}<br>Importo: •••• €<extra></extra>",
            )
        else:
            fig_riepilogo_sorg.update_traces(
                textposition="inside",
                hovertemplate=(
                    "<b>%{y}</b><br>"
                    "Canale: <b>%{customdata[0]}</b><br>"
                    "Natura: %{customdata[1]}<br>"
                    "Totale: <b>%{x:,.2f} €</b> (%{customdata[2]:.1f}%)<br>"
                    "N° Accrediti: %{customdata[3]}<br>"
                    "Media: %{customdata[4]:,.2f} €<extra></extra>"
                ),
            )
        fig_riepilogo_sorg.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=180, r=30, t=75, b=45)},
            height=chart_height,
            showlegend=True,
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                title="",
                font=dict(size=10.5),
            ),
            xaxis=dict(
                title="Importo (€)" if not hide_val else "",
                gridcolor=GRID_COLOR,
                zerolinecolor=GRID_COLOR,
                showticklabels=not hide_val,
            ),
            yaxis=dict(
                title="",
                gridcolor=GRID_COLOR,
                categoryorder="array",
                categoryarray=sources_ordered,
            ),
        )
        style_plotly_figure(fig_riepilogo_sorg, height=chart_height)
        st.plotly_chart(fig_riepilogo_sorg, use_container_width=True)

    # Selettore Categoria per Drill-down
    st.markdown("---")
    st.subheader("🔍 Approfondimento Movimenti per Categoria / Sorgente")

    sorgenti_all = default_container.income_repo.get_all_sources()
    sorgenti_names_list = [s.nome for s in sorgenti_all if s.attiva]
    sorgenti_id_map = {s.nome: s.id for s in sorgenti_all}

    all_income_sources = sorted(list(df_periodo["sorgente_nome"].unique()))
    dropdown_options = ["Tutte le categorie (visione d'insieme)"] + all_income_sources

    col_sel_sorg, col_sel_can, col_reset = st.columns([2.5, 2.5, 1.2])
    with col_sel_sorg:
        selected_sorg = st.selectbox(
            "Sorgente / Categoria:",
            dropdown_options,
            key="income_source_dropdown_select",
        )
    with col_sel_can:
        canali_presenti = sorted(list(df_periodo["canale"].unique()))
        canali_options = ["Tutti i canali"] + [CANALE_LONG_MAP.get(c, c) for c in canali_presenti]
        selected_canale_label = st.selectbox(
            "Canale Operativo:",
            canali_options,
            key="income_channel_dropdown_select",
        )
    with col_reset:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        if st.button("Mostra Tutto", key="btn_reset_income_filters", use_container_width=True):
            st.session_state["income_source_dropdown_select"] = "Tutte le categorie (visione d'insieme)"
            st.session_state["income_channel_dropdown_select"] = "Tutti i canali"
            st.rerun()

    # Applicazione filtri di drill-down
    df_target = df_periodo.copy()
    if selected_sorg != "Tutte le categorie (visione d'insieme)":
        df_target = df_target[df_target["sorgente_nome"] == selected_sorg]
    if selected_canale_label != "Tutti i canali":
        rev_map = {v: k for k, v in CANALE_LONG_MAP.items()}
        target_canale_code = rev_map.get(selected_canale_label)
        if target_canale_code:
            df_target = df_target[df_target["canale"] == target_canale_code]

    is_filtered_view = (selected_sorg != "Tutte le categorie (visione d'insieme)") or (selected_canale_label != "Tutti i canali")

    if is_filtered_view:
        tot_target = df_target["importo"].sum()
        pct_target = (tot_target / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
        n_tx = len(df_target)
        avg_tx = (tot_target / n_tx) if n_tx > 0 else 0.0

        title_detail = selected_sorg if selected_sorg != "Tutte le categorie (visione d'insieme)" else selected_canale_label
        st.markdown(f"#### Dettaglio: **{title_detail}**")

        hide_inc = is_privacy_mode()
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.metric("Totale Incassato", format_currency(tot_target, hide=hide_inc))
        with m2:
            st.metric("Incidenza su Entrate", format_percentage(pct_target, hide=hide_inc))
        with m3:
            st.metric("Accrediti", f"{n_tx} movimenti")
        with m4:
            st.metric("Incasso Medio", format_currency(avg_tx, hide=hide_inc))

        df_target["periodo_m"] = df_target["data"].str.slice(0, 7)
        trend_m = df_target.groupby("periodo_m")["importo"].sum().reset_index()

        if len(trend_m) > 1:
            fig_trend = px.bar(
                trend_m,
                x="periodo_m",
                y="importo",
                title=f"Evoluzione Mensile - {title_detail}",
                color_discrete_sequence=[COLOR_SUCCESS],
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

        mesi_target_options = ["Tutto il periodo"] + sorted(list(trend_m["periodo_m"].unique()), reverse=True)
        col_fil_m, col_search, col_sort = st.columns([1.5, 2.2, 1.3])
        with col_fil_m:
            chosen_submonth = st.selectbox(
                "Mese:",
                mesi_target_options,
                key=f"income_submonth_filter_{title_detail}",
            )
        with col_search:
            search_query = st.text_input(
                "Cerca per causale:",
                placeholder="Digita per filtrare...",
                key="income_search_input",
            )
        with col_sort:
            sort_by = st.selectbox(
                "Ordina per:",
                ["Data decrescente", "Importo maggiore"],
                key="income_sort_sel",
            )

        df_display_drill = df_target.copy()
        if chosen_submonth != "Tutto il periodo":
            df_display_drill = df_display_drill[df_display_drill["periodo_m"] == chosen_submonth]

        if search_query:
            df_display_drill = df_display_drill[
                df_display_drill["descrizione"].str.contains(search_query, case=False, na=False) |
                df_display_drill["controparte"].str.contains(search_query, case=False, na=False)
            ]

        if sort_by == "Data decrescente":
            df_display_drill = df_display_drill.sort_values(by="data", ascending=False)
        else:
            df_display_drill = df_display_drill.sort_values(by="importo", ascending=False)
    else:
        df_display_drill = df_periodo.copy()

    tot_movimenti_inc = len(df_display_drill)

    # Gestione dello stato di espansione per accelerare il caricamento del DOM
    if "expand_all_income_transactions" not in st.session_state:
        st.session_state["expand_all_income_transactions"] = False

    is_expanded_inc = st.session_state["expand_all_income_transactions"]

    # Limitazione predefinita alle 10 entrate piu recenti con toggle interattivo
    if not is_expanded_inc and tot_movimenti_inc > 10:
        df_table_view = df_display_drill.head(10)
        st.caption(
            f"Visualizzazione rapida: mostrate le ultime **10** entrate su **{tot_movimenti_inc}** movimenti registrati."
        )
    else:
        df_table_view = df_display_drill
        if tot_movimenti_inc > 10:
            st.caption(f"Visualizzazione estesa attiva: tutti i **{tot_movimenti_inc}** movimenti caricati.")

    cols_entrate = ["data", "importo", "descrizione", "sorgente_nome", "canale_display", "natura", "conto_nome"]
    df_table_render = df_table_view.copy()
    df_table_render["canale_display"] = df_table_render["canale"].map(CANALE_LONG_MAP).fillna(df_table_render["canale"])

    # Bonifica valori nulli / None
    for col in cols_entrate:
        if col in df_table_render.columns and col != "importo":
            df_table_render[col] = df_table_render[col].apply(clean_text_col_formatter())

    st.dataframe(
        df_table_render[cols_entrate].rename(columns={
            "data": "Data",
            "importo": "Importo",
            "descrizione": "Causale / Descrizione",
            "sorgente_nome": "Sorgente",
            "canale_display": "Canale",
            "natura": "Natura",
            "conto_nome": "Conto Accredito",
        }).style.format({"Importo": currency_col_formatter()}),
        use_container_width=True,
        hide_index=True,
    )

    if tot_movimenti_inc > 10:
        col_exp_btn, _ = st.columns([1.5, 2.5])
        with col_exp_btn:
            if not is_expanded_inc:
                if st.button(
                    f"📂 Espandi Tutto ({tot_movimenti_inc} movimenti)",
                    key="btn_expand_income_tx",
                    use_container_width=True,
                    help="Mostra l'intero elenco delle entrate",
                ):
                    st.session_state["expand_all_income_transactions"] = True
                    st.rerun()
            else:
                if st.button(
                    "📁 Riduci alle Ultime 10",
                    key="btn_collapse_income_tx",
                    use_container_width=True,
                    help="Ripristina la visualizzazione rapida compatta",
                ):
                    st.session_state["expand_all_income_transactions"] = False
                    st.rerun()

    # Form Rapido di Riclassificazione
    with st.expander("🛠️ Riclassifica una Transazione di Entrata", expanded=False):
        st.caption("Consente di riassegnare un movimento contabile a una diversa sorgente strategica.")
        c_rc1, c_rc2, c_rc3 = st.columns([2.2, 1.8, 1])

        tx_options = {
            f"#{r['transazione_id']} | {r['data']} | {r['importo']:.2f} € | {r['descrizione']} ({r['sorgente_nome']})": r["transazione_id"]
            for _, r in df_display_drill.iterrows()
        }

        if tx_options:
            with c_rc1:
                selected_tx_str = st.selectbox("Movimento:", list(tx_options.keys()))
                target_tx_id = tx_options[selected_tx_str]
            with c_rc2:
                new_sorg_name = st.selectbox("Nuova Sorgente:", sorgenti_names_list)
                target_sorg_id = sorgenti_id_map[new_sorg_name]
            with c_rc3:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("Aggiorna", use_container_width=True, type="primary"):
                    try:
                        default_container.income_repo.classify_transaction(target_tx_id, target_sorg_id)
                        st.cache_data.clear()
                        st.success(f"Transazione #{target_tx_id} aggiornata!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Errore: {e}")

    st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)
