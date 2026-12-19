"""
Adapter di persistenza SQLite per il modulo strategico entrate e diversificazione ricavi.
Implementa IIncomeRepository interrogando le tabelle sorgenti_entrate, entrate_dettaglio
e le viste analitiche dedicate.
"""

from pathlib import Path
import sqlite3
from typing import List, Optional, Dict, Any

from db import get_connection
from src.core.domain.models import SorgenteEntrata, NaturaEntrata, CanaleEntrata
from src.core.ports.income_repository import IIncomeRepository


class SqliteIncomeRepository(IIncomeRepository):
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _get_connection(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    def get_all_sources(self) -> List[SorgenteEntrata]:
        conn = self._get_connection()
        try:
            rows = conn.execute(
                "SELECT * FROM sorgenti_entrate ORDER BY canale ASC, nome ASC;"
            ).fetchall()
            sources = []
            for r in rows:
                # Ripiego difensivo su valori legacy fuori enum per tollerare record storici senza interrompere la vista entrate
                try:
                    canale_enum = CanaleEntrata(r["canale"])
                except ValueError:
                    canale_enum = CanaleEntrata.STRAORDINARIE
                try:
                    natura_enum = NaturaEntrata(r["natura"])
                except ValueError:
                    natura_enum = NaturaEntrata.UNA_TANTUM

                sources.append(
                    SorgenteEntrata(
                        id=r["id"],
                        nome=r["nome"],
                        natura=natura_enum,
                        canale=canale_enum,
                        controparte_principale=r["controparte_principale"],
                        attiva=bool(r["attiva"]),
                        note=r["note"],
                    )
                )
            return sources
        finally:
            conn.close()

    def get_income_details(self, filtro_anno: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            if filtro_anno:
                rows = conn.execute(
                    "SELECT * FROM v_entrate_dettaglio WHERE anno = ? ORDER BY data DESC, transazione_id DESC;",
                    (str(filtro_anno),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM v_entrate_dettaglio ORDER BY data DESC, transazione_id DESC;"
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_income_diversification(self, filtro_anno: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            if filtro_anno:
                rows = conn.execute(
                    "SELECT * FROM v_diversificazione_entrate_mensile WHERE substr(periodo, 1, 4) = ? ORDER BY periodo DESC, importo_sorgente DESC;",
                    (str(filtro_anno),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM v_diversificazione_entrate_mensile ORDER BY periodo DESC, importo_sorgente DESC;"
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_wealth_wedge_series(self) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            rows = conn.execute(
                "SELECT * FROM v_capacita_generazione_economica ORDER BY periodo ASC;"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def classify_transaction(
        self,
        transazione_id: int,
        sorgente_id: int,
        progetto_commessa: Optional[str] = None,
    ) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                # Upsert su transazione_id: rende idempotente la riclassificazione ripetuta dalla UI
                conn.execute(
                    """
                    INSERT INTO entrate_dettaglio (transazione_id, sorgente_id, progetto_commessa)
                    VALUES (?, ?, ?)
                    ON CONFLICT(transazione_id) DO UPDATE SET
                        sorgente_id = excluded.sorgente_id,
                        progetto_commessa = excluded.progetto_commessa;
                    """,
                    (transazione_id, sorgente_id, progetto_commessa),
                )
            return True
        finally:
            conn.close()

    def get_classification_by_tx_id(self, transazione_id: int) -> Optional[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            row = conn.execute(
                """
                SELECT transazione_id, sorgente_id, progetto_commessa, ore_stimate, tasso_orario_calcolato
                FROM entrate_dettaglio
                WHERE transazione_id = ?;
                """,
                (transazione_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def remove_classification(self, transazione_id: int) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "DELETE FROM entrate_dettaglio WHERE transazione_id = ?;",
                    (transazione_id,),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def add_source(
        self,
        nome: str,
        natura: str,
        canale: str,
        controparte: Optional[str] = None,
        note: Optional[str] = None,
    ) -> int:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO sorgenti_entrate (nome, natura, canale, controparte_principale, note)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (nome, natura, canale, controparte, note),
                )
                return int(cur.lastrowid or 0)
        finally:
            conn.close()
