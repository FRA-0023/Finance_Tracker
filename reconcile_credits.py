"""
Modulo di riconciliazione automatica FIFO delle partite creditorie e debitorie aperte.
Inbound CLI Adapter che delega al ReconcileCreditsFifoUseCase del Core esagonale.
"""

import argparse
from typing import Dict, Any, Optional

from src.container import default_container


def compute_fifo_matches(filter_counterpart: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    return default_container.reconcile_usecase.compute_matches(filter_controparte=filter_counterpart)


def apply_fifo_links(results: Dict[str, Dict[str, Any]], exact_only: bool = False) -> int:
    return default_container.reconcile_usecase.apply_matches(results, exact_only=exact_only)


def reset_fifo_links() -> int:
    # Azzera soltanto i puntatori FIFO senza alterare le transazioni sottostanti, consentendo riesecuzioni pulite
    conn = default_container.tx_repo._get_connection()
    try:
        with conn:
            cur = conn.execute("UPDATE transazioni SET credito_origine_id = NULL WHERE credito_origine_id IS NOT NULL;")
            return cur.rowcount
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Riconciliazione FIFO delle partite debitorie aperte.")
    parser.add_argument("--apply", action="store_true", help="Applica i collegamenti credito_origine_id nel database")
    parser.add_argument("--exact-only", action="store_true", help="Collega solo i match 1:1 esatti o parziali senza eccedenze")
    parser.add_argument("--reset", action="store_true", help="Resetta a NULL tutti i collegamenti credito_origine_id")
    parser.add_argument("--controparte", type=str, help="Filtra per una specifica controparte")

    args = parser.parse_args()

    if args.reset:
        n = reset_fifo_links()
        print(f"[RESET] Ripristinati {n} collegamenti credito_origine_id a NULL.")
        exit(0)

    results = compute_fifo_matches(filter_counterpart=args.controparte)

    print("=" * 85)
    print("           RICONCILIAZIONE FIFO PARTITE CREDITI / RIMBORSI")
    print("=" * 85)

    tot_rimborsi = sum(len(d["matches"]) for d in results.values())
    print(f"Controparti analizzate : {len(results)}")
    print(f"Rimborsi processati    : {tot_rimborsi}\n")

    for cp, data in sorted(results.items(), key=lambda x: x[1]["residuo_totale"], reverse=True):
        print(f"-------------------------------------------------------------------------------------")
        print(f" CONTROPARTE: {cp}")
        print(
            f" Erogato: {data['totale_erogato']:>9.2f} € | Rimborsato: {data['totale_rimborsato']:>9.2f} € | "
            f" Residuo: {data['residuo_totale']:>9.2f} € | Crediti Chiusi: {data['crediti_chiusi']} | Aperti: {data['crediti_aperti']}"
        )
        print(f"-------------------------------------------------------------------------------------")
        print(f"  {'Rimborso ID':<12} | {'Data':<10} | {'Importo (€)':>11} | {'Credito Origine':<16} | {'Tipo Match':<12}")
        print(f"  {'-'*12}-+-{'-'*10}-+-{'-'*11}-+-{'-'*16}-+-{'-'*12}")

        for m in data["matches"]:
            target_str = f"ID {m.target_credito_id:04d}" if m.target_credito_id else "NESSUNO"
            print(
                f"  {m.rimborso_id:<12} | {m.data:<10} | {float(m.importo):>11.2f} | "
                f"{target_str:<16} | {m.categoria_match:<12}"
            )

    print("=" * 85)

    # Dry-run predefinito: richiede --apply esplicito per evitare collegamenti permanenti su rimborsi cumulativi ambigui
    if args.apply:
        n_updated = apply_fifo_links(results, exact_only=args.exact_only)
        print(f"\n[SUCCESSO] Aggiornati {n_updated} record di rimborso con 'credito_origine_id'.")
    else:
        print("\n[DRY-RUN] Nessun record modificato nel database.")
        print("Usa '--apply' per confermare i collegamenti o '--apply --exact-only' per collegare solo i match 1:1.")
    print("=" * 85)
