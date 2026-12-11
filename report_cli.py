"""
Modulo di reporting rapido da terminale tramite libreria Rich.
Visualizza tabelle formattate di bilancio annuale, aggregazione mensile e crediti aperti.
"""

import argparse
import sqlite3
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from config import DATABASE_PATH

console = Console()


def print_cli_report(anno: Optional[str] = None):
    conn = sqlite3.connect(DATABASE_PATH)
    try:
        cur = conn.cursor()
        year_filter_sql = " WHERE substr(data, 1, 4) = ?" if anno else ""
        year_params = (str(anno),) if anno else ()

        # 1. KPI Generali
        if anno:
            cur.execute(
                "SELECT saldo_progressivo FROM v_andamento_patrimoniale WHERE data <= ? ORDER BY data DESC, transazione_id DESC LIMIT 1;",
                (f"{anno}-12-31",),
            )
        else:
            cur.execute("SELECT saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data DESC, transazione_id DESC LIMIT 1;")
        row_saldo = cur.fetchone()
        saldo_attuale = row_saldo[0] if row_saldo else 0.0

        cur.execute("SELECT SUM(debito_residuo) FROM v_stato_crediti;")
        row_cred = cur.fetchone()
        crediti_aperti = row_cred[0] if row_cred and row_cred[0] else 0.0

        cur.execute(f"SELECT COUNT(*), MIN(data), MAX(data) FROM transazioni{year_filter_sql};", year_params)
        tot_tx, min_dt, max_dt = cur.fetchone()

        title_suffix = f" ({anno})" if anno else ""
        console.print(Panel.fit(
            f"[bold white]Finance Tracker — Snapshot Contabile{title_suffix}[/bold white]\n"
            f"Transazioni Registrate: [bold cyan]{tot_tx}[/bold cyan] (dal {min_dt} al {max_dt})\n"
            f"Liquidità Disponibile : [bold green]{saldo_attuale:,.2f} €[/bold green]\n"
            f"Crediti Aperti Residui: [bold yellow]{crediti_aperti:,.2f} €[/bold yellow]",
            border_style="blue",
        ))

        # 2. Tabella Annuale
        table_annuale = Table(title=f"Bilancio Annuale Consolidato{title_suffix}", header_style="bold cyan", border_style="dim")
        table_annuale.add_column("Anno", justify="center")
        table_annuale.add_column("Transazioni", justify="right")
        table_annuale.add_column("Entrate", justify="right", style="green")
        table_annuale.add_column("Spese", justify="right", style="red")
        table_annuale.add_column("Investimenti", justify="right", style="magenta")
        table_annuale.add_column("Margine Netto", justify="right")
        table_annuale.add_column("Crediti Netti", justify="right", style="yellow")

        cur.execute(
            f"""
            SELECT 
                substr(data, 1, 4) AS anno,
                COUNT(*) AS n_tx,
                ROUND(SUM(CASE WHEN tipologia IN ('entrata', 'rimborso_credito') THEN importo ELSE 0 END), 2) AS entrate,
                ROUND(SUM(CASE WHEN tipologia IN ('spesa', 'beneficienza') THEN importo ELSE 0 END), 2) AS uscite,
                ROUND(SUM(CASE WHEN tipologia = 'investimento' THEN importo ELSE 0 END), 2) AS investimenti,
                ROUND(SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END), 2) AS crediti_netti
            FROM transazioni
            {year_filter_sql}
            GROUP BY anno
            ORDER BY anno ASC;
            """,
            year_params,
        )

        for r in cur.fetchall():
            a, n, ent, usc, inv, cr = r
            marg = ent - usc
            marg_style = "bold green" if marg >= 0 else "bold red"
            table_annuale.add_row(
                str(a),
                str(n),
                f"{ent:,.2f} €",
                f"{usc:,.2f} €",
                f"{inv:,.2f} €",
                f"[{marg_style}]{marg:+,.2f} €[/{marg_style}]",
                f"{cr:,.2f} €",
            )

        console.print(table_annuale)

        # 3. Posizione Crediti verso Terzi
        table_crediti = Table(title="Stato Partite Crediti verso Terzi", header_style="bold yellow", border_style="dim")
        table_crediti.add_column("Controparte", justify="left")
        table_crediti.add_column("Erogato", justify="right")
        table_crediti.add_column("Rimborsato", justify="right", style="green")
        table_crediti.add_column("Residuo Aperto", justify="right", style="bold red")

        cur.execute("""
            SELECT 
                controparte,
                ROUND(SUM(importo_erogato), 2) AS erogato,
                ROUND(SUM(totale_rimborsato), 2) AS rimborsato,
                ROUND(SUM(debito_residuo), 2) AS residuo
            FROM v_stato_crediti
            GROUP BY controparte
            HAVING residuo > 0
            ORDER BY residuo DESC;
        """)
        open_cred_rows = cur.fetchall()

        if open_cred_rows:
            for r in open_cred_rows:
                cp, erog, rimb, res = r
                table_crediti.add_row(cp, f"{erog:,.2f} €", f"{rimb:,.2f} €", f"{res:,.2f} €")
            console.print(table_crediti)
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Visualizzazione rapida da terminale dei dati contabili.")
    parser.add_argument("--anno", type=str, help="Filtra per esercizio contabile (es. 2024)")
    args = parser.parse_args()

    print_cli_report(anno=args.anno)
