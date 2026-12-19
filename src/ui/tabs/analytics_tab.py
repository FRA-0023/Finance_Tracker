"""
Scheda Modelli & Statistica: Intelligence Quantitativa, Portfolio Risk Management & Solvibilità Reale.
Integra il protocollo di Quantitative Portfolio Management e la gestione analitica delle passività:
1. Audit del Portafoglio: Indice HHI, numero effettivo di posizioni (N_eff), pesi reali e overlap strutturali.
2. Stress Test Macro Deterministico: impatto quantificato su 8 scenari macro, favorevoli e avversi.
3. Ribilanciamento Asimmetrico via Cash-Flow: allocazione PAC Fineco Replay Under 30 a zero commissioni e zero tax drag.
4. Solvibilità Reale, Debiti & Cassa: riconciliazione Attivo Lordo vs Passività (debito prestiti 5.000 €), liquidità netta e VaR runway.
"""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from src.container import default_container
from src.core.usecases.quantitative_analytics_usecase import (
    MacroStressTestMetrics,
    PortfolioAuditMetrics,
    QuantitativeAnalyticsUseCase,
)
from src.ui.theme import (
    BG_CARD,
    BORDER_COLOR,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_SUBTLE,
    format_currency,
    format_percentage,
    is_privacy_mode,
    style_plotly_figure,
)


def _render_portfolio_audit_section(audit: PortfolioAuditMetrics) -> None:
    hide = is_privacy_mode()

    st.markdown(
        """
        <div style="margin-bottom: 1rem;">
            <p style="color: #a1a1aa; font-size: 14px; margin-bottom: 0.5rem;">
                Audit quantitativo del portafoglio titoli reale: analisi della concentrazione fattoriale, calcolo dell'Herfindahl-Hirschman Index (HHI) e identificazione dei vincoli di diversificazione.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if audit.df_holdings.empty:
        st.info("Nessuna posizione in strumenti finanziari aperta nel portafoglio.")
        return

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric(
        "Valore Portafoglio Titoli",
        format_currency(audit.total_valore_mercato, hide=hide),
        help="Controvalore totale di mercato delle quote ETF detenute su Fineco Bank.",
    )
    col2.metric(
        "Concentrazione HHI",
        f"{audit.hhi * 10000:.0f} pt",
        delta="Elevata Concentrazione" if audit.hhi > 0.18 else "Moderata Concentrazione",
        delta_color="inverse" if audit.hhi > 0.18 else "normal",
        help="Herfindahl-Hirschman Index calcolato sulla somma dei quadrati dei pesi (HHI > 1.800 pt segnala concentrazione marcata).",
    )
    col3.metric(
        "Posizioni N_eff",
        f"{audit.n_eff:.2f}",
        delta=f"su {len(audit.df_holdings)} titoli nominali",
        delta_color="off",
        help="Numero effettivo di scommesse indipendenti diversificate (N_eff = 1/HHI).",
    )
    col4.metric(
        "Top 3 Asset",
        f"{audit.top3_concentration_pct:.1f} %",
        help="Quota di capitale assorbita dai 3 titoli a maggior peso (HYS, EIMI, WITS).",
    )
    col5.metric(
        "Strumenti Censiti",
        f"{len(audit.df_holdings)} ETF",
        help="Numero totale di fondi ed ETF attualmente aperti nel registro investimenti.",
    )

    st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)

    col_chart, col_tbl = st.columns([1.2, 1.8], gap="medium")

    with col_chart:
        # Grafico a barre orizzontali dei pesi percentuali
        df_sorted = audit.df_holdings.sort_values(by="peso_pct", ascending=True)
        colors_map = [
            COLOR_DANGER if p > 25.0 else (COLOR_PRIMARY if p > 10.0 else COLOR_WARNING)
            for p in df_sorted["peso_pct"]
        ]

        fig_pesi = go.Figure()
        fig_pesi.add_trace(
            go.Bar(
                y=df_sorted["ticker"],
                x=df_sorted["peso_pct"],
                orientation="h",
                marker_color=colors_map,
                text=(
                    df_sorted["peso_pct"].apply(lambda p: f"{p:.1f}%")
                    if not hide
                    else ["••••%"] * len(df_sorted)
                ),
                textposition="auto",
                hovertemplate="<b>%{y}</b>: %{x:.2f}%<extra></extra>",
            )
        )
        fig_pesi.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=50, r=20, t=30, b=30)},
            height=340,
            title=dict(
                text="Pesi Percentuali per Strumento (Rosso > 25%)",
                font=dict(size=13, color=TEXT_COLOR),
            ),
            xaxis=dict(
                title="Peso % sul Portafoglio",
                gridcolor=GRID_COLOR,
                range=[0, 35],
            ),
            yaxis=dict(gridcolor=GRID_COLOR),
        )
        style_plotly_figure(fig_pesi, height=340)
        st.plotly_chart(fig_pesi, use_container_width=True)

    with col_tbl:
        st.markdown("**Composizione Posizioni di Portafoglio**")
        df_display = audit.df_holdings[[
            "ticker", "nome", "valore_mercato", "peso_pct", "total_return_pct"
        ]].copy()

        st.dataframe(
            df_display.rename(columns={
                "ticker": "Ticker",
                "nome": "Strumento",
                "valore_mercato": "Valore Mercato",
                "peso_pct": "Peso %",
                "total_return_pct": "Total Return %",
            }).style.format({
                "Valore Mercato": lambda v: format_currency(v, hide=hide),
                "Peso %": lambda v: format_percentage(v, hide=hide),
                "Total Return %": lambda v: format_percentage(v, hide=hide, show_sign=True),
            }),
            use_container_width=True,
            hide_index=True,
        )

    # Alert Cards Strutturate di Audit Quantitativo (UX/UI Esecutiva)
    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
    st.markdown("**Diagnosi Strutturale di Portafoglio & Alert di Rischio**")
    st.caption("Valutazione quantitativa delle asimmetrie di allocazione e dei rischi di correlazione latenti")

    warnings_list = getattr(audit, "structured_warnings", [])
    if warnings_list:
        cols_w = st.columns(len(warnings_list))
        for col_w, w in zip(cols_w, warnings_list, strict=False):
            with col_w:
                st.markdown(
                    f"""
                    <div style="background: {BG_CARD}; border: 1px solid {w.badge_colore}44; border-radius: 10px; padding: 14px 16px; min-height: 240px; display: flex; flex-direction: column; justify-content: space-between;">
                        <div>
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                <span style="font-size: 11px; font-weight: 700; color: {w.badge_colore}; background: {w.badge_colore}18; border: 1px solid {w.badge_colore}44; border-radius: 4px; padding: 2px 7px;">
                                    {w.severita}
                                </span>
                            </div>
                            <div style="font-size: 15px; font-weight: 700; color: {TEXT_COLOR}; margin-bottom: 4px;">{w.titolo}</div>
                            <div class="ft-tabular" style="font-size: 12px; font-weight: 600; color: {w.badge_colore}; margin-bottom: 8px;">{w.metrica_evidenza}</div>
                            <div style="font-size: 12px; color: {TEXT_SUBTLE}; line-height: 1.48; margin-bottom: 10px;">{w.descrizione}</div>
                        </div>
                        <div style="border-top: 1px solid {BORDER_COLOR}; padding-top: 8px; font-size: 11.5px; color: {TEXT_MUTED};">
                            <b style="color: {TEXT_COLOR};">Azione:</b> {w.impatto_operativo}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_vol_multipliers(tickers_key: tuple) -> dict:
    if not tickers_key:
        return {}
    df_tmp = pd.DataFrame({"ticker": list(tickers_key)})
    return default_container.quantitative_analytics_usecase.fetch_portfolio_volatility_multipliers(df_tmp)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_macro_regime_signals() -> dict:
    return default_container.quantitative_analytics_usecase.fetch_macro_regime_signals()


def _render_macro_stress_test_section(
    stress: MacroStressTestMetrics,
    audit: PortfolioAuditMetrics | None = None,
) -> None:
    hide = is_privacy_mode()

    st.markdown(
        """
        <div style="margin-bottom: 1rem;">
            <p style="color: #a1a1aa; font-size: 14px; margin-bottom: 0.5rem;">
                Modellazione deterministica degli scenari macroeconomici: analisi comparativa tra regimi espansivi favorevoli e stress test avversi (incluso il collasso del settore AI / bolla tecnologica) con analisi causale dei trigger, probabilità stimata e trasmissione sui singoli strumenti.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if stress.df_results.empty:
        st.info("Nessuna posizione disponibile per calcolare gli stress test macro.")
        return

    # Banner KPI a 4 card: Miglior Scenario, Soft Landing, Peggior Stress Test, Valore Atteso Prob.-Weighted
    col1, col2, col3, col4 = st.columns(4)

    # 1. Miglior Scenario Favorevole
    best_name = stress.best_scenario_name if stress.best_scenario_name else "Boom Produttività AI"
    col1.metric(
        "Miglior Scenario",
        f"{stress.best_scenario_gain_pct:+.1f}%",
        delta=f"{format_currency(stress.best_scenario_gain_euro, hide=hide)} | Upside",
        delta_color="normal",
        help=f"Massimo upside simulato: {best_name}.",
    )

    # 2. Soft Landing & Taglio Tassi (probabilità dinamica)
    row_soft = stress.df_results[stress.df_results["scenario"].str.contains("Soft Landing")]
    imp_soft_pct = float(row_soft["impatto_pct"].iloc[0]) if not row_soft.empty else 0.0
    imp_soft_eur = float(row_soft["impatto_euro"].iloc[0]) if not row_soft.empty else 0.0
    prob_soft = float(row_soft["probabilita_pct"].iloc[0]) if not row_soft.empty and "probabilita_pct" in row_soft.columns else 0.0
    col2.metric(
        "Soft Landing",
        f"{imp_soft_pct:+.1f}%",
        delta=f"{format_currency(imp_soft_eur, hide=hide)} | Prob. {prob_soft:.1f}%",
        delta_color="normal",
        help="Taglio tassi ordinato delle banche centrali, crescita moderata e allentamento delle condizioni finanziarie globali.",
    )

    # 3. Peggior Stress Test
    col3.metric(
        "Peggior Stress Test",
        f"{stress.worst_scenario_loss_pct:.1f}%",
        delta=f"{format_currency(stress.worst_scenario_loss_euro, hide=hide)} | Downside",
        delta_color="normal",
        help=f"Massimo drawdown simulato: {stress.worst_scenario_name}.",
    )

    # 4. Valore Atteso Pesato per Probabilità
    rapporto_asimm = abs(stress.best_scenario_gain_pct) / abs(stress.worst_scenario_loss_pct) if stress.worst_scenario_loss_pct != 0 else 1.0
    col4.metric(
        "Valore Atteso (Prob.)",
        f"{stress.expected_return_pct:+.2f}%",
        delta=f"{format_currency(stress.expected_return_euro, hide=hide)} | Asimm. {rapporto_asimm:.2f}x",
        delta_color="normal",
        help="Media ponderata degli impatti sugli 8 scenari usando le probabilità dinamiche normalizzate.",
    )

    st.markdown("<div style='margin-top: 0.6rem;'></div>", unsafe_allow_html=True)

    # Grafico 1: Probabilità Evento (%) e Ipotetico Guadagno / Perdita (%) affiancati sullo stesso scenario
    df_plot = stress.df_results.copy()
    df_plot["impatto_atteso_pct"] = (df_plot["impatto_pct"] * (df_plot["probabilita_pct"] / 100.0)).round(2)
    df_plot = df_plot.sort_values(by="impatto_pct", ascending=True)

    fig_base = make_subplots(
        rows=1,
        cols=2,
        shared_yaxes=True,
        column_widths=[0.40, 0.60],
        horizontal_spacing=0.05,
        subplot_titles=("1. Probabilità Evento (%)", "2. Ipotetico Guadagno / Perdita (%)"),
    )

    fig_base.add_trace(
        go.Bar(
            y=df_plot["scenario"],
            x=df_plot["probabilita_pct"].round(2),
            orientation="h",
            marker_color="#3b82f6",
            text=df_plot["probabilita_pct"].apply(lambda p: f"{p:.1f}%"),
            textposition="auto",
            hovertemplate="<b>%{y}</b><br>Probabilità: %{x:.1f}%<extra></extra>",
        ),
        row=1,
        col=1,
    )

    raw_colors = [COLOR_SUCCESS if x >= 0 else COLOR_DANGER for x in df_plot["impatto_pct"]]
    fig_base.add_trace(
        go.Bar(
            y=df_plot["scenario"],
            x=df_plot["impatto_pct"].round(2),
            orientation="h",
            marker_color=raw_colors,
            text=(
                df_plot.apply(lambda r: f"{r['impatto_pct']:+.2f}% ({r['impatto_euro']:+,.0f} €)", axis=1)
                if not hide
                else ["••••%"] * len(df_plot)
            ),
            textposition="auto",
            hovertemplate="<b>%{y}</b><br>Guadagno/Perdita: %{x:+.2f}%<extra></extra>",
        ),
        row=1,
        col=2,
    )

    fig_base.update_layout(
        **{**PLOTLY_LAYOUT, "margin": dict(l=250, r=25, t=45, b=30)},
        height=390,
        showlegend=False,
    )
    fig_base.update_xaxes(title_text="Probabilità (%)", gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, row=1, col=1)
    fig_base.update_xaxes(title_text="Impatto Puro (%)", gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, row=1, col=2)
    fig_base.update_yaxes(gridcolor=GRID_COLOR)
    style_plotly_figure(fig_base, height=390)
    st.plotly_chart(fig_base, width="stretch")

    # Grafico 2: Solo la moltiplicazione Probabilità × Effetto (Valore Atteso)
    df_w = df_plot.sort_values(by="impatto_atteso_pct", ascending=True)
    w_colors = [COLOR_SUCCESS if x >= 0 else COLOR_DANGER for x in df_w["impatto_atteso_pct"]]
    fig_weighted = go.Figure(
        go.Bar(
            y=df_w["scenario"],
            x=df_w["impatto_atteso_pct"],
            orientation="h",
            marker_color=w_colors,
            text=(
                df_w.apply(lambda r: f"{r['impatto_atteso_pct']:+.2f}% ({r['impatto_atteso_euro']:+,.0f} €)", axis=1)
                if not hide
                else ["••••%"] * len(df_w)
            ),
            textposition="auto",
            hovertemplate="<b>%{y}</b><br>Probabilità × Effetto: %{x:+.2f}%<extra></extra>",
        )
    )
    fig_weighted.update_layout(
        **{**PLOTLY_LAYOUT, "margin": dict(l=250, r=25, t=40, b=30)},
        height=360,
        showlegend=False,
        title=dict(
            text="3. Valore Atteso per Scenario (Probabilità × Effetto)",
            font=dict(size=14, color=TEXT_COLOR),
        ),
        xaxis=dict(
            title="Impatto Atteso Ponderato (%)",
            gridcolor=GRID_COLOR,
            zerolinecolor=GRID_COLOR,
        ),
        yaxis=dict(gridcolor=GRID_COLOR),
    )
    style_plotly_figure(fig_weighted, height=360)
    st.plotly_chart(fig_weighted, width="stretch")

    # Confronto diretto tra impatto positivo atteso e impatto negativo atteso
    df_pos = df_w[df_w["impatto_pct"] > 0]
    df_neg = df_w[df_w["impatto_pct"] < 0]
    pos_exp_pct = round(float(df_pos["impatto_atteso_pct"].sum()), 2)
    pos_exp_eur = round(float(df_pos["impatto_atteso_euro"].sum()), 2)
    pos_prob = round(float(df_pos["probabilita_pct"].sum()), 1)
    neg_exp_pct = round(float(df_neg["impatto_atteso_pct"].sum()), 2)
    neg_exp_eur = round(float(df_neg["impatto_atteso_euro"].sum()), 2)
    neg_prob = round(float(df_neg["probabilita_pct"].sum()), 1)
    net_exp_pct = round(pos_exp_pct + neg_exp_pct, 2)
    net_exp_eur = round(pos_exp_eur + neg_exp_eur, 2)
    ratio_pn = round(abs(pos_exp_eur) / abs(neg_exp_eur), 2) if neg_exp_eur != 0 else 1.0

    with st.container(border=True):
        st.markdown("**Confronto Diretto: Impatto Positivo vs Negativo Possibile**")
        bc1, bc2, bc3 = st.columns(3)
        bc1.metric(
            "Guadagno Atteso (Scenari Positivi)",
            f"{pos_exp_pct:+.2f}%",
            delta=f"{format_currency(pos_exp_eur, hide=hide)} | Prob. totale {pos_prob:.1f}%",
            delta_color="normal",
        )
        bc2.metric(
            "Perdita Attesa (Scenari Negativi)",
            f"{neg_exp_pct:+.2f}%",
            delta=f"{format_currency(neg_exp_eur, hide=hide)} | Prob. totale {neg_prob:.1f}%",
            delta_color="normal",
        )
        bc3.metric(
            "Bilancio Netto (Positivi vs Negativi)",
            f"{net_exp_pct:+.2f}%",
            delta=f"{format_currency(net_exp_eur, hide=hide)} | Rapporto {ratio_pn:.2f}x",
            delta_color="normal",
        )

    st.markdown("<div style='margin-top: 0.8rem;'></div>", unsafe_allow_html=True)

    # Selezione rapida ad un clic degli scenari con spiegazione chiara dei fattori reali
    st.markdown("**Fattori Trainanti & Impatto per Strumento**")
    scenarios_list = getattr(stress, "scenarios_detail", [])
    if scenarios_list:
        short_labels = {
            "ai_productivity_boom": "📈 Boom AI",
            "soft_landing": "🌤️ Soft Landing",
            "infra_supercycle": "🏗️ Infra",
            "ai_bubble_burst": "💥 Bolla AI",
            "global_recession": "📉 Recessione",
            "stagflation": "🔥 Stagflazione",
            "monetary_tightening": "🏦 Stretta +150",
            "credit_crunch": "💳 Credit Crunch",
        }
        plain_factors = {
            "ai_productivity_boom": (
                "- **Catena dei fattori:** la domanda di semiconduttori e chip di calcolo alimenta la costruzione di nuovi data center; "
                "l'adozione concreta di software AI nelle aziende trasforma gli investimenti in ricavi ricorrenti e margini più alti.\n"
                "- **Effetto sul portafoglio:** il comparto tecnologico guida i rialzi seguito dall'azionario globale e dai produttori asiatici di hardware nei mercati emergenti; "
                "infrastrutture, sanità e obbligazioni seguono in modo più moderato grazie a un clima economico espansivo.\n"
                "- **Segnali da osservare:** trimestrali dei produttori di chip e cloud, ordini di server e spesa IT delle imprese."
            ),
            "soft_landing": (
                "- **Catena dei fattori:** l'inflazione scende stabilmente verso l'obiettivo del 2% mentre il lavoro e i consumi reggono; "
                "le banche centrali (BCE e FED) possono tagliare i tassi in modo ordinato, riducendo il costo di mutui, prestiti e rifinanziamenti.\n"
                "- **Effetto sul portafoglio:** il credito meno caro e un dollaro più disteso favoriscono soprattutto i mercati emergenti, le infrastrutture ad alto capitale "
                "e le obbligazioni societarie; l'azionario globale sale in modo diffuso.\n"
                "- **Segnali da osservare:** dati mensili sull'inflazione, decisioni ufficiali sui tassi BCE/FED e tenuta dell'occupazione."
            ),
            "infra_supercycle": (
                "- **Catena dei fattori:** l'enorme fabbisogno elettrico dei data center AI e la transizione energetica spingono governi e grandi aziende "
                "a finanziare il potenziamento di reti elettriche, reti idriche e trasporti con contratti pluriennali a tariffe regolate.\n"
                "- **Effetto sul portafoglio:** le infrastrutture fisiche ottengono il beneficio diretto maggiore grazie a flussi di cassa protetti e contratti garantiti; "
                "tecnologia e azionario globale beneficiano dell'indotto industriale.\n"
                "- **Segnali da osservare:** piani pubblici per le reti elettriche, accordi di fornitura energetica per data center e spesa in opere fisiche."
            ),
            "ai_bubble_burst": (
                "- **Catena dei fattori:** le aziende spendono cifre enormi in chip, server e data center, ma i ricavi dai servizi AI crescono molto più lentamente del previsto; "
                "il mercato ridimensiona le aspettative e le imprese rinviano o tagliano gli ordini hardware.\n"
                "- **Effetto sul portafoglio:** i titoli tecnologici più cari subiscono le vendite più forti e trascinano al ribasso l'azionario globale (molto esposto alle grandi tech USA) "
                "e i fornitori asiatici; sanità, infrastrutture essenziali e obbligazioni a breve termine ammortizzano la discesa.\n"
                "- **Segnali da osservare:** tagli alle stime di investimento dei colossi cloud, rallentamento degli ordini di GPU e margini software deludenti."
            ),
            "global_recession": (
                "- **Catena dei fattori:** consumi di famiglie e imprese si fermano contemporaneamente in più aree geografiche, cresce la disoccupazione "
                "e le banche diventano molto prudenti nel concedere nuovi prestiti.\n"
                "- **Effetto sul portafoglio:** calano tutte le azioni cicliche, con maggiore impatto sui mercati emergenti (legati alle esportazioni) e sulla tecnologia; "
                "sanità, servizi essenziali e credito a breve durata perdono meno rispetto alla media azionaria.\n"
                "- **Segnali da osservare:** calo prolungato degli ordini industriali, aumento dei licenziamenti e restrizione del credito bancario."
            ),
            "stagflation": (
                "- **Catena dei fattori:** rincari improvvisi di petrolio, gas e trasporti (o nuovi dazi commerciali) alzano i costi di produzione "
                "mentre l'economia rallenta; le banche centrali mantengono i tassi alti per frenare i prezzi invece di sostenere la crescita.\n"
                "- **Effetto sul portafoglio:** costi energetici elevati e consumi deboli comprimono gli utili di tecnologia, emergenti e aziende industriali; "
                "le infrastrutture regolate reggono meglio perché possono adeguare tariffe e pedaggi all'inflazione.\n"
                "- **Segnali da osservare:** prezzi di petrolio e gas in forte salita, blocchi sulle rotte commerciali e inflazione persistente con crescita ferma."
            ),
            "monetary_tightening": (
                "- **Catena dei fattori:** prezzi dei servizi e salari continuano a crescere sopra il livello desiderato, costringendo le banche centrali "
                "a nuovi rialzi dei tassi di interesse (+150 bps) per raffreddare l'economia.\n"
                "- **Effetto sul portafoglio:** il denaro più caro penalizza soprattutto i titoli tecnologici (i cui utili futuri valgono meno con tassi alti), "
                "i mercati emergenti indebitati in dollari e i prezzi delle obbligazioni esistenti.\n"
                "- **Segnali da osservare:** riaccelerazione dell'inflazione di base, crescita salariale sostenuta e comunicati restrittivi di BCE e FED."
            ),
            "credit_crunch": (
                "- **Catena dei fattori:** le aziende molto indebitate faticano a rinnovare i prestiti in scadenza ai tassi correnti; "
                "aumenta il timore di mancati pagamenti sul debito ad alto rendimento (High Yield) e gli investitori chiedono interessi molto più alti per prestare denaro.\n"
                "- **Effetto sul portafoglio:** le obbligazioni High Yield perdono valore in modo diretto insieme ai mercati emergenti; "
                "sanità e infrastrutture essenziali con cassa stabile restano i comparti più difensivi.\n"
                "- **Segnali da osservare:** aumento dei fallimenti aziendali, allargamento della differenza di rendimento tra bond rischiosi e titoli di Stato."
            ),
        }
        pill_map = {
            f"{short_labels.get(s.scenario_id, s.nome[:18])} ({s.probabilita_condizionata_pct:.0f}%)": s
            for s in scenarios_list
        }
        pill_keys = list(pill_map.keys())
        selected_pill = st.pills(
            "Scenario da analizzare:",
            pill_keys,
            default=pill_keys[0],
            key="macro_stress_pills",
        )
        s_obj = pill_map[selected_pill] if selected_pill in pill_map else scenarios_list[0]
        is_pos = s_obj.impatto_pct >= 0
        weighted_pct = round(s_obj.impatto_pct * (s_obj.probabilita_condizionata_pct / 100.0), 2)
        weighted_eur = round(getattr(s_obj, "expected_impact_euro", s_obj.impatto_euro * (s_obj.probabilita_condizionata_pct / 100.0)), 2)

        with st.container(border=True):
            h_col1, h_col2 = st.columns([3.5, 1.0])
            with h_col1:
                st.markdown(f"#### {s_obj.nome}")
            with h_col2:
                st.caption(f"Regime: **{getattr(s_obj, 'regime', 'Macro')}**")

            col_s1, col_s2, col_s3, col_s4 = st.columns(4)
            col_s1.metric(
                "Shock Puro (100%)",
                f"{s_obj.impatto_pct:+.2f}%",
                delta=format_currency(s_obj.impatto_euro, hide=hide),
                delta_color="normal" if is_pos else "inverse",
            )
            col_s2.metric(
                "Probabilità Stimata",
                f"{s_obj.probabilita_condizionata_pct:.2f}%",
                delta=s_obj.probabilita_label,
                delta_color="off",
            )
            col_s3.metric(
                "Effetto × Probabilità",
                f"{weighted_pct:+.2f}%",
                delta=format_currency(weighted_eur, hide=hide),
                delta_color="normal" if is_pos else "inverse",
            )
            col_s4.metric(
                "Asset Guida",
                s_obj.asset_piu_colpito.split(" ")[0] if s_obj.asset_piu_colpito else "-",
                delta=s_obj.asset_piu_colpito,
                delta_color="off",
            )

            st.markdown(plain_factors.get(s_obj.scenario_id, getattr(s_obj, "dinamica_macro", "")))

            if getattr(s_obj, "dettaglio_calcolo", None):
                df_calc = pd.DataFrame(s_obj.dettaglio_calcolo)
                df_calc["Valore Atteso (€)"] = (df_calc["delta_euro"] * (s_obj.probabilita_condizionata_pct / 100.0)).round(2)
                df_show = pd.DataFrame({
                    "Ticker": df_calc["ticker"],
                    "Fattore": df_calc["fattore"] if "fattore" in df_calc.columns else "-",
                    "Valore Attuale": df_calc["valore_pre"].apply(lambda v: format_currency(v, hide=hide)),
                    "Shock (%)": df_calc["shock_pct"].apply(lambda v: f"{round(float(v), 2):+.2f}%"),
                    "Impatto Puro (€)": df_calc["delta_euro"].apply(lambda v: format_currency(v, hide=hide)),
                    "Effetto × Prob. (€)": df_calc["Valore Atteso (€)"].apply(lambda v: format_currency(v, hide=hide)),
                })
                st.dataframe(df_show, use_container_width=True, hide_index=True)

        with st.expander("📊 Tabella Comparativa Completa (8 Scenari)", expanded=False):
            df_transp = stress.df_results[[
                "scenario", "regime", "probabilita_pct", "impatto_pct", "impatto_euro", "impatto_atteso_euro"
            ]].copy()
            df_transp["eff_x_prob_pct"] = (df_transp["impatto_pct"] * (df_transp["probabilita_pct"] / 100.0)).round(2)
            df_transp["probabilita_pct"] = df_transp["probabilita_pct"].round(2)
            df_transp["impatto_pct"] = df_transp["impatto_pct"].round(2)
            df_transp["impatto_euro"] = df_transp["impatto_euro"].round(2)
            df_transp["impatto_atteso_euro"] = df_transp["impatto_atteso_euro"].round(2)
            df_transp = df_transp[[
                "scenario", "regime", "probabilita_pct", "impatto_pct", "eff_x_prob_pct", "impatto_atteso_euro"
            ]]
            df_transp.columns = [
                "Scenario", "Regime", "Probabilità (%)", "Shock Puro (%)", "Effetto × Prob. (%)", "Effetto × Prob. (€)"
            ]
            if hide:
                df_transp["Effetto × Prob. (€)"] = "•••• €"
            st.dataframe(df_transp, use_container_width=True, hide_index=True)
    else:
        with st.expander("🔎 Scomposizione Analitica per Singolo Strumento"):
            for _, row in stress.df_results.iterrows():
                st.markdown(f"**{row['scenario']}** — Impatto Totale: **{row['impatto_pct']:.2f}%** ({format_currency(row['impatto_euro'], hide=hide)})")
                st.caption(row["dettagli"])

    if audit is not None and not audit.df_holdings.empty:
        with st.expander("🎛️ Simulatore What-If Personalizzato (Shock Dinamici)", expanded=False):
            wc1, wc2, wc3, wc4 = st.columns(4)
            with wc1:
                sh_eq = st.slider("Azionario / Tech (%)", min_value=-50, max_value=50, value=-15, step=1, key="wi_eq")
            with wc2:
                sh_def = st.slider("Infrastrutture / Difensivi (%)", min_value=-40, max_value=40, value=-5, step=1, key="wi_def")
            with wc3:
                sh_bond = st.slider("Obbligazionario / Credito (%)", min_value=-30, max_value=30, value=-3, step=1, key="wi_bond")
            with wc4:
                sh_alt = st.slider("Crypto / Materie Prime (%)", min_value=-60, max_value=60, value=-20, step=1, key="wi_alt")

            factor_bucket_shock = {
                "tech_ai": sh_eq / 100.0,
                "global_equity": sh_eq / 100.0,
                "emerging": sh_eq / 100.0,
                "infra_utility": sh_def / 100.0,
                "healthcare_defensive": sh_def / 100.0,
                "high_yield_credit": sh_bond / 100.0,
                "gov_bond_ig": sh_bond / 100.0,
                "crypto": sh_alt / 100.0,
                "commodities": sh_alt / 100.0,
            }
            wi_rows = []
            wi_delta_tot = 0.0
            for _, h in audit.df_holdings.iterrows():
                t = str(h["ticker"]).strip().upper()
                fac = QuantitativeAnalyticsUseCase.classify_instrument_factor(
                    t, nome=str(h.get("nome", "")), asset_class=str(h.get("asset_class", ""))
                )
                s_pct = factor_bucket_shock.get(fac, sh_eq / 100.0)
                val_pre = float(h["valore_mercato"])
                delta_v = val_pre * s_pct
                wi_delta_tot += delta_v
                wi_rows.append({
                    "Ticker": t,
                    "Fattore": fac,
                    "Valore Attuale": format_currency(val_pre, hide=hide),
                    "Shock (%)": f"{s_pct * 100:+.1f}%",
                    "Impatto (€)": format_currency(delta_v, hide=hide),
                })
            wi_pct_tot = (wi_delta_tot / audit.total_valore_mercato * 100.0) if audit.total_valore_mercato > 0 else 0.0
            st.metric(
                "Impatto Simulato sul Portafoglio",
                f"{wi_pct_tot:+.2f}%",
                delta=format_currency(wi_delta_tot, hide=hide),
                delta_color="normal",
            )
            st.dataframe(pd.DataFrame(wi_rows), use_container_width=True, hide_index=True)


def _render_pac_rebalancing_section(
    usecase: QuantitativeAnalyticsUseCase,
) -> None:
    hide = is_privacy_mode()

    st.markdown(
        """
        <div style="margin-bottom: 1rem;">
            <p style="color: #a1a1aa; font-size: 14px; margin-bottom: 0.5rem;">
                Framework di Ribilanciamento Personalizzabile: definisci i pesi target di portafoglio o seleziona una strategia strategica. L'algoritmo calcola in tempo reale la ripartizione del PAC mensile per convergere ai pesi desiderati.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 1. Configurazione Strategia Target e Parametri Utente
    col_strat, col_budget, col_mode = st.columns([1.8, 1.2, 1.5])

    with col_strat:
        strategie_disponibili = [
            "1. Core-Satellite Globale (SWDA 50%, WITS 15%, EIMI 15%, WHCS 10%, XIFE 5%, HYS 5%)",
            "2. Prudenziale Anti-Bolla AI (SWDA 45%, WHCS 20%, XIFE 15%, EIMI 10%, HYS 10%, WITS 0%)",
            "3. Equipesata (Equal Weight 16,7% su tutti i 6 asset)",
            "4. Allocazione Personalizzata (Imposta i pesi manualmente)",
        ]
        strat_scelta = st.selectbox(
            "Seleziona Strategia di Allocazione Target:",
            strategie_disponibili,
            index=0,
            key="pac_strat_select",
        )

    with col_budget:
        budget_pac = st.number_input(
            "Budget PAC Mensile (€):",
            min_value=50.0,
            max_value=3000.0,
            value=350.0,
            step=50.0,
            help="Importo totale da destinare mensilmente all'acquisto di quote.",
        )

    with col_mode:
        modalita_rebal = st.radio(
            "Modalità di Esecuzione:",
            ["Solo Cash-Flow (Consigliata: zero vendite, zero tasse)", "Ribilanciamento Completo (con Vendite)"],
            index=0,
            key="pac_mode_radio",
        )

    allow_sales = "con Vendite" in modalita_rebal

    # Definizione Pesi Target in base alla scelta dell'utente
    if "1. Core-Satellite" in strat_scelta:
        target_weights = {
            "SWDA": 0.50, "WITS": 0.15, "EIMI": 0.15,
            "WHCS": 0.10, "XIFE": 0.05, "HYS": 0.05,
        }
        nome_strategia = "Core-Satellite Globale"
    elif "2. Prudenziale Anti-Bolla" in strat_scelta:
        target_weights = {
            "SWDA": 0.45, "WHCS": 0.20, "XIFE": 0.15,
            "EIMI": 0.10, "HYS": 0.10, "WITS": 0.00,
        }
        nome_strategia = "Prudenziale Anti-Bolla AI"
    elif "3. Equipesata" in strat_scelta:
        target_weights = {
            "SWDA": 1/6, "WITS": 1/6, "EIMI": 1/6,
            "WHCS": 1/6, "XIFE": 1/6, "HYS": 1/6,
        }
        nome_strategia = "Equipesata (Equal Weight)"
    else:
        # Allocazione Personalizzata tramite slider interattivi
        nome_strategia = "Allocazione Personalizzata"
        with st.expander("⚙️ Personalizza i Pesi Target per Ciascun Titolo (%):", expanded=True):
            st.caption("Regola la quota percentuale desiderata per ciascuno strumento. I valori vengono automaticamente normalizzati a somma 100%.")
            c_s1, c_s2, c_s3 = st.columns(3)
            with c_s1:
                w_swda = st.slider("SWDA (MSCI World Core)", 0, 80, 45, 5, key="w_swda")
                w_wits = st.slider("WITS (Info Tech ESG)", 0, 50, 10, 5, key="w_wits")
            with c_s2:
                w_eimi = st.slider("EIMI (Emerging Markets)", 0, 50, 15, 5, key="w_eimi")
                w_whcs = st.slider("WHCS (Health Care)", 0, 50, 10, 5, key="w_whcs")
            with c_s3:
                w_xife = st.slider("XIFE (Infrastructure)", 0, 40, 10, 5, key="w_xife")
                w_hys = st.slider("HYS (High Yield ST)", 0, 40, 10, 5, key="w_hys")

            tot_raw = w_swda + w_wits + w_eimi + w_whcs + w_xife + w_hys
            if tot_raw > 0:
                target_weights = {
                    "SWDA": w_swda / tot_raw,
                    "WITS": w_wits / tot_raw,
                    "EIMI": w_eimi / tot_raw,
                    "WHCS": w_whcs / tot_raw,
                    "XIFE": w_xife / tot_raw,
                    "HYS": w_hys / tot_raw,
                }
            else:
                target_weights = {"SWDA": 0.50, "WITS": 0.15, "EIMI": 0.15, "WHCS": 0.10, "XIFE": 0.05, "HYS": 0.05}

    reb = usecase.fineco_pac_rebalancing_plan(
        monthly_pac=float(budget_pac),
        target_weights=target_weights,
        allow_sales=allow_sales,
        strategy_name=nome_strategia,
    )

    if reb.df_rebalance.empty:
        st.info("Nessuna posizione disponibile per calcolare il piano di ribilanciamento.")
        return

    st.markdown("<div style='margin-top: 1rem;'></div>", unsafe_allow_html=True)

    # 2. KPI Banner con metriche calcolate in tempo reale
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        "Strategia Selezionata",
        reb.strategia_nome,
        delta=f"Budget: {format_currency(budget_pac, hide=hide)} / mese",
        delta_color="off",
        help="Strategia di allocazione target e budget mensile impostati dall'utente.",
    )
    col2.metric(
        "Asset Principale da Accumulare",
        reb.top_deficit_ticker,
        delta=f"Deficit: {format_currency(reb.top_deficit_euro, hide=hide)}",
        delta_color="normal",
        help="Strumento finanziario con il maggior divario da colmare rispetto al target desiderato.",
    )
    col3.metric(
        "Mesi Stimati per il Pareggio",
        f"{reb.mesi_stimati_pareggio} mesi" if reb.mesi_stimati_pareggio > 0 else "Allineato",
        delta=f"Deficit totale: {format_currency(reb.totale_deficit_euro, hide=hide)}",
        delta_color="off",
        help="Stima dei mesi necessari per colmare i deficit di portafoglio al ritmo del budget mensile indicato.",
    )
    if not allow_sales:
        col4.metric(
            "Tax Drag & Spese Risparmiate",
            format_currency(reb.tax_drag_risparmiato + reb.commissioni_vendita_risparmiate, hide=hide),
            delta="Zero vendite a mercato",
            delta_color="normal",
            help="Imposta del 26% sulle plusvalenze e ticket di negoziazione da 2,95 € preservati grazie al ribilanciamento via soli acquisti.",
        )
    else:
        col4.metric(
            "Costo Fiscale & Negoziazione",
            format_currency(reb.tax_drag_risparmiato + reb.commissioni_vendita_risparmiate, hide=hide),
            delta="In caso di vendita totale",
            delta_color="inverse",
            help="Stima del tax drag del 26% e delle commissioni fisse in caso di vendita immediata delle eccedenze.",
        )

    st.markdown("<div style='margin-top: 1.2rem;'></div>", unsafe_allow_html=True)

    # 3. Tabella Matrice di Ribilanciamento Personalizzata
    st.markdown("**Matrice di Allocazione Dettagliata per Strumento**")
    df_reb_view = reb.df_rebalance[[
        "ticker", "nome", "peso_attuale_pct", "peso_target_pct", "delta_pct",
        "azione_consigliata", "pac_mensile_euro", "quota_pac_pct"
    ]].copy()

    st.dataframe(
        df_reb_view.rename(columns={
            "ticker": "Ticker",
            "nome": "Strumento",
            "peso_attuale_pct": "Peso Attuale %",
            "peso_target_pct": "Peso Target %",
            "delta_pct": "Delta %",
            "azione_consigliata": "Azione Operativa",
            "pac_mensile_euro": "Assegnazione PAC (€)",
            "quota_pac_pct": "Quota PAC %",
        }).style.format({
            "Peso Attuale %": lambda v: f"{v:.1f}%",
            "Peso Target %": lambda v: f"{v:.1f}%",
            "Delta %": lambda v: f"{v:+.1f}%",
            "Assegnazione PAC (€)": lambda v: format_currency(v, hide=hide),
            "Quota PAC %": lambda v: f"{v:.1f}%",
        }),
        use_container_width=True,
        hide_index=True,
    )


def _render_solvency_and_debts_section(
    usecase: QuantitativeAnalyticsUseCase,
    df_tx: pd.DataFrame,
) -> None:
    hide = is_privacy_mode()

    st.markdown(
        """
        <div style="margin-bottom: 1rem;">
            <p style="color: #a1a1aa; font-size: 14px; margin-bottom: 0.5rem;">
                Quadro di solvibilità patrimoniale e gestione debiti: debito di 5.000 € trattato come leva destinata al PAC, copertura dal portafoglio, quota di capitale finanziata a debito e monitoraggio della runway a VaR.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Estrazione snapshot consolidato tramite calculate_net_worth_usecase
    snap = default_container.net_worth_usecase.get_current_snapshot("2026")
    risk_metrics = usecase.analyze_cash_risk_and_runway(df_tx)

    attivo_lordo = (
        snap.liquidita_attuale
        + snap.investimenti_totali
        + snap.investimenti_materiali
        + snap.crediti_attivi_residui
    )
    debito_prestiti = snap.debiti_passivi_residui
    patrimonio_netto_reale = snap.patrimonio_netto_totale

    costo_inv = snap.investimenti_costo if snap.investimenti_costo is not None else snap.investimenti_totali
    valore_inv = snap.investimenti_totali
    quota_a_debito = min(debito_prestiti, costo_inv)
    capitale_proprio = costo_inv - quota_a_debito
    quota_leva_pct = float(quota_a_debito / costo_inv * 100) if costo_inv > 0 else 0.0
    copertura_x = float(valore_inv / debito_prestiti) if debito_prestiti > 0 else 0.0
    plus_su_proprio = valore_inv - costo_inv
    rendimento_proprio_pct = float(plus_su_proprio / capitale_proprio * 100) if capitale_proprio > 0 else 0.0

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric(
        "Attivo Lordo Totale",
        format_currency(attivo_lordo, hide=hide),
        help="Somma complessiva di liquidità, portafoglio titoli, beni materiali e crediti attivi.",
    )
    col2.metric(
        "Debito di Leva (PAC)",
        format_currency(debito_prestiti, hide=hide),
        delta=f"{quota_leva_pct:.0f}% del capitale investito" if not hide else "••••",
        delta_color="off",
        help="Prestito di 5.000 € contabilizzato a marzo 2025 e destinato all'avvio del piano di accumulo. Finanzia acquisti di quote, non spesa corrente.",
    )
    col3.metric(
        "Patrimonio Netto Reale",
        format_currency(patrimonio_netto_reale, hide=hide),
        delta="Attivo - Debito di leva",
        delta_color="off",
        help="Patrimonio netto effettivo: il portafoglio finanziato a debito compare nell'attivo, il prestito nel passivo.",
    )
    col4.metric(
        "Copertura Debito",
        f"{copertura_x:.2f}x" if not hide else "••••",
        delta="Portafoglio > debito" if copertura_x >= 1 else "Portafoglio < debito",
        delta_color="normal" if copertura_x >= 1 else "inverse",
        help="Valore di mercato del portafoglio diviso il debito residuo. Sopra 1x il prestito è interamente coperto dagli asset che ha generato.",
    )
    col5.metric(
        "Runway Black Swan (VaR)",
        f"{risk_metrics.runway_black_swan_mesi:.1f} mesi",
        help="Mesi di autonomia a entrate zero con spesa mensile al livello critico del Value at Risk (560 €/m).",
    )

    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
    st.subheader("Leva Finanziaria sul Piano di Accumulo")
    lv1, lv2, lv3, lv4 = st.columns(4)
    lv1.metric("Capitale Investito (costo)", format_currency(costo_inv, hide=hide))
    lv2.metric("Quota a Debito", format_currency(quota_a_debito, hide=hide), f"{quota_leva_pct:.1f}%" if not hide else "••••", delta_color="off")
    lv3.metric("Capitale Proprio", format_currency(capitale_proprio, hide=hide))
    lv4.metric(
        "Rendimento Proprio",
        f"{rendimento_proprio_pct:+.1f}%" if not hide else "••••",
        delta=format_currency(plus_su_proprio, hide=hide, show_sign=True),
        delta_color="normal" if plus_su_proprio >= 0 else "inverse",
        help="Plusvalenza non realizzata del portafoglio divisa per il solo capitale proprio versato. La leva amplifica il risultato su questa base.",
    )
    st.caption(
        "Il costo del prestito (tasso, rata, scadenza) non risulta registrato nel database. "
        "Senza questi dati il rendimento mostrato è lordo: il portafoglio crea valore netto solo se il suo rendimento supera il costo effettivo del debito."
    )

    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)

    col_chart, col_mad = st.columns([1.5, 1], gap="medium")

    with col_chart:
        # Curva di De-Cumulo Liquidita
        df_scen = risk_metrics.df_runway_scenarios
        fig_runway = go.Figure()

        fig_runway.add_trace(
            go.Scatter(
                x=df_scen["mese_futuro"],
                y=df_scen["scenario_base"],
                mode="lines",
                name="Scenario Base",
                line=dict(color=COLOR_PRIMARY, width=2.5),
                hovertemplate="Mese +%{x}: " + ("•••• €" if hide else "%{y:,.2f} €") + "<extra></extra>",
            )
        )
        fig_runway.add_trace(
            go.Scatter(
                x=df_scen["mese_futuro"],
                y=df_scen["scenario_severe_cut"],
                mode="lines",
                name="Severe Cut (-70% Ricavi)",
                line=dict(color=COLOR_WARNING, width=2.5, dash="dash"),
                hovertemplate="Mese +%{x}: " + ("•••• €" if hide else "%{y:,.2f} €") + "<extra></extra>",
            )
        )
        fig_runway.add_trace(
            go.Scatter(
                x=df_scen["mese_futuro"],
                y=df_scen["scenario_black_swan"],
                mode="lines",
                name="Black Swan (Entrate 0, VaR 95%)",
                line=dict(color=COLOR_DANGER, width=2.5, dash="dot"),
                hovertemplate="Mese +%{x}: " + ("•••• €" if hide else "%{y:,.2f} €") + "<extra></extra>",
            )
        )

        fig_runway.add_hline(
            y=float(debito_prestiti),
            line_dash="dash",
            line_color=COLOR_DANGER,
            annotation_text="Debito di leva (5.000 €)" if not hide else "Debito di leva",
            annotation_position="bottom right",
            annotation_font=dict(color=COLOR_DANGER, size=11),
        )

        fig_runway.update_layout(
            **{**PLOTLY_LAYOUT, "margin": dict(l=30, r=30, t=30, b=30)},
            height=340,
            title=dict(
                text="De-Cumulo Liquidità e Preservazione del Capitale a 36 Mesi",
                font=dict(size=13, color=TEXT_COLOR),
            ),
            xaxis=dict(title="Mesi Futuri", gridcolor=GRID_COLOR),
            yaxis=dict(title="Liquidità (€)", gridcolor=GRID_COLOR, showticklabels=not hide),
            legend=dict(orientation="h", y=1.02, x=1, font=dict(size=10)),
        )
        style_plotly_figure(fig_runway, height=340)
        st.plotly_chart(fig_runway, use_container_width=True)

    with col_mad:
        # Econometria e Outlier
        anom = usecase.analyze_time_series_and_outliers(df_tx)
        elast = usecase.analyze_lifestyle_elasticity(df_tx)

        st.markdown("**Parametri Econometrici di Spesa**")
        st.markdown(
            f"""
            * **Elasticità Spesa-Reddito ($\\mathbf{{\\beta}}$):** `{elast.beta_elasticita:.3f}` ({elast.classification})
            * **Propensione Marginale Risparmio:** `{elast.mps * 100:.1f}%` di ogni euro marginale salvaguardato
            * **Value at Risk Uscite ($\\mathbf{{VaR_{{95\\%}}}}$):** `{format_currency(risk_metrics.var_95, hide=hide)}` / mese
            * **Spesa Mediana Storica:** `{format_currency(risk_metrics.spesa_mediana_mensile, hide=hide)}` / mese
            * **Mesi Fuori Norma (MAD Mod-Z > 3):** `{len(anom.outlier_months)} mesi` identificati
            """
        )
        st.caption("Le partite familiari interne sono state disaccoppiate dai crediti finanziari verso terzi, preservando la quadratura tra cassa effettiva e partitario.")

    st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
    st.info(
        "💡 **Ripartizione Operativa della Cassa:** La suddivisione per singolo conto bancario e contante, "
        "il grafico a ciambella interattivo e lo strumento di allineamento saldi (✏️) sono centralizzati "
        "nella scheda **📈 Panoramica & Liquidità** per una visione contabile unificata."
    )


def render_analytics_tab(df_tx: pd.DataFrame) -> None:
    """
    Punto di ingresso principale per la scheda Intelligence Quantitativa & Modelli.
    """
    if df_tx.empty:
        st.info("Nessuna transazione contabile disponibile per elaborare i modelli quantitativi.")
        return

    usecase: QuantitativeAnalyticsUseCase = default_container.quantitative_analytics_usecase

    audit_metrics = usecase.audit_portfolio_quant()
    tickers_key = tuple(sorted(audit_metrics.df_holdings["ticker"].astype(str).tolist())) if not audit_metrics.df_holdings.empty else ()
    vol_mults = _cached_vol_multipliers(tickers_key)
    regime_signals = _cached_macro_regime_signals()
    stress_metrics = usecase.macro_stress_test_portfolio(
        audit=audit_metrics,
        vol_multipliers=vol_mults,
        regime_signals=regime_signals,
    )

    tab_audit, tab_stress, tab_pac, tab_solvency = st.tabs([
        "🏛️ Portfolio Audit",
        "⚡ Macro Stress Test",
        "🎯 Ribilanciamento PAC",
        "🛡️ Solvibilità & Debiti",
    ])

    with tab_audit:
        _render_portfolio_audit_section(audit_metrics)

    with tab_stress:
        _render_macro_stress_test_section(stress_metrics, audit=audit_metrics)

    with tab_pac:
        _render_pac_rebalancing_section(usecase)

    with tab_solvency:
        _render_solvency_and_debts_section(usecase, df_tx)
