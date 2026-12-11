"""
Modulo di inserimento rapido per transazioni quotidiane.
Inbound CLI Adapter che delega al caso d'uso RecordQuickEntryUseCase nel Core.
"""

import argparse
import sys
from typing import Dict, Any

from src.container import default_container
from src.core.domain.models import Transazione


def record_quick_entry(text: str, account_name: str = "Conto Principale") -> Dict[str, Any]:
    tx: Transazione = default_container.quick_entry_usecase.execute(text, account_name=account_name)
    return {
        "id": tx.id,
        "data": tx.data,
        "tipologia": tx.tipologia.value,
        "importo": float(tx.importo),
        "conto_id": tx.conto_id,
        "categoria_id": tx.categoria_id,
        "controparte": tx.controparte,
        "descrizione": tx.descrizione,
        "source_hash": tx.source_hash,
    }


def format_entry_output(res: Dict[str, Any]) -> str:
    tipologia_str = res["tipologia"].upper()
    importo_str = f"{res['importo']:+8.2f} €" if res["importo"] < 0 else f"{res['importo']:8.2f} €"
    target_info = f"Cat ID: {res['categoria_id']}" if res.get("categoria_id") else f"Verso: {res.get('controparte')}"
    return (
        f"[OK] Registrato ID {res['id']:04d} | {res['data']} | {tipologia_str:<16} | "
        f"{importo_str} | {target_info:<20} | '{res['descrizione']}'"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inserimento rapido di transazioni finanziarie.")
    parser.add_argument("text", nargs="?", type=str, help="Frase naturale (es. '37.5 spesa cibo supermercato')")
    parser.add_argument("--conto", type=str, default="Conto Principale", help="Nome del conto di imputazione")
    parser.add_argument("--interactive", action="store_true", help="Avvia sessione interattiva da riga di comando")

    args = parser.parse_args()

    if args.interactive or not args.text:
        print("=" * 70)
        print("          FINANCE TRACKER — MODALITÀ INSERIMENTO RAPIDO")
        print("=" * 70)
        print("Digita le transazioni in linguaggio naturale (es. '25 spesa cena', 'ieri 50 benzina').")
        print("Comandi disponibili: 'exit' o 'quit' per uscire.")
        print("-" * 70)

        while True:
            try:
                line = input("\nNuova transazione > ").strip()
                if not line or line.lower() in ("exit", "quit"):
                    print("Sessione terminata.")
                    break
                res = record_quick_entry(line, account_name=args.conto)
                print(format_entry_output(res))
            except Exception as e:
                print(f"[ERRORE]: {e}")
    else:
        try:
            res = record_quick_entry(args.text, account_name=args.conto)
            print(format_entry_output(res))
        except Exception as e:
            print(f"[ERRORE]: {e}")
            sys.exit(1)
