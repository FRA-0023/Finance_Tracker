"""
Adapter di persistenza SQLite per la gestione degli strumenti e delle operazioni di investimento.
Garantisce l'integrita referenziale e l'idempotenza crittografica tramite source_hash.
"""

from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Any
import sqlite3

from db import get_connection
from src.core.domain.models import OperazioneInvestimento
from src.core.ports.portfolio_repository import IPortfolioRepository


class SqlitePortfolioRepository(IPortfolioRepository):
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _get_conn(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    def get_or_create_instrument(
        self,
        ticker: str,
        nome: str,
        isin: Optional[str] = None,
        asset_class: str = "Azionario",
    ) -> int:
        clean_ticker = ticker.strip().upper()
        clean_nome = nome.strip() or clean_ticker
        clean_isin = isin.strip().upper() if isin else None

        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT id FROM strumenti_finanziari WHERE ticker = ?",
                (clean_ticker,),
            ).fetchone()
            if row:
                return row["id"]

            cur = conn.execute(
                """
                INSERT INTO strumenti_finanziari (ticker, isin, nome, asset_class, attivo)
                VALUES (?, ?, ?, ?, 1)
                """,
                (clean_ticker, clean_isin, clean_nome, asset_class),
            )
            conn.commit()
            return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def operation_hash_exists(self, source_hash: str) -> bool:
        if not source_hash:
            return False
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT 1 FROM operazioni_investimenti WHERE source_hash = ?",
                (source_hash,),
            ).fetchone()
            return row is not None
        finally:
            conn.close()

    def find_existing_operation(
        self,
        strumento_id: int,
        data: str,
        tipo_operazione: str,
        quote: Decimal,
        totale: Decimal,
    ) -> Optional[int]:
        conn = self._get_conn()
        try:
            # Secondo livello di deduplica oltre a source_hash: assorbe micro-scostamenti di formato/arrotondamento tra esportazioni broker
            row = conn.execute(
                """
                SELECT id FROM operazioni_investimenti
                WHERE strumento_id = ?
                  AND data = ?
                  AND tipo_operazione = ?
                  AND abs(quote - ?) < 0.0001
                  AND abs(totale - ?) < 0.01
                LIMIT 1
                """,
                (strumento_id, data, tipo_operazione, float(quote), float(totale)),
            ).fetchone()
            return int(row["id"]) if row else None
        finally:
            conn.close()

    def get_instrument_holdings(self, strumento_id: int) -> Decimal:
        conn = self._get_conn()
        try:
            row = conn.execute(
                """
                SELECT SUM(CASE WHEN tipo_operazione = 'acquisto' THEN quote WHEN tipo_operazione = 'vendita' THEN -quote ELSE 0 END) AS netto_quote
                FROM operazioni_investimenti
                WHERE strumento_id = ?
                """,
                (strumento_id,),
            ).fetchone()
            if row and row["netto_quote"] is not None:
                return Decimal(str(row["netto_quote"])).quantize(Decimal("0.0001"))
            return Decimal("0.0000")
        finally:
            conn.close()

    def save_operation(self, operation: OperazioneInvestimento) -> int:
        conn = self._get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO operazioni_investimenti (
                    transazione_id, strumento_id, data, tipo_operazione,
                    quote, prezzo_unitario, commissioni, totale, note, source_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    operation.transazione_id,
                    operation.strumento_id,
                    operation.data,
                    operation.tipo_operazione.value,
                    float(operation.quote),
                    float(operation.prezzo_unitario),
                    float(operation.commissioni),
                    float(operation.totale),
                    operation.note,
                    operation.source_hash,
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def get_portfolio_summary(self) -> List[Dict[str, Any]]:
        conn = self._get_conn()
        try:
            # La vista SQL v_portafoglio_sintesi centralizza PMC con commissioni, dividendi e total return per coerenza tra dashboard e report
            rows = conn.execute(
                """
                SELECT 
                    strumento_id, ticker, isin, nome, asset_class,
                    quote_possedute, totale_commissioni, capitale_investito_netto,
                    totale_dividendi, pmc, prezzo_attuale, valore_mercato,
                    plusvalenza_euro, rendimento_pct, total_return_euro,
                    total_return_pct, data_quotazione
                FROM v_portafoglio_sintesi
                ORDER BY capitale_investito_netto DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_all_operations(self) -> List[Dict[str, Any]]:
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """
                SELECT 
                    o.id, o.data, s.ticker, s.nome, s.asset_class,
                    o.tipo_operazione, o.quote, o.prezzo_unitario,
                    o.commissioni, o.totale, o.note, o.source_hash
                FROM operazioni_investimenti o
                JOIN strumenti_finanziari s ON o.strumento_id = s.id
                ORDER BY o.data DESC, o.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
