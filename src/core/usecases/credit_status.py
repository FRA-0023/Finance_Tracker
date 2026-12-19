"""
Stato delle partite di credito per singola erogazione.
Ogni rimborso estingue in ordine FIFO solo i crediti gia erogati alla sua data.
L'eccedenza di un rimborso senza crediti aperti (es. partite pre-ledger) si perde e
non copre crediti emessi dopo.
"""

from typing import Any, Dict, List

import pandas as pd

COLUMNS = [
    "credito_id", "data_erogazione", "controparte", "importo_erogato", "totale_rimborsato",
    "debito_residuo", "stato_credito", "ultima_data_rimborso", "descrizione",
]

EXCLUDED_COUNTERPARTIES = {
    "Fabio",
    "Riporto Crediti Pregressi (2022)",
    "Non specificata",
    "EasyJet",
}


def compute_credit_status(df_tx: pd.DataFrame) -> pd.DataFrame:
    if df_tx is None or df_tx.empty:
        return pd.DataFrame(columns=COLUMNS)

    mov = df_tx[df_tx["tipologia"].isin(["credito", "rimborso_credito"])].copy()
    mov["controparte"] = mov["controparte"].fillna("Non specificata").astype(str).str.strip()
    mov = mov[~mov["controparte"].isin(EXCLUDED_COUNTERPARTIES)]
    # A parita di data il credito precede il rimborso, cosi un saldo nello stesso giorno chiude la partita
    mov["_ord"] = (mov["tipologia"] != "credito").astype(int)
    mov = mov.sort_values(["data", "_ord", "id"])

    rows: List[Dict[str, Any]] = []
    for cp, grp in mov.groupby("controparte", sort=False):
        open_credits: List[Dict[str, Any]] = []
        all_credits: List[Dict[str, Any]] = []
        ultima_rimborso = None
        for r in grp.itertuples(index=False):
            importo = round(float(r.importo), 2)
            if r.tipologia == "credito":
                item = {
                    "credito_id": int(r.id),
                    "data_erogazione": r.data,
                    "controparte": cp,
                    "importo_erogato": importo,
                    "rimborsato": 0.0,
                    "descrizione": r.descrizione,
                }
                open_credits.append(item)
                all_credits.append(item)
            else:
                ultima_rimborso = r.data
                left = importo
                while left > 0.005 and open_credits:
                    c = open_credits[0]
                    due = round(c["importo_erogato"] - c["rimborsato"], 2)
                    pay = min(left, due)
                    c["rimborsato"] = round(c["rimborsato"] + pay, 2)
                    left = round(left - pay, 2)
                    if round(c["importo_erogato"] - c["rimborsato"], 2) <= 0.005:
                        open_credits.pop(0)
        for c in all_credits:
            residuo = max(round(c["importo_erogato"] - c["rimborsato"], 2), 0.0)
            if residuo <= 0.005:
                stato = "CHIUSO"
            elif c["rimborsato"] > 0.005:
                stato = "PARZIALE"
            else:
                stato = "APERTO"
            rows.append({
                "credito_id": c["credito_id"],
                "data_erogazione": c["data_erogazione"],
                "controparte": cp,
                "importo_erogato": c["importo_erogato"],
                "totale_rimborsato": c["rimborsato"],
                "debito_residuo": residuo,
                "stato_credito": stato,
                "ultima_data_rimborso": ultima_rimborso,
                "descrizione": c["descrizione"],
            })

    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out.sort_values(["debito_residuo", "data_erogazione"], ascending=[False, True]).reset_index(drop=True)
