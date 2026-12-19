"""
Caso d'uso per la riconciliazione contabile FIFO delle partite di credito e rimborso.
Determina l'abbinamento cronologico tra rimborsi e crediti erogati.
"""

from collections import defaultdict
from decimal import Decimal
from typing import Dict, List, Any, Optional

from src.core.domain.models import MatchFifo
from src.core.ports.transaction_repository import ITransactionRepository


class ReconcileCreditsFifoUseCase:
    """
    Abbina i rimborsi ai crediti aperti in ordine cronologico (FIFO) per ciascuna controparte.
    Opera in aritmetica Decimal per evitare residui frazionari su rimborsi rateali multipli.
    """

    def __init__(self, tx_repo: ITransactionRepository):
        self.tx_repo = tx_repo

    def compute_matches(self, filter_controparte: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        raw_records = self.tx_repo.get_crediti_e_rimborsi(controparte=filter_controparte)

        grouped: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: {"crediti": [], "rimborsi": []})

        for r in raw_records:
            cp = r["controparte"].strip()
            item = {
                "id": r["id"],
                "data": r["data"],
                "importo": Decimal(str(r["importo"])),
                "descrizione": r.get("descrizione", ""),
                "credito_origine_id": r.get("credito_origine_id"),
            }
            if r["tipologia"] == "credito":
                item["residuo"] = Decimal(str(r["importo"]))
                grouped[cp]["crediti"].append(item)
            else:
                grouped[cp]["rimborsi"].append(item)

        results: Dict[str, Dict[str, Any]] = {}

        for cp, records in grouped.items():
            crediti = records["crediti"]
            rimborsi = records["rimborsi"]

            # Puntatore monotono sui crediti ordinati cronologicamente: garantisce estinzione FIFO dei prestiti più vecchi
            c_idx = 0
            matches: List[MatchFifo] = []

            for r in rimborsi:
                r_amount = r["importo"]
                r_remaining = r_amount
                matched_credits = []

                while r_remaining > Decimal("0.00") and c_idx < len(crediti):
                    c = crediti[c_idx]
                    if c["residuo"] <= Decimal("0.00"):
                        c_idx += 1
                        continue

                    if r_remaining == c["residuo"]:
                        matched_credits.append((c["id"], r_remaining, "ESATTO"))
                        c["residuo"] = Decimal("0.00")
                        r_remaining = Decimal("0.00")
                        c_idx += 1
                    elif r_remaining < c["residuo"]:
                        matched_credits.append((c["id"], r_remaining, "PARZIALE"))
                        c["residuo"] -= r_remaining
                        r_remaining = Decimal("0.00")
                    else:
                        # Il rimborso eccede il credito corrente e prosegue sul successivo (match cumulativo 1:N)
                        matched_credits.append((c["id"], c["residuo"], "CUMULATIVO_QUOTA"))
                        r_remaining -= c["residuo"]
                        c["residuo"] = Decimal("0.00")
                        c_idx += 1

                if r_remaining > Decimal("0.00"):
                    # Segnala incassi superiori ai crediti registrati per ispezione manuale prima del collegamento
                    matched_credits.append((None, r_remaining, "ECCEDENZA_SENZA_CREDITO"))

                # Nello schema relazionale credito_origine_id è una singola FK: per i cumulativi si aggancia al primo credito estinto
                target_id = matched_credits[0][0] if matched_credits and matched_credits[0][0] else None
                cat_match = "ESATTO" if len(matched_credits) == 1 and matched_credits[0][2] == "ESATTO" else (
                    "PARZIALE" if len(matched_credits) == 1 and matched_credits[0][2] == "PARZIALE" else "CUMULATIVO"
                )

                matches.append(
                    MatchFifo(
                        rimborso_id=r["id"],
                        data=r["data"],
                        importo=r_amount,
                        target_credito_id=target_id,
                        categoria_match=cat_match,
                        dettagli=matched_credits,
                    )
                )

            results[cp] = {
                "totale_erogato": sum(c["importo"] for c in crediti),
                "totale_rimborsato": sum(r["importo"] for r in rimborsi),
                "residuo_totale": sum(c["residuo"] for c in crediti),
                "crediti_aperti": sum(1 for c in crediti if c["residuo"] > Decimal("0.00")),
                "crediti_chiusi": sum(1 for c in crediti if c["residuo"] <= Decimal("0.00")),
                "matches": matches,
            }

        return results

    def apply_matches(self, matches_per_cp: Dict[str, Dict[str, Any]], exact_only: bool = False) -> int:
        updated = 0
        for _cp, data in matches_per_cp.items():
            for m in data["matches"]:
                if not m.target_credito_id:
                    continue
                # exact_only esclude i rimborsi multi-credito (1:N) che perderebbero granularità in una singola FK
                if exact_only and m.categoria_match == "CUMULATIVO":
                    continue
                ok = self.tx_repo.update_credito_origine(m.rimborso_id, m.target_credito_id)
                if ok:
                    updated += 1
        return updated
