"""
Scheda Patrimonio & Investimenti: orchestratore delle sezioni snapshot e serie storiche.
"""

import streamlit as st

from src.container import default_container
from src.ui.tabs.investments.historical import render_historical_series, render_portfolio_evolution_chart
from src.ui.tabs.investments.import_forms import render_import_forms
from src.ui.tabs.investments.portfolio_split import render_portfolio_split
from src.ui.tabs.investments.positions import render_positions_table
from src.ui.tabs.investments.snapshot import render_snapshot_overview


def render_investments_tab(
    anno_filtro_inizio: str | None,
    anno_filtro_singolo: str | None,
    titolo_tempo: str,
) -> None:
    st.subheader("Asset Allocation e Patrimonio Netto")
    latest_snap_year = default_container.net_worth_usecase.get_latest_year()
    prospettiva = st.radio(
        "Seleziona Prospettiva di Analisi:",
        [f"Snapshot Basic (Esercizio {latest_snap_year})", "Serie Storiche Pluriennali"],
        horizontal=True,
    )

    if "Snapshot Basic" in prospettiva:
        snap = default_container.net_worth_usecase.get_current_snapshot()
        render_snapshot_overview(snap)
        render_positions_table(snap)
        render_portfolio_split(snap)
        render_portfolio_evolution_chart(anno_filtro_inizio, anno_filtro_singolo)
        render_import_forms()
    else:
        render_historical_series(anno_filtro_inizio, anno_filtro_singolo, titolo_tempo)
