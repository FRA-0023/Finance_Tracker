"""
Scheda Panoramica & Liquidita.
Visualizza lo stato persistente del mese corrente, la coda di approvazione ricorrenze,
la traiettoria progressiva del saldo di cassa, il bilancio per esercizio,
la composizione delle disponibilita liquide e i flussi mensili consolidati.
"""

from datetime import date
from decimal import Decimal
import html
from typing import Optional
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.container import default_container
from src.core.domain.models import TipologiaMovimento
from src.core.usecases.recurring_transactions_usecase import local_today
from src.ui.theme import (
    BG_CARD,
    BORDER_COLOR,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_DANGER,
    COLOR_WARNING,
    COLOR_PURPLE,
    COLOR_CYAN,
    GRID_COLOR,
    PLOTLY_LAYOUT,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_SUBTLE,
    currency_col_formatter,
    percentage_col_formatter,
    format_currency,
    is_privacy_mode,
    style_plotly_figure,
)

MESI_IT_NOMI = {
    "01": "Gennaio", "02": "Febbraio", "03": "Marzo", "04": "Aprile",
    "05": "Maggio", "06": "Giugno", "07": "Luglio", "08": "Agosto",
    "09": "Settembre", "10": "Ottobre", "11": "Novembre", "12": "Dicembre",
}


def compute_current_month_summary(
    df_tx: pd.DataFrame,
    df_op_inv: Optional[pd.DataFrame] = None,
    ref_date: Optional[date] = None,
) -> dict:
    """
    Calcola i totali consolidati del mese corrente (entrate, uscite, investimenti e saldo netto)
    applicando le stesse regole di classificazione dei KPI globali della dashboard.
    """
    today_dt = ref_date or local_today()
    month_key = today_dt.strftime("%Y-%m")
    month_label = f"{MESI_IT_NOMI.get(month_key[5:7], month_key[5:7])} {month_key[:4]}"

    if df_tx is not None and not df_tx.empty:
        df_m = df_tx[df_tx["data"].str.slice(0, 7) == month_key]
        entrate = float(df_m[df_m["tipologia"].isin(["entrata", "rimborso_credito"])]["importo"].sum())
        uscite = float(df_m[df_m["tipologia"].isin(["spesa", "beneficienza"])]["importo"].sum())
        inv_manuali = float(df_m[df_m["tipologia"] == "investimento"]["importo"].sum())
        n_movimenti = int(len(df_m))
    else:
        entrate = 0.0
        uscite = 0.0
        inv_manuali = 0.0
        n_movimenti = 0

    inv_broker = 0.0
    if df_op_inv is not None and not df_op_inv.empty:
        df_op_m = df_op_inv[
            (df_op_inv["data"].str.slice(0, 7) == month_key)
            & (df_op_inv["tipo_operazione"] == "acquisto")
        ]
        inv_broker = float(df_op_m["totale"].sum()) if not df_op_m.empty else 0.0

    investimenti = inv_manuali + inv_broker
    saldo_netto = entrate - uscite
    flusso_netto = saldo_netto - investimenti

    return {
        "month_key": month_key,
        "month_label": month_label,
        "entrate": round(entrate, 2),
        "uscite": round(uscite, 2),
        "investimenti": round(investimenti, 2),
        "saldo_netto": round(saldo_netto, 2),
        "flusso_netto": round(flusso_netto, 2),
        "n_movimenti": n_movimenti,
    }


def _render_persistent_monthly_status(
    df_tx: pd.DataFrame,
    df_op_inv: Optional[pd.DataFrame],
    pending_count: int,
    hide: bool,
) -> None:
    """Sezione compatta persistente con i totali consolidati del mese corrente."""
    summary = compute_current_month_summary(df_tx, df_op_inv=df_op_inv)

    pending_note = (
        f" · <b>{pending_count}</b> ricorrenz{'a' if pending_count == 1 else 'e'} in attesa (escluse dal saldo)"
        if pending_count > 0
        else ""
    )
    st.markdown(
        f"""
        <div style="display:flex; align-items:center; justify-content:space-between; background:{BG_CARD}; border:1px solid {BORDER_COLOR}; border-left:3px solid {COLOR_PRIMARY}; border-radius:9px; padding:8px 14px; margin-bottom:6px;">
            <span style="font-size:12.5px; font-weight:700; color:{TEXT_COLOR};">📅 Stato Mese Corrente: {summary['month_label']}</span>
            <span class="ft-tabular" style="font-size:11.5px; color:{TEXT_SUBTLE};">{summary['n_movimenti']} movimenti consolidati{pending_note}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_m1, c_m2, c_m3, c_m4 = st.columns(4)
    with c_m1:
        st.metric(
            "Entrate Mese",
            format_currency(summary["entrate"], hide=hide),
            help="Entrate e rimborsi credito consolidati nel mese corrente.",
        )
    with c_m2:
        st.metric(
            "Uscite Mese",
            format_currency(summary["uscite"], hide=hide),
            help="Spese ordinarie e beneficienza consolidate nel mese corrente.",
        )
    with c_m3:
        netto = summary["saldo_netto"]
        st.metric(
            "Saldo Netto Mese",
            format_currency(netto, hide=hide, show_sign=True),
            delta=("+ Surplus operativo" if netto >= 0 else "- Disavanzo operativo") if not hide else "••••",
            delta_color="normal",
            help="Entrate meno Uscite consolidate del mese corrente (escluse eventuali ricorrenze in attesa).",
        )
    with c_m4:
        st.metric(
            "Flusso Post-Investimenti",
            format_currency(summary["flusso_netto"], hide=hide, show_sign=True),
            delta=f"Investito: {format_currency(summary['investimenti'], hide=hide)}",
            delta_color="off",
            help="Saldo netto del mese dedotti gli investimenti manuali e gli acquisti PAC/broker del mese corrente.",
        )


def _render_recurring_queue(pending_items: list, hide: bool) -> None:
    """Coda interattiva di approvazione rapida per le occorrenze ricorrenti maturate."""
    st.markdown(
        f"<div style='font-size:14px; font-weight:700; color:#f4f4f5; padding-top:2px;'>"
        f"⏳ Coda Ricorrenze in Attesa ({len(pending_items)})"
        f"<span style='font-size:11.5px; font-weight:400; color:#94a3b8; margin-left:8px;'>"
        f"Generata da Canoni Attivi · Incide sul saldo solo dopo conferma esplicita</span></div>",
        unsafe_allow_html=True,
    )

    if not pending_items:
        st.caption("Nessuna occorrenza ricorrente in attesa di approvazione.")
    else:
        for occ in pending_items:
            is_income = occ.tipologia == TipologiaMovimento.ENTRATA
            badge_bg = "rgba(16, 185, 129, 0.14)" if is_income else "rgba(239, 68, 68, 0.14)"
            badge_col = "#34d399" if is_income else "#f87171"
            badge_txt = "ENTRATA" if is_income else "SPESA"
            detail_tag = occ.sorgente_nome if is_income else occ.categoria_nome
            meta_parts = [p for p in [occ.conto_nome, detail_tag, occ.frequenza] if p]
            meta_line = " · ".join(meta_parts)

            var_badge = (
                "<span style='font-size:10px; font-weight:600; color:#f59e0b; background:rgba(245, 158, 11, 0.14); padding:1px 6px; border-radius:4px; margin-left:6px;'>Variabile</span>"
                if occ.importo_variabile
                else ""
            )

            c_info, c_amt, c_dt, c_ok, c_save_dt, c_skip, c_deny = st.columns(
                [2.25, 0.9, 1.05, 0.85, 0.52, 0.52, 0.88],
                gap="small",
            )
            with c_info:
                safe_title = html.escape(str(occ.nome_ricorrenza or occ.descrizione or ""))
                safe_date = html.escape(str(occ.data_prevista or ""))
                safe_meta = html.escape(meta_line)
                st.markdown(
                    f"""
                    <div style="background:{BG_CARD}; border:1px solid {BORDER_COLOR}; border-left:3px solid {badge_col}; border-radius:8px; padding:7px 11px;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <span>
                                <span style="font-size:10px; font-weight:700; color:{badge_col}; background:{badge_bg}; padding:1px 6px; border-radius:4px; margin-right:6px;">{badge_txt}</span>
                                <b style="font-size:13px; color:{TEXT_COLOR};">{safe_title}</b>{var_badge}
                            </span>
                            <b class="ft-tabular" style="font-size:13px; color:{badge_col};">{format_currency(float(occ.importo), hide=hide)}</b>
                        </div>
                        <div style="font-size:11px; color:{TEXT_SUBTLE}; margin-top:2px;">
                            Prevista: {safe_date} · {safe_meta}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            with c_amt:
                if hide:
                    st.text_input(
                        "Importo",
                        value="•••• €",
                        disabled=True,
                        key=f"occ_amt_hidden_{occ.id}",
                        label_visibility="collapsed",
                    )
                    picked_amt_dec = None
                else:
                    picked_amt = st.number_input(
                        "Importo effettivo (€)",
                        min_value=0.01,
                        max_value=1000000.0,
                        value=float(occ.importo),
                        step=1.0,
                        format="%.2f",
                        key=f"occ_amt_{occ.id}",
                        label_visibility="collapsed",
                    )
                    picked_amt_dec = Decimal(f"{picked_amt:.2f}")

            with c_dt:
                try:
                    eff_dt_val = date.fromisoformat(occ.data_effettiva)
                except ValueError:
                    eff_dt_val = local_today()
                picked_dt = st.date_input(
                    "Data effettiva",
                    value=eff_dt_val,
                    min_value=date(2000, 1, 1),
                    key=f"occ_date_{occ.id}",
                    label_visibility="collapsed",
                )

            with c_ok:
                if st.button("✅ Conferma", key=f"occ_confirm_{occ.id}", type="primary", use_container_width=True, help="Registra nel ledger con la data e l'importo selezionati"):
                    try:
                        tx_id = default_container.recurring_usecase.confirm_occurrence(
                            occ.id,
                            effective_date=picked_dt,
                            effective_amount=picked_amt_dec,
                        )
                        st.cache_data.clear()
                        st.toast(f"Ricorrenza confermata (Tx #{tx_id}).", icon="✅")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Errore conferma: {exc}")

            with c_save_dt:
                if st.button("📅", key=f"occ_savedt_{occ.id}", use_container_width=True, help="Salva data e importo mantenendo la voce in attesa"):
                    try:
                        default_container.recurring_usecase.update_occurrence_date(occ.id, picked_dt)
                        if picked_amt_dec is not None:
                            default_container.recurring_usecase.update_occurrence_amount(occ.id, picked_amt_dec)
                        st.toast(f"Bozza aggiornata ({picked_dt.isoformat()}).", icon="📅")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Errore aggiornamento: {exc}")

            with c_skip:
                if st.button("⏭️", key=f"occ_skip_{occ.id}", use_container_width=True, help="Salta questa singola rata lasciando attiva la ricorrenza"):
                    default_container.recurring_usecase.skip_occurrence(occ.id)
                    st.toast("Rata saltata.", icon="⏭️")
                    st.rerun()

            with c_deny:
                if st.button("🛑 Termina", key=f"occ_deny_{occ.id}", use_container_width=True, help="Scarta l'occorrenza e termina la regola ricorrente"):
                    default_container.recurring_usecase.deny_and_terminate(occ.id)
                    st.toast("Occorrenza negata e ricorrenza terminata.", icon="🛑")
                    st.rerun()

    # Controllo manuale mantenuto compresso di default per ridurre il rumore visivo in panoramica
    with st.expander("⚙️ Regole Ricorrenti & Crea Regola Manuale", expanded=False):
        rules = default_container.recurring_usecase.get_all_rules()
        active_cnt = sum(1 for r in rules if r.stato.value == "attiva")
        col_exp_info, col_exp_btn = st.columns([3.2, 1.3])
        with col_exp_info:
            st.caption(
                f"Sincronizzate automaticamente dai Canoni Attivi. Regole attive: **{active_cnt}** (totali configurate: **{len(rules)}**)."
            )
        with col_exp_btn:
            if st.button("➕ Crea Regola Ricorrente", key="btn_open_recurring_mgr", use_container_width=True):
                from src.ui.dialogs.recurring_dialog import open_recurring_dialog
                open_recurring_dialog()


def render_overview_tab(
    df_tx: pd.DataFrame,
    df_pat_view: pd.DataFrame,
    filtered_tx: pd.DataFrame,
    titolo_tempo: str,
    df_saldi_pat: Optional[pd.DataFrame] = None,
    df_op_inv: Optional[pd.DataFrame] = None,
    anno_filtro_singolo: Optional[str] = None,
    mese_filtro_singolo: Optional[str] = None,
    pending_occurrences: Optional[list] = None,
) -> None:
    hide_now = is_privacy_mode()
    pending_list = pending_occurrences if pending_occurrences is not None else default_container.recurring_usecase.get_pending_queue()

    # Sezione persistente stato mese corrente + coda gestione ricorrenze in attesa
    _render_persistent_monthly_status(df_tx, df_op_inv=df_op_inv, pending_count=len(pending_list), hide=hide_now)
    _render_recurring_queue(pending_list, hide=hide_now)

    st.markdown("<div style='margin-top: 0.45rem;'></div>", unsafe_allow_html=True)

    # Curva progressiva liquidità e riepilogo annuale
    col_left, col_right = st.columns([2.9, 2.1], gap="medium")

    with col_left:
        st.subheader("Curva Progressiva della Liquidità")
        st.caption(f"Traiettoria cumulativa del saldo disponibile ({titolo_tempo})")
        fig_curva = go.Figure()
        if not df_pat_view.empty:
            fig_curva.add_trace(
                go.Scatter(
                    x=df_pat_view["data"],
                    y=df_pat_view["saldo_progressivo"],
                    mode="lines",
                    name="Saldo Disponibile",
                    line=dict(color=COLOR_PRIMARY, width=2.5),
                    fill="tozeroy",
                    fillcolor="rgba(59, 130, 246, 0.10)",
                    hovertemplate="%{x}<br>Saldo: %{y:,.2f} €<extra></extra>",
                )
            )
        if hide_now:
            fig_curva.update_traces(hovertemplate="%{x}<br>Saldo: •••• €<extra></extra>")
            fig_curva.update_layout(
                **PLOTLY_LAYOUT,
                height=340,
                xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
                yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, showticklabels=False, title=""),
            )
        else:
            fig_curva.update_layout(
                **PLOTLY_LAYOUT,
                height=340,
                xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
                yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, ticksuffix=" €", title=""),
            )
        style_plotly_figure(fig_curva, height=340)
        st.plotly_chart(fig_curva, use_container_width=True)

    with col_right:
        st.subheader("Riepilogo per Esercizio")
        st.caption("Consolidato annuale entrate, spese, investimenti e cassa netta")
        if df_tx is not None and not df_tx.empty:
            summary_annual = df_tx.groupby("anno").agg(
                entrate=("importo", lambda s: s[df_tx.loc[s.index, "tipologia"].isin(["entrata", "rimborso_credito"])].sum()),
                spese=("importo", lambda s: s[df_tx.loc[s.index, "tipologia"].isin(["spesa", "beneficienza"])].sum()),
                investimenti_manuali=("importo", lambda s: s[df_tx.loc[s.index, "tipologia"] == "investimento"].sum()),
            ).reset_index()

            if df_op_inv is not None and not df_op_inv.empty:
                df_op_acq = df_op_inv[df_op_inv["tipo_operazione"] == "acquisto"].copy()
                df_op_acq["anno"] = df_op_acq["data"].str.slice(0, 4)
                broker_annual = df_op_acq.groupby("anno")["totale"].sum().reset_index().rename(columns={"totale": "investimenti_broker"})
                summary_annual = pd.merge(summary_annual, broker_annual, on="anno", how="left")
                summary_annual["investimenti_broker"] = summary_annual["investimenti_broker"].fillna(0.0)
            else:
                summary_annual["investimenti_broker"] = 0.0

            summary_annual["investimenti"] = summary_annual["investimenti_manuali"] + summary_annual["investimenti_broker"]
            summary_annual["flusso_netto"] = summary_annual["entrate"] - summary_annual["spese"] - summary_annual["investimenti"]
            summary_annual["tasso_risparmio"] = (summary_annual["flusso_netto"] / summary_annual["entrate"] * 100.0).fillna(0.0)

            df_ann_display = summary_annual.rename(columns={
                "anno": "Anno",
                "entrate": "Entrate",
                "spese": "Spese",
                "investimenti": "Investimenti",
                "flusso_netto": "Netto",
                "tasso_risparmio": "% Risparmio",
            })

            st.dataframe(
                df_ann_display[["Anno", "Entrate", "Spese", "Investimenti", "Netto", "% Risparmio"]].style.format({
                    "Entrate": currency_col_formatter(precision=0),
                    "Spese": currency_col_formatter(precision=0),
                    "Investimenti": currency_col_formatter(precision=0),
                    "Netto": currency_col_formatter(show_sign=True, precision=0),
                    "% Risparmio": percentage_col_formatter(show_sign=True, precision=1),
                }),
                use_container_width=True,
                hide_index=True,
                height=340,
            )
        else:
            st.info("Nessun movimento consolidato disponibile.")

    # Composizione e controllo concentrazione della liquidità
    if df_saldi_pat is not None and not df_saldi_pat.empty:
        df_liq_snap = df_saldi_pat[df_saldi_pat["sezione"] == "disponibilita_liquide"].copy()
        if not df_liq_snap.empty:
            piv_liq = df_liq_snap.pivot(index="voce", columns="anno", values="importo").fillna(0.0)

            col_target_yr = int(anno_filtro_singolo) if anno_filtro_singolo and int(anno_filtro_singolo) in piv_liq.columns else int(piv_liq.columns.max())
            col_prev_yr = col_target_yr - 1 if (col_target_yr - 1) in piv_liq.columns else None

            liq_metrics = default_container.quantitative_analytics_usecase.analyze_liquidity_composition(target_year=col_target_yr)

            st.markdown("<div style='margin-top: 0.6rem;'></div>", unsafe_allow_html=True)
            col_sub_title, col_sub_btn = st.columns([3.8, 1.2])
            with col_sub_title:
                st.subheader(f"Composizione & Controllo della Liquidità ({col_target_yr})")
                st.caption("Saldi certificati di conto corrente, depositi e riserve fisiche a chiusura esercizio")
            with col_sub_btn:
                if st.button("💼 Allinea Saldi Conti", key="btn_edit_liq_stocks", use_container_width=True, type="primary"):
                    from src.ui.dialogs.edit_liquidity_dialog import open_edit_liquidity_dialog
                    open_edit_liquidity_dialog(default_year=col_target_yr)

            hide = hide_now
            cp_l1, cp_l2, cp_l3, cp_l4, cp_l5 = st.columns(5)
            with cp_l1:
                st.metric(
                    "Liquidità Totale",
                    format_currency(liq_metrics.totale_liquidita, hide=hide),
                    help=f"Disponibilità liquide complessive accertate per l'esercizio {col_target_yr}.",
                )
            with cp_l2:
                st.metric(
                    "Banche a Vista (FITD)",
                    format_currency(liq_metrics.totale_bancario, hide=hide),
                    f"{liq_metrics.peso_bancario_pct:.1f}% cassa" if not hide else "•••• %",
                    help="Giacenze su conti correnti bancari protetti dal Fondo Interbancario di Tutela dei Depositi.",
                )
            with cp_l3:
                st.metric(
                    "Riserva Contante",
                    format_currency(liq_metrics.totale_contante, hide=hide),
                    f"{liq_metrics.peso_contante_pct:.1f}% cassa" if not hide else "•••• %",
                    help="Disponibilità in contanti custodite fisicamente (Cassa, Mini Cassa, Portafoglio).",
                )
            with cp_l4:
                st.metric(
                    "Carte & Fintech",
                    format_currency(liq_metrics.totale_carte_fintech, hide=hide),
                    f"{liq_metrics.peso_carte_fintech_pct:.1f}% cassa" if not hide else "•••• %",
                    help="Fondi su moneta elettronica, carte prepagate e conti fintech operativi.",
                )
            with cp_l5:
                st.metric(
                    "Liquidità Netta Libera ↗",
                    format_currency(liq_metrics.liquidita_netta, hide=hide),
                    f"{liq_metrics.copertura_debito_pct:.1f}% copertura" if liq_metrics.debito_passivo > 0 and not hide else "Debiti azzerati",
                    delta_color="normal" if liq_metrics.liquidita_netta >= 0 else "inverse",
                    help=f"Cassa residua se il debito di leva (finanzia il PAC) fosse estinto per intero con la liquidità ({format_currency(liq_metrics.debito_passivo, hide=hide)}).",
                )

            st.markdown("<div style='margin-top: 0.3rem;'></div>", unsafe_allow_html=True)

            col_tbl, col_pie = st.columns([1.08, 1], gap="medium")

            with col_tbl:
                cols_to_show = [col_prev_yr, col_target_yr] if col_prev_yr else [col_target_yr]
                piv_view = piv_liq[cols_to_show].copy()

                active_mask = (piv_view[cols_to_show] != 0.0).any(axis=1)
                piv_view = piv_view[active_mask].copy()

                if col_prev_yr:
                    piv_view["Delta"] = piv_view[col_target_yr] - piv_view[col_prev_yr]

                tot_cur = piv_view[col_target_yr].sum()
                piv_view["% Quota"] = (piv_view[col_target_yr] / tot_cur * 100.0) if tot_cur > 0 else 0.0
                piv_view = piv_view.sort_values(by=col_target_yr, ascending=False)

                rename_map = {col_target_yr: f"Saldo {col_target_yr}"}
                if col_prev_yr:
                    rename_map[col_prev_yr] = f"Saldo {col_prev_yr}"
                df_display = piv_view.rename(columns=rename_map).copy()

                tot_series = df_display.sum()
                tot_series["% Quota"] = 100.0 if tot_cur > 0 else 0.0
                df_display.loc["TOTALE DISPONIBILITÀ"] = tot_series

                fmt_dict = {col_name: currency_col_formatter(precision=2) for col_name in df_display.columns if col_name not in ["Delta", "% Quota"]}
                if "Delta" in df_display.columns:
                    fmt_dict["Delta"] = currency_col_formatter(show_sign=True, precision=2)
                fmt_dict["% Quota"] = percentage_col_formatter(precision=1)

                st.markdown("**Prospetto Analitico Conti e Strumenti**")
                st.dataframe(
                    df_display.style.format(fmt_dict),
                    use_container_width=True,
                    height=390,
                )

            with col_pie:
                col_sel1, col_sel2 = st.columns([1.2, 1.8])
                with col_sel1:
                    st.markdown("**Ripartizione Visiva**")
                with col_sel2:
                    vista_pie = st.selectbox(
                        "Dettaglio:",
                        ["Per Conto / Cassa", "Per Categoria"],
                        key=f"overview_liq_pie_{col_target_yr}",
                        label_visibility="collapsed",
                    )

                palette_conti = [
                    COLOR_PRIMARY, COLOR_CYAN, COLOR_SUCCESS, COLOR_WARNING,
                    COLOR_PURPLE, "#ec4899", "#6366f1", "#14b8a6", "#f97316", "#64748b"
                ]

                if vista_pie == "Per Conto / Cassa":
                    df_pie_src = liq_metrics.df_conti[liq_metrics.df_conti["importo"] > 0].copy()
                    labels_pie = df_pie_src["voce"]
                    values_pie = df_pie_src["importo"]
                    colors_pie = palette_conti[:len(df_pie_src)]
                else:
                    df_pie_src = liq_metrics.df_clusters[liq_metrics.df_clusters["totale"] > 0].copy()
                    labels_pie = df_pie_src["cluster"]
                    values_pie = df_pie_src["totale"]
                    cluster_color_map = {
                        "Banca Tradizionale a Vista": COLOR_PRIMARY,
                        "Contante Fisico": COLOR_SUCCESS,
                        "Carte & Moneta Elettronica": COLOR_WARNING,
                        "Fintech & Conto Online": COLOR_PURPLE,
                    }
                    colors_pie = [cluster_color_map.get(c, "#64748b") for c in labels_pie]

                fig_pie_liq = go.Figure(
                    data=[
                        go.Pie(
                            labels=labels_pie,
                            values=values_pie,
                            hole=0.52,
                            marker=dict(colors=colors_pie),
                            textposition="inside",
                            insidetextorientation="horizontal",
                            textinfo="percent",
                            texttemplate="%{percent:.1%}",
                            hovertemplate=(
                                "<b>%{label}</b><br>Quota: %{percent:.1%}<extra></extra>"
                                if hide
                                else "<b>%{label}</b><br>Saldo: %{value:,.2f} €<br>Quota: %{percent:.1%}<extra></extra>"
                            ),
                        )
                    ]
                )

                fig_pie_liq.update_layout(
                    **{**PLOTLY_LAYOUT, "margin": dict(l=6, r=6, t=6, b=12)},
                    height=390,
                    showlegend=True,
                    legend=dict(
                        orientation="h",
                        yanchor="top",
                        y=-0.04,
                        xanchor="center",
                        x=0.5,
                        font=dict(size=10.5),
                    ),
                    uniformtext=dict(minsize=10, mode="hide"),
                )
                style_plotly_figure(fig_pie_liq, height=390)
                st.plotly_chart(fig_pie_liq, use_container_width=True)

            st.markdown(
                f"""
                <div style="background: {BG_CARD}; border: 1px solid {BORDER_COLOR}; border-left: 3px solid {COLOR_PRIMARY}; border-radius: 10px; padding: 12px 16px; margin-top: 0.5rem; margin-bottom: 1rem;">
                    <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
                        <span style="font-weight: 700; color: #60a5fa; font-size: 13.5px; letter-spacing: -0.01em;">
                            🔍 Controlli di Solvibilità, Concentrazione e Presidio Liquidità
                        </span>
                        <div style="display: flex; gap: 8px; align-items: center;">
                            <span class="ft-tabular" style="font-size: 11.5px; font-weight: 600; color: #93c5fd; background: rgba(59, 130, 246, 0.12); border: 1px solid rgba(59, 130, 246, 0.25); padding: 3px 9px; border-radius: 6px;">
                                Indice HHI: {liq_metrics.hhi_liquidita * 10000:.0f} pt
                            </span>
                            <span data-nav-action="modelli-solvibilita" style="cursor: pointer; font-size: 11.5px; font-weight: 600; color: #3b82f6; background: rgba(59, 130, 246, 0.15); border: 1px solid rgba(59, 130, 246, 0.35); padding: 3px 9px; border-radius: 6px; transition: all 0.15s ease;" title="Apri analisi Solvibilità & Debiti nei Modelli">
                                🛡️ Solvibilità & Debiti ↗
                            </span>
                        </div>
                    </div>
                    <div class="ft-tabular" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; font-size: 13px; color: {TEXT_MUTED}; line-height: 1.48;">
                        <div>
                            <b style="color: {TEXT_COLOR};">Concentrazione Istituti (HHI):</b> La cassa presenta un indice di concentrazione pari a <b>{liq_metrics.hhi_liquidita * 10000:.0f} pt</b> ({liq_metrics.n_eff_conti:.2f} rapporti indipendenti effettivi). Esposizione primaria su <b>{html.escape(str(liq_metrics.banca_principale))}</b> ({liq_metrics.peso_banca_principale_pct:.1f}% della cassa).
                        </div>
                        <div>
                            <b style="color: {TEXT_COLOR};">Presidio Istituzionale FITD:</b> Il 100% dei fondi bancari a vista ({format_currency(liq_metrics.totale_bancario, hide=hide)}) è custodito su banche vigilate entro il massimale garantito di 100.000 € del Fondo Interbancario di Tutela dei Depositi.
                        </div>
                        <div>
                            <b style="color: {TEXT_COLOR};">Debito di Leva sul PAC:</b> Il prestito di <b>{format_currency(liq_metrics.debito_passivo, hide=hide)}</b> è investito nel portafoglio. Se estinto con la sola cassa, la liquidità a vista coprirebbe il <b>{liq_metrics.copertura_debito_pct:.1f}%</b> del debito, con un cuscinetto residuo di <b>{format_currency(liq_metrics.liquidita_netta, hide=hide)}</b>.
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # Flussi consolidati (mensili o giornalieri)
    is_mese_view = bool(mese_filtro_singolo)
    if is_mese_view:
        st.subheader("Flussi Giornalieri Consolidati")
        st.caption(f"Evoluzione entrate, uscite ordinarie e flussi investiti giorno per giorno ({titolo_tempo})")
        df_tx_copy = filtered_tx.copy()
        df_tx_copy["periodo_view"] = df_tx_copy["data"]
    else:
        st.subheader("Flussi Mensili Consolidati")
        st.caption(f"Evoluzione entrate, uscite ordinarie e flussi investiti ({titolo_tempo})")
        df_tx_copy = filtered_tx.copy()
        df_tx_copy["periodo_view"] = df_tx_copy["data"].str.slice(0, 7)

    if not df_tx_copy.empty:
        # Allineamento ai KPI globali: aggrega rimborso_credito nelle entrate e beneficienza nelle uscite
        df_tx_copy["gruppo_flusso"] = df_tx_copy["tipologia"].replace({
            "rimborso_credito": "entrata",
            "beneficienza": "spesa",
        })
        flussi_m = df_tx_copy.groupby(["periodo_view", "gruppo_flusso"])["importo"].sum().unstack(fill_value=0.0)
    else:
        flussi_m = pd.DataFrame()

    if df_op_inv is not None and not df_op_inv.empty:
        df_op_acq = df_op_inv[df_op_inv["tipo_operazione"] == "acquisto"].copy()
        if is_mese_view:
            df_op_acq["periodo_view"] = df_op_acq["data"]
            df_op_filtered = df_op_acq[df_op_acq["data"].str.slice(0, 7) == str(mese_filtro_singolo)]
        else:
            df_op_acq["periodo_view"] = df_op_acq["data"].str.slice(0, 7)
            if not filtered_tx.empty:
                min_p = filtered_tx["data"].min()[:7]
                max_p = filtered_tx["data"].max()[:7]
                df_op_filtered = df_op_acq[(df_op_acq["periodo_view"] >= min_p) & (df_op_acq["periodo_view"] <= max_p)]
            else:
                df_op_filtered = df_op_acq

        broker_monthly = df_op_filtered.groupby("periodo_view")["totale"].sum()
        if "investimento" not in flussi_m.columns:
            flussi_m["investimento"] = 0.0

        for p, b_val in broker_monthly.items():
            if p in flussi_m.index:
                flussi_m.loc[p, "investimento"] += b_val
            else:
                flussi_m.loc[p, "investimento"] = b_val
        flussi_m = flussi_m.sort_index()

    fig_m = go.Figure()
    if "entrata" in flussi_m.columns:
        fig_m.add_trace(
            go.Bar(
                x=flussi_m.index,
                y=flussi_m["entrata"],
                name="Entrate",
                marker_color=COLOR_SUCCESS,
                hovertemplate="<b>%{x}</b><br>Entrate: %{y:,.2f} €<extra></extra>",
            )
        )
    if "spesa" in flussi_m.columns:
        fig_m.add_trace(
            go.Bar(
                x=flussi_m.index,
                y=flussi_m["spesa"],
                name="Spese Ordinarie",
                marker_color=COLOR_DANGER,
                hovertemplate="<b>%{x}</b><br>Spese: %{y:,.2f} €<extra></extra>",
            )
        )
    if "investimento" in flussi_m.columns:
        fig_m.add_trace(
            go.Bar(
                x=flussi_m.index,
                y=flussi_m["investimento"],
                name="Investimenti (Manuali + Broker)",
                marker_color=COLOR_PURPLE,
                hovertemplate="<b>%{x}</b><br>Investimenti: %{y:,.2f} €<extra></extra>",
            )
        )

    if hide_now:
        for tr in fig_m.data:
            tr.hovertemplate = f"<b>%{{x}}</b><br>{tr.name}: •••• €<extra></extra>"
        fig_m.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            height=360,
            xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
            yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, showticklabels=False, title=""),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
    else:
        fig_m.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            height=360,
            xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
            yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, ticksuffix=" €", title=""),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
    style_plotly_figure(fig_m, height=360)
    st.plotly_chart(fig_m, use_container_width=True)

