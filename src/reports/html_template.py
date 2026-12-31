"""
Generazione del template HTML standalone vettoriale completo di tabelle e stili CSS.
"""

import html
from typing import Any, Dict


def build_html_report(
    data: Dict[str, Any],
    kpis: Dict[str, Any],
    charts: Dict[str, str],
    generation_time: str,
) -> str:
    df_annuale = data["annuale"]
    df_top_spese = data["top_spese"]

    rows_annuale = ""
    for _, r in df_annuale.iterrows():
        margine = r["entrate"] - r["uscite"]
        margine_color = "#10b981" if margine >= 0 else "#ef4444"
        rows_annuale += f"""
        <tr>
            <td style="font-weight:600;">{html.escape(str(r['anno']))}</td>
            <td>{r['totale_transazioni']}</td>
            <td style="color:#10b981;">{r['entrate']:,.2f} €</td>
            <td style="color:#ef4444;">{r['uscite']:,.2f} €</td>
            <td style="color:#8b5cf6;">{r['investimenti']:,.2f} €</td>
            <td style="color:{margine_color};">{margine:+,.2f} €</td>
            <td style="color:#f59e0b;">{r['crediti_netti']:,.2f} €</td>
        </tr>
        """

    rows_top = ""
    for _, r in df_top_spese.iterrows():
        safe_macro = html.escape(str(r.get('macrocategoria', '')))
        safe_cat = html.escape(str(r.get('categoria', '')))
        safe_desc = html.escape(str(r.get('descrizione', '')))
        safe_date = html.escape(str(r.get('data', '')))
        rows_top += f"""
        <tr>
            <td>{safe_date}</td>
            <td><span class="badge">{safe_macro}</span></td>
            <td>{safe_cat}</td>
            <td style="font-weight:600; color:#ef4444;">{r['importo']:,.2f} €</td>
            <td>{safe_desc}</td>
        </tr>
        """

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Finance Tracker — Dashboard & Reporting Esecutivo</title>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <style>
        :root {{
            --bg-body: #09090b;
            --bg-card: #18181b;
            --border: #27272a;
            --text-main: #f4f4f5;
            --text-muted: #a1a1aa;
            --primary: #3b82f6;
            --success: #10b981;
            --danger: #ef4444;
            --warning: #f59e0b;
            --purple: #8b5cf6;
        }}
        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        }}
        body {{
            background-color: var(--bg-body);
            color: var(--text-main);
            padding: 24px 32px;
            line-height: 1.5;
        }}
        .header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border);
            padding-bottom: 16px;
            margin-bottom: 24px;
        }}
        .header h1 {{
            font-size: 22px;
            font-weight: 700;
            letter-spacing: -0.5px;
        }}
        .header-meta {{
            font-size: 13px;
            color: var(--text-muted);
        }}
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }}
        .kpi-card {{
            background-color: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 16px 20px;
        }}
        .kpi-title {{
            font-size: 12px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            color: var(--text-muted);
            margin-bottom: 6px;
        }}
        .kpi-value {{
            font-size: 22px;
            font-weight: 700;
            letter-spacing: -0.5px;
        }}
        .grid-charts {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-bottom: 24px;
        }}
        @media (max-width: 1024px) {{
            .grid-charts {{
                grid-template-columns: 1fr;
            }}
        }}
        .chart-card {{
            background-color: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 16px;
        }}
        .full-width {{
            grid-column: 1 / -1;
        }}
        .section-title {{
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 12px;
            color: var(--text-main);
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
            text-align: left;
        }}
        th, td {{
            padding: 10px 14px;
            border-bottom: 1px solid var(--border);
        }}
        th {{
            color: var(--text-muted);
            font-weight: 600;
            text-transform: uppercase;
            font-size: 11px;
            letter-spacing: 0.5px;
        }}
        tr:hover {{
            background-color: rgba(255, 255, 255, 0.02);
        }}
        .badge {{
            background-color: rgba(59, 130, 246, 0.15);
            color: var(--primary);
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 500;
        }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>Finance Tracker — Dashboard Analitica</h1>
            <div class="header-meta">Report deterministico generato il {generation_time}</div>
        </div>
        <div>
            <span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #10b981;">Database Locale Attivo (WAL)</span>
        </div>
    </div>

    <div class="kpi-grid">
        <div class="kpi-card">
            <div class="kpi-title">Liquidità Attuale</div>
            <div class="kpi-value" style="color: var(--primary);">{kpis['saldo_attuale']:,.2f} €</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Entrate Storiche</div>
            <div class="kpi-value" style="color: var(--success);">{kpis['tot_entrate']:,.2f} €</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Spese Ordinarie</div>
            <div class="kpi-value" style="color: var(--danger);">{kpis['tot_uscite']:,.2f} €</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Totale Investito</div>
            <div class="kpi-value" style="color: var(--purple);">{kpis['tot_investito']:,.2f} €</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Crediti Residui Aperti</div>
            <div class="kpi-value" style="color: var(--warning);">{kpis['crediti_aperti']:,.2f} €</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Tasso Risparmio Primario</div>
            <div class="kpi-value" style="color: var(--text-main);">{kpis['savings_rate']:.1f} %</div>
        </div>
    </div>

    <div class="grid-charts">
        <div class="chart-card full-width">
            {charts['liquidita']}
        </div>
        <div class="chart-card full-width">
            {charts['flussi']}
        </div>
        <div class="chart-card">
            {charts['macro']}
        </div>
        <div class="chart-card">
            {charts['crediti']}
        </div>
    </div>

    <div class="grid-charts">
        <div class="chart-card">
            <div class="section-title">Consolidato per Esercizio Annuale</div>
            <table>
                <thead>
                    <tr>
                        <th>Anno</th>
                        <th>Transazioni</th>
                        <th>Entrate</th>
                        <th>Spese</th>
                        <th>Investimenti</th>
                        <th>Margine Netto</th>
                        <th>Crediti Netti</th>
                    </tr>
                </thead>
                <tbody>
                    {rows_annuale}
                </tbody>
            </table>
        </div>

        <div class="chart-card">
            <div class="section-title">Top 10 Spese Ordinarie per Importo</div>
            <table>
                <thead>
                    <tr>
                        <th>Data</th>
                        <th>Macrocategoria</th>
                        <th>Categoria</th>
                        <th>Importo</th>
                        <th>Descrizione</th>
                    </tr>
                </thead>
                <tbody>
                    {rows_top}
                </tbody>
            </table>
        </div>
    </div>
</body>
</html>
"""
