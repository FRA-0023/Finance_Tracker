"""
Script CLI per l'ingestione e la calibrazione dei dati patrimoniali da file Excel.
Estrae le disponibilita liquide, le immobilizzazioni materiali e quelle finanziarie
dal foglio 'Patrimonio' e le registra nella tabella saldi_patrimonio_annuali.
"""

import argparse
from pathlib import Path
import sys

from config import EXCEL_TEMPLATE_PATH
from src.container import default_container


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingestione dati dal foglio Patrimonio di Excel")
    parser.add_argument(
        "--file",
        type=str,
        default=str(EXCEL_TEMPLATE_PATH) if EXCEL_TEMPLATE_PATH else None,
        help="Percorso del file Excel contenente il foglio Patrimonio",
    )
    parser.add_argument(
        "--password",
        type=str,
        default=None,
        help="Password opzionale per decifrare il file Excel (se omessa, viene letta dal Windows Vault)",
    )

    args = parser.parse_args()
    if not args.file:
        parser.error("Specificare --file oppure impostare FINANCE_EXCEL_TEMPLATE_PATH.")
    file_path = Path(args.file)

    print("=" * 80)
    print("       INGESTIONE STATO PATRIMONIALE DA EXCEL")
    print("=" * 80)
    print(f"File sorgente: {file_path}")

    res = default_container.ingest_patrimonio_usecase.execute(file_path=file_path, password=args.password)

    if res.errori:
        print("\nERRORI RISCONTRATI:")
        for err in res.errori:
            print(f"  • {err}")
        sys.exit(1)

    print(f"\nEsercizi rilevati: {res.anni_rilevati}")
    print(f"Record inseriti o aggiornati: {res.record_inseriti}")

    print("\n--- SINTESI DISPONIBILITÀ LIQUIDE PER ESERCIZIO ---")
    for yr, liq in sorted(res.liquidita_per_anno.items()):
        mat = res.materiali_per_anno.get(yr, 0.0)
        fin = res.finanziari_per_anno.get(yr, 0.0)
        print(f"  Esercizio {yr}:")
        print(f"    • Disponibilità Liquide (Conti & Cassa) : {liq:>10,.2f} €")
        print(f"    • Immobilizzazioni Finanziarie          : {fin:>10,.2f} €")
        print(f"    • Immobilizzazioni Materiali             : {mat:>10,.2f} €")
        print(f"    • Totale Attivo Patrimoniale Reale      : {liq + fin + mat:>10,.2f} €")

    print("\n" + "=" * 80)
    print("Calibrazione completata con successo nel database locale.")
    print("=" * 80)


if __name__ == "__main__":
    main()
