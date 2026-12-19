"""
Generazione dei grafici vettoriali interattivi Plotly per la reportistica HTML standalone.
"""

from typing import Any, Dict

import plotly.express as px
import plotly.graph_objects as go

from src.ui.theme import (
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_SUCCESS,
    COLOR_WARNING,
    GRID_COLOR,
    TEXT_COLOR,
)


def build_charts(data: Dict[str, Any]) -> Dict[str, str]:
    """
    Costruisce i grafici interattivi Plotly e restituisce i frammenti HTML/JavaScript.
    """
    base_layout = dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT_COLOR, family="Inter, system-ui, sans-serif"),
        margin=dict(l=40, r=40, t=50, b=40),
    )

    # 1. Grafico Curva di Liquidita Cumulativa
    df_pat = data["patrimonio"]
    fig_liquidita = go.Figure()
    fig_liquidita.add_trace(
        go.Scatter(
            x=df_pat["data"],
            y=df_pat["saldo_progressivo"],
            mode="lines",
            name="Saldo Liquidità",
            line=dict(color=COLOR_PRIMARY, width=2.5),
            fill="tozeroy",
            fillcolor="rgba(59, 130, 246, 0.12)",
            hovertemplate="<b>Data</b>: %{x}<br><b>Saldo</b>: %{y:,.2f} €<extra></extra>",
        )
    )
    fig_liquidita.update_layout(
        **base_layout,
        title=dict(text="Traiettoria Progressiva della Liquidità Disponibile (EUR)", font=dict(size=16)),
        hovermode="x unified",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
    )

    # 2. Grafico Flussi Mensili (Entrate vs Spese vs Investimenti)
    df_m = data["mensile"]
    pivot_m = df_m.pivot(index="periodo", columns="tipologia", values="totale_importo").fillna(0.0)

    fig_flussi = go.Figure()
    if "entrata" in pivot_m.columns:
        fig_flussi.add_trace(
            go.Bar(
                x=pivot_m.index,
                y=pivot_m["entrata"],
                name="Entrate",
                marker_color=COLOR_SUCCESS,
                hovertemplate="%{x}: %{y:,.2f} €<extra></extra>",
            )
        )
    if "spesa" in pivot_m.columns:
        fig_flussi.add_trace(
            go.Bar(
                x=pivot_m.index,
                y=pivot_m["spesa"],
                name="Spese Ordinarie",
                marker_color=COLOR_DANGER,
                hovertemplate="%{x}: %{y:,.2f} €<extra></extra>",
            )
        )
    if "investimento" in pivot_m.columns:
        fig_flussi.add_trace(
            go.Bar(
                x=pivot_m.index,
                y=pivot_m["investimento"],
                name="Investimenti",
                marker_color=COLOR_PURPLE,
                hovertemplate="%{x}: %{y:,.2f} €<extra></extra>",
            )
        )

    fig_flussi.update_layout(
        **base_layout,
        title=dict(text="Flussi di Cassa Mensili per Tipologia", font=dict(size=16)),
        barmode="group",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, title=""),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, ticksuffix=" €", title=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )

    # 3. Grafico a Ciambella: Spese per Categoria
    df_cat = data["categorie"]
    agg_cat = df_cat.groupby("categoria")["totale_speso"].sum().reset_index().sort_values(by="totale_speso", ascending=False)

    fig_cat = px.pie(
        agg_cat,
        values="totale_speso",
        names="categoria",
        hole=0.45,
        color_discrete_sequence=px.colors.qualitative.Prism,
    )
    fig_cat.update_traces(
        texttemplate="<b>%{label}</b><br>%{value:,.2f} €",
        textposition="inside",
        hovertemplate="<b>%{label}</b>: %{value:,.2f} € (%{percent})<extra></extra>",
    )
    fig_cat.update_layout(
        **base_layout,
        title=dict(text="Distribuzione Spese per Categoria", font=dict(size=16)),
        legend=dict(orientation="v", yanchor="middle", y=0.5, xanchor="left", x=1.05),
    )

    # 4. Grafico a Barre Orizzontali: Posizione Partite Crediti
    df_cred = data["crediti"]
    cred_agg = df_cred.groupby("controparte").agg(
        erogato=("importo_erogato", "sum"),
        rimborsato=("totale_rimborsato", "sum"),
        residuo=("debito_residuo", "sum"),
    ).reset_index().sort_values(by="residuo", ascending=True)

    fig_crediti = go.Figure()
    fig_crediti.add_trace(
        go.Bar(
            y=cred_agg["controparte"],
            x=cred_agg["rimborsato"],
            name="Rimborsato",
            orientation="h",
            marker_color=COLOR_SUCCESS,
            hovertemplate="%{y} Rimborsato: %{x:,.2f} €<extra></extra>",
        )
    )
    fig_crediti.add_trace(
        go.Bar(
            y=cred_agg["controparte"],
            x=cred_agg["residuo"],
            name="Debito Residuo",
            orientation="h",
            marker_color=COLOR_WARNING,
            hovertemplate="%{y} Residuo: %{x:,.2f} €<extra></extra>",
        )
    )
    fig_crediti.update_layout(
        **base_layout,
        title=dict(text="Stato Crediti verso Terzi per Controparte (EUR)", font=dict(size=16)),
        barmode="stack",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )

    return {
        "liquidita": fig_liquidita.to_html(full_html=False, include_plotlyjs=False),
        "flussi": fig_flussi.to_html(full_html=False, include_plotlyjs=False),
        "macro": fig_cat.to_html(full_html=False, include_plotlyjs=False),
        "crediti": fig_crediti.to_html(full_html=False, include_plotlyjs=False),
    }
