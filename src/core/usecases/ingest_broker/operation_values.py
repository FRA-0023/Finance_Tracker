"""
Classificazione del tipo di operazione e validazione/riconciliazione dei valori numerici di una riga.
Ogni funzione restituisce un esito esplicito (valori oppure messaggio di errore) senza effetti collaterali.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from src.core.domain.models import TipoOperazioneInvestimento


@dataclass
class OperationAmounts:
    quote: Decimal
    prezzo: Decimal
    commissioni: Decimal
    totale: Decimal


def resolve_operation_type(desc_raw: str, tipo_raw: str, segno_raw: str) -> TipoOperazioneInvestimento:
    combined_desc = f"{desc_raw} {tipo_raw}"

    if "dividendo" in combined_desc or "cedola" in combined_desc:
        return TipoOperazioneInvestimento.DIVIDENDO
    if segno_raw in ["A", "-", "D"]:
        return TipoOperazioneInvestimento.ACQUISTO
    if segno_raw in ["V", "+", "C"]:
        return TipoOperazioneInvestimento.VENDITA
    if any(k in combined_desc for k in ["acquisto", "buy", "sottoscrizione", "compravendita"]):
        return TipoOperazioneInvestimento.ACQUISTO
    if any(k in combined_desc for k in ["vendita", "sell", "alienazione", "rimborso"]) and "compravendita" not in combined_desc:
        return TipoOperazioneInvestimento.VENDITA
    return TipoOperazioneInvestimento.ACQUISTO


def reconcile_amounts(
    tipo_op: TipoOperazioneInvestimento,
    ticker: str,
    quote_val: Optional[Decimal],
    prezzo_val: Optional[Decimal],
    comm_val: Optional[Decimal],
    totale_val: Optional[Decimal],
    has_quote_col: bool,
    has_prezzo_col: bool,
    has_totale_col: bool,
) -> "tuple[Optional[OperationAmounts], Optional[str]]":
    """
    Verifica positivita e quadratura di quote, prezzo, commissioni e controvalore.
    Restituisce (importi, None) se valida oppure (None, messaggio) se la riga va scartata.
    """
    quote = abs(quote_val) if quote_val is not None else None
    prezzo = abs(prezzo_val) if prezzo_val is not None else None
    comm = abs(comm_val) if comm_val is not None else Decimal("0.00")
    totale = abs(totale_val) if totale_val is not None else None

    # Validazione esplicita per impedire quote o prezzi zero/negativi mascherati
    if tipo_op in [TipoOperazioneInvestimento.ACQUISTO, TipoOperazioneInvestimento.VENDITA]:
        if has_quote_col and quote_val is not None and quote_val <= Decimal("0.0000"):
            return None, f"({ticker}): Quantitativo quote non valido o non positivo ({quote_val})."
        if has_prezzo_col and prezzo_val is not None and prezzo_val <= Decimal("0.00"):
            return None, f"({ticker}): Prezzo unitario non valido o non positivo ({prezzo_val})."
        if has_totale_col and totale_val is not None and totale_val <= Decimal("0.00"):
            return None, f"({ticker}): Controvalore totale non valido o non positivo ({totale_val})."

    if tipo_op == TipoOperazioneInvestimento.DIVIDENDO:
        if quote is None or quote <= 0:
            quote = Decimal("1.0")
        if prezzo is None:
            prezzo = Decimal("0.00")
        if totale is None or totale <= Decimal("0.00"):
            return None, f"({ticker}): Provento cedolare/dividendo nullo o non valido ({totale_val})."
        return OperationAmounts(quote, prezzo, comm, totale), None

    if quote and prezzo and totale is None:
        totale = (quote * prezzo) + comm if tipo_op == TipoOperazioneInvestimento.ACQUISTO else (quote * prezzo) - comm
    elif quote and totale and (prezzo is None or prezzo == 0):
        net_for_price = (totale - comm) if tipo_op == TipoOperazioneInvestimento.ACQUISTO else (totale + comm)
        prezzo = (net_for_price / quote) if quote > 0 else Decimal("0.00")
    elif prezzo and totale and (quote is None or quote == 0):
        net_for_quote = (totale - comm) if tipo_op == TipoOperazioneInvestimento.ACQUISTO else (totale + comm)
        quote = (net_for_quote / prezzo) if prezzo > 0 else Decimal("0.00")
    elif quote and prezzo and totale is not None and comm > 0:
        raw_prod = quote * prezzo
        if abs(totale - raw_prod) < Decimal("0.05"):
            totale = totale + comm if tipo_op == TipoOperazioneInvestimento.ACQUISTO else totale - comm

    if quote is None or quote <= Decimal("0.0000"):
        return None, f"({ticker}): Quantitativo quote nullo o non positivo ({quote_val})."
    if prezzo is None or prezzo <= Decimal("0.00"):
        return None, f"({ticker}): Prezzo unitario nullo o non positivo ({prezzo_val})."
    if totale is None or totale <= Decimal("0.00"):
        return None, f"({ticker}): Controvalore totale nullo o non positivo ({totale_val})."

    # Controllo di quadratura aritmetica (Quote * Prezzo rispetto a Totale)
    raw_prod = quote * prezzo
    delta_with_comm = abs(totale - ((raw_prod + comm) if tipo_op == TipoOperazioneInvestimento.ACQUISTO else (raw_prod - comm)))
    delta_no_comm = abs(totale - raw_prod)
    min_delta = min(delta_with_comm, delta_no_comm)

    if min_delta > Decimal("1.00") and raw_prod > 0 and (min_delta / raw_prod) > Decimal("0.05"):
        return None, (
            f"({ticker}): Incongruenza aritmetica tra Quote ({quote}), Prezzo ({prezzo} €) e Totale ({totale} €). "
            f"Valore teorico atteso ~{raw_prod:.2f} €."
        )

    return OperationAmounts(quote, prezzo, comm, totale), None
