"""
Caso d'uso per l'ingestione deterministica di operazioni da intermediari finanziari (Excel e CSV).
Orchestra la lettura tabellare, la validazione dei valori, la deduplicazione multi-livello
e la persistenza relazionale delle operazioni di portafoglio.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import io
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from src.core.domain.models import OperazioneInvestimento, TipoOperazioneInvestimento
from src.core.ports.portfolio_repository import IPortfolioRepository
from src.core.usecases.ingest_broker.file_reader import (
    extract_records_from_excel,
    read_tabular_source,
)
from src.core.usecases.ingest_broker.instrument_catalog import (
    ISIN_TO_TICKER_MAP,
    detect_asset_class,
)
from src.core.usecases.ingest_broker.operation_values import (
    reconcile_amounts,
    resolve_operation_type,
)
from src.core.usecases.ingest_broker.value_parsing import (
    match_column,
    parse_date,
    parse_decimal,
)


@dataclass
class IngestResult:
    totale_righe: int
    operazioni_inserite: int
    operazioni_duplicate: int
    errori: List[str]


class IngestBrokerCsvUseCase:
    def __init__(self, portfolio_repo: IPortfolioRepository, market_price_adapter: Optional[Any] = None):
        self.portfolio_repo = portfolio_repo
        self.market_price_adapter = market_price_adapter

    def _detect_asset_class(
        self,
        ticker: str,
        nome: str,
        isin: Optional[str] = None,
        explicit_class: Optional[str] = None,
    ) -> str:
        return detect_asset_class(ticker, nome, isin, explicit_class)

    def _parse_decimal(self, val: Any) -> Optional[Decimal]:
        return parse_decimal(val)

    def _parse_date(self, val: Any) -> Optional[str]:
        return parse_date(val)

    def _match_column(self, header_candidates: List[str], available_headers: List[str]) -> Optional[str]:
        return match_column(header_candidates, available_headers)

    def _extract_records_from_excel(
        self, excel_source: Union[Path, io.BytesIO]
    ) -> Tuple[List[str], List[Dict[str, Any]]]:
        return extract_records_from_excel(excel_source)

    def execute(
        self,
        file_source: Union[str, Path, io.StringIO, io.BytesIO],
        asset_class_default: str = "Azionario",
    ) -> IngestResult:
        tabular_data, read_error = read_tabular_source(file_source)
        if read_error is not None or tabular_data is None:
            return IngestResult(0, 0, 0, [read_error or "Impossibile leggere i dati dal file."])

        fields, rows_data = tabular_data
        if not fields:
            return IngestResult(0, 0, 0, ["Intestazione delle colonne mancante o non leggibile."])

        col_date = match_column(["data valuta", "data", "date", "datum", "timestamp", "giorno", "data operazione"], fields)
        col_isin = match_column(["isin", "codice isin"], fields)
        col_ticker = match_column(["ticker", "simbolo", "symbol", "asset"], fields)
        col_titolo = match_column(["titolo", "prodotto", "strumento", "nome", "name"], fields)
        col_desc = match_column(["descrizione", "causale", "note", "dettagli"], fields)
        col_tipo = match_column(["tipo operazione", "tipo", "type", "azione", "side"], fields)
        col_segno = match_column(["segno", "direzione", "sign"], fields)
        col_quote = match_column(["quantita", "quantità", "quote", "shares", "volume", "pezzi", "qty"], fields)
        col_prezzo = match_column(["prezzo", "prezzo unitario", "price", "kurs", "costo", "corso"], fields)
        col_comm = match_column(["commissioni amministrato", "commissioni", "fee", "costi", "spese", "oneri"], fields)
        col_totale = match_column(["controvalore", "totale", "total", "importo", "amount"], fields)
        col_asset_class = match_column(["asset_class", "classe", "categoria"], fields)

        if not col_date:
            col_date = match_column(["operazione"], fields)

        if not col_date or (not col_ticker and not col_isin):
            return IngestResult(
                0,
                0,
                0,
                [f"Colonne obbligatorie non individuate (richieste data e almeno ticker o ISIN). Colonne presenti: {fields}"],
            )

        totale_righe = 0
        inserite = 0
        duplicate = 0
        errori = []

        seen_hashes_in_batch: Set[str] = set()
        seen_semantic_in_batch: Set[Tuple[int, str, str, str, str]] = set()

        for idx, row in enumerate(rows_data, start=2):
            totale_righe += 1
            dt = parse_date(row.get(col_date))

            if not dt:
                errori.append(f"Riga {idx}: Data non valorizzata o formato non decodificabile ({row.get(col_date)}).")
                continue

            try:
                dt_parsed = date.fromisoformat(dt)
            except Exception:
                errori.append(f"Riga {idx}: Formato data non valido ({dt}).")
                continue

            if dt_parsed > date.today() + timedelta(days=1):
                errori.append(f"Riga {idx}: Data futura non consentita ({dt}).")
                continue
            if dt_parsed < date(2000, 1, 1):
                errori.append(f"Riga {idx}: Data antecedente all'anno 2000 non ammessa ({dt}).")
                continue

            raw_isin = str(row.get(col_isin) or "").strip().upper() if col_isin else ""
            isin = raw_isin if len(raw_isin) == 12 and raw_isin.startswith(("IT", "US", "IE", "LU", "DE", "FR", "GB", "NL", "CH")) else None

            raw_ticker = str(row.get(col_ticker) or "").strip().upper() if col_ticker else ""
            if raw_ticker:
                ticker = raw_ticker
            elif isin and isin in ISIN_TO_TICKER_MAP:
                ticker = ISIN_TO_TICKER_MAP[isin]
            elif isin:
                ticker = isin
            else:
                ticker = ""

            if not ticker:
                errori.append(f"Riga {idx}: Strumento non identificabile (ISIN={raw_isin}, Ticker={raw_ticker}).")
                continue

            nome = str((row.get(col_titolo) if col_titolo else None) or (row.get(col_desc) if col_desc else None) or ticker).strip()
            raw_asset_class = str(row.get(col_asset_class) or asset_class_default).strip() if col_asset_class else asset_class_default
            asset_class = detect_asset_class(ticker=ticker, nome=nome, isin=isin, explicit_class=raw_asset_class)

            desc_raw = str(row.get(col_desc) or "").strip().lower() if col_desc else ""
            tipo_raw = str(row.get(col_tipo) or "").strip().lower() if col_tipo else ""
            segno_raw = str(row.get(col_segno) or "").strip().upper() if col_segno else ""

            tipo_op = resolve_operation_type(desc_raw, tipo_raw, segno_raw)

            quote_val = parse_decimal(row.get(col_quote)) if col_quote else None
            prezzo_val = parse_decimal(row.get(col_prezzo)) if col_prezzo else None
            comm_val = parse_decimal(row.get(col_comm)) if col_comm else Decimal("0.00")
            totale_val = parse_decimal(row.get(col_totale)) if col_totale else None

            amounts, amount_error = reconcile_amounts(
                tipo_op=tipo_op,
                ticker=ticker,
                quote_val=quote_val,
                prezzo_val=prezzo_val,
                comm_val=comm_val,
                totale_val=totale_val,
                has_quote_col=bool(col_quote),
                has_prezzo_col=bool(col_prezzo),
                has_totale_col=bool(col_totale),
            )

            if amount_error is not None or amounts is None:
                errori.append(f"Riga {idx} {amount_error}")
                continue

            quote = amounts.quote
            prezzo = amounts.prezzo
            comm = amounts.commissioni
            totale = amounts.totale

            h_payload = f"{dt}|{ticker}|{tipo_op.value}|{quote:.4f}|{prezzo:.4f}|{totale:.2f}"
            source_hash = hashlib.sha256(h_payload.encode("utf-8")).hexdigest()

            if source_hash in seen_hashes_in_batch:
                duplicate += 1
                continue

            if self.portfolio_repo.operation_hash_exists(source_hash):
                duplicate += 1
                seen_hashes_in_batch.add(source_hash)
                continue

            strumento_id = self.portfolio_repo.get_or_create_instrument(
                ticker=ticker,
                nome=nome,
                isin=isin,
                asset_class=asset_class,
            )

            existing_semantic_id = self.portfolio_repo.find_existing_operation(
                strumento_id=strumento_id,
                data=dt,
                tipo_operazione=tipo_op.value,
                quote=quote,
                totale=totale,
            )
            semantic_key = (strumento_id, dt, tipo_op.value, f"{quote:.4f}", f"{totale:.2f}")

            if existing_semantic_id is not None or semantic_key in seen_semantic_in_batch:
                duplicate += 1
                seen_hashes_in_batch.add(source_hash)
                seen_semantic_in_batch.add(semantic_key)
                continue

            if tipo_op == TipoOperazioneInvestimento.VENDITA:
                current_holdings = self.portfolio_repo.get_instrument_holdings(strumento_id)
                if quote > current_holdings:
                    errori.append(
                        f"Riga {idx} ({ticker}): Vendita di {quote} quote eccede le quote possedute in portafoglio ({current_holdings})."
                    )
                    continue

            seen_hashes_in_batch.add(source_hash)
            seen_semantic_in_batch.add(semantic_key)

            op = OperazioneInvestimento(
                id=None,
                strumento_id=strumento_id,
                data=dt,
                tipo_operazione=tipo_op,
                quote=quote,
                prezzo_unitario=prezzo,
                commissioni=comm,
                totale=totale,
                note="Importato da file intermediario",
                source_hash=source_hash,
            )

            self.portfolio_repo.save_operation(op)
            inserite += 1

        if inserite > 0 and self.market_price_adapter is not None:
            try:
                self.market_price_adapter.update_portfolio_prices()
            except Exception:
                pass

        return IngestResult(
            totale_righe=totale_righe,
            operazioni_inserite=inserite,
            operazioni_duplicate=duplicate,
            errori=errori,
        )
