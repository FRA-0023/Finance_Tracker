"""
Modulo esecutivo per la generazione di report analitici HTML vettoriali standalone.
Facade di facciata protetta da master passphrase: aggrega i dati del database locale,
costruisce i grafici Plotly e compila il documento HTML distribuibile.
"""

import argparse
from datetime import datetime
import getpass
from pathlib import Path
import sys
from typing import Any, Dict
import webbrowser

from backup import verify_master_passphrase
from config import DATABASE_PATH
from src.reports.chart_builder import build_charts
from src.reports.data_loader import compute_kpis, load_report_data
from src.reports.html_template import build_html_report

REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def generate_html_report(output_path: Path = REPORTS_DIR / "finance_report.html") -> Path:
    """
    Compila i dati, i KPI e i grafici vettoriali in un unico report HTML standalone pronto all'uso.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = load_report_data()
    kpis = compute_kpis(data)
    charts = build_charts(data)
    generation_time = datetime.now().strftime("%d/%m/%Y alle ore %H:%M:%S")

    html_content = build_html_report(data, kpis, charts, generation_time)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"[OK] Report HTML generato con successo in: {output_path}")
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generazione report interattivo per Finance Tracker.")
    parser.add_argument("--open", action="store_true", help="Apre automaticamente il report nel browser predefinito")
    parser.add_argument("--out", type=str, default=str(REPORTS_DIR / "finance_report.html"), help="Percorso di salvataggio del report")
    parser.add_argument("--passphrase", type=str, help="Master passphrase di autorizzazione")

    args = parser.parse_args()

    auth_pass = args.passphrase
    if not auth_pass:
        if sys.stdin.isatty():
            auth_pass = getpass.getpass("Inserisci la Master Passphrase per sbloccare l'esportazione: ")
        else:
            print("Errore: autorizzazione richiesta. Passa --passphrase o esegui da terminale interattivo.")
            sys.exit(1)

    if not verify_master_passphrase(auth_pass):
        print("Errore: Master Passphrase non valida. Accesso negato.")
        sys.exit(1)

    report_file = generate_html_report(Path(args.out))

    if args.open:
        webbrowser.open(report_file.resolve().as_uri())
