"""
Modulo di utilita per l'audit e la normalizzazione delle controparti storiche.
Risolve incongruenze di casing (es. 'familiare' vs 'Familiare'), segnaposto ('-') e refusi
nelle partite di credito e rimborso garantendo coerenza per le viste aggregate.
"""

import argparse
import sqlite3
from typing import List, Tuple, Dict, Any
from config import DATABASE_PATH
import db


def audit_counterparties(db_path=DATABASE_PATH) -> List[Dict[str, Any]]:
    """
    Individua le transazioni con controparti anomale o disallineate rispetto alle ancore testuali.
    """
    conn = db.get_connection(db_path)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id, data, tipologia, importo, controparte, descrizione
        FROM transazioni
        WHERE tipologia IN ('credito', 'rimborso_credito')
        ORDER BY data ASC, id ASC;
        """
    )
    rows = cur.fetchall()
    conn.close()

    proposals: List[Dict[str, Any]] = []

    for r in rows:
        _id = r["id"]
        dt = r["data"]
        tipo = r["tipologia"]
        imp = r["importo"]
        cp = r["controparte"]
        desc = r["descrizione"] or ""

        cp_clean = cp.strip()
        nuova_cp = None
        motivo = ""

        # Regola 1: Casing (es. 'familiare' -> 'Familiare')
        if cp_clean.lower() == "familiare" and cp_clean != "Familiare":
            nuova_cp = "Familiare"
            motivo = "Uniformazione casing a Title Case"

        # Regola 2: Segnaposto '-' con indicazione esplicita nella descrizione
        elif cp_clean == "-" and "familiare" in desc.lower():
            nuova_cp = "Familiare"
            motivo = "Riconciliazione controparte da descrizione"

        # Regola 3: 'Me' inserito al posto del debitore effettivo indicato nella causale
        elif cp_clean.lower() == "me" and "familiare" in desc.lower():
            nuova_cp = "Familiare"
            motivo = "Correzione verso effettivo da descrizione"

        # Regola 4: Numeri di giorno inseriti nella colonna controparte nei dati 2022 o dicitura provvisoria
        elif cp_clean in ("5", "6", "12", "21", "24", "27") and dt.startswith("2022"):
            nuova_cp = "Riporto Crediti Pregressi (2022)"
            motivo = "Raggruppamento partita storica 2022 (giorno in colonna)"

        elif cp_clean.lower() == "crediti_2022":
            nuova_cp = "Riporto Crediti Pregressi (2022)"
            motivo = "Uniformazione dicitura carryover crediti pregressi"

        if nuova_cp and nuova_cp != cp_clean:
            proposals.append({
                "id": _id,
                "data": dt,
                "tipologia": tipo,
                "importo": imp,
                "attuale": cp,
                "proposta": nuova_cp,
                "motivo": motivo,
                "descrizione": desc,
            })

    return proposals


def apply_normalization(proposals: List[Dict[str, Any]], db_path=DATABASE_PATH) -> int:
    """
    Applica le normalizzazioni proposte in un'unica transazione atomica SQLite.
    """
    if not proposals:
        return 0

    with db.transaction(db_path) as cur:
        for p in proposals:
            cur.execute(
                """
                UPDATE transazioni
                SET controparte = ?
                WHERE id = ?;
                """,
                (p["proposta"], p["id"]),
            )

    return len(proposals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Normalizzazione controparti per partite di credito/rimborso.")
    parser.add_argument("--apply", action="store_true", help="Applica le modifiche nel database (default: dry-run)")

    args = parser.parse_args()

    proposals = audit_counterparties()

    print("=" * 80)
    print("           AUDIT & NORMALIZZAZIONE CONTROPARTI STORICHE")
    print("=" * 80)

    if not proposals:
        print("Nessuna anomalia riscontrata. Tutte le controparti sono gia normalizzate.")
    else:
        print(f"Rilevate {len(proposals)} transazioni con discrepanze di normalizzazione:\n")
        print(f"{'ID':<6} | {'Data':<10} | {'Tipo':<16} | {'Importo (€)':>11} | {'Attuale':<12} | {'Proposta':<14} | {'Motivo'}")
        print("-" * 95)
        for p in proposals:
            print(
                f"{p['id']:<6} | {p['data']:<10} | {p['tipologia']:<16} | "
                f"{p['importo']:>11.2f} | {p['attuale']:<12} | {p['proposta']:<14} | {p['motivo']}"
            )

        print("-" * 95)
        if args.apply:
            n = apply_normalization(proposals)
            print(f"\n[SUCCESSO] Applicate con successo {n} normalizzazioni nel database.")
        else:
            print("\n[DRY-RUN] Nessuna modifica apportata. Esegui con '--apply' per confermare.")
    print("=" * 80)
