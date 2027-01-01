"""
Adapter SQLite per la persistenza e l'aggregazione dei saldi patrimoniali annuali.
"""

from pathlib import Path
import sqlite3
from typing import Dict, List, Tuple

from db import get_connection
from src.core.ports.patrimonio_repository import IPatrimonioRepository, SaldoPatrimonialeRecord


def ensure_year_rollover(conn: sqlite3.Connection, target_year: int) -> int:
    """
    Se target_year non ha ancora alcuna riga in saldi_patrimonio_annuali, copia
    tutte le voci di chiusura dell'ultimo esercizio precedente (disponibilita liquide,
    debiti, immobilizzazioni) come saldi di apertura del nuovo anno.
    """
    has_target = conn.execute(
        "SELECT 1 FROM saldi_patrimonio_annuali WHERE anno = ? LIMIT 1;",
        (target_year,),
    ).fetchone()
    if has_target:
        return 0

    prev_row = conn.execute(
        "SELECT MAX(anno) AS prev_anno FROM saldi_patrimonio_annuali WHERE anno < ?;",
        (target_year,),
    ).fetchone()
    if not prev_row or prev_row["prev_anno"] is None:
        return 0

    prev_year = int(prev_row["prev_anno"])
    opening_date = f"{target_year}-01-01"
    source_label = f"Riporto Automatico Esercizio {prev_year}"

    cur = conn.execute(
        """
        INSERT OR IGNORE INTO saldi_patrimonio_annuali (
            anno, sezione, voce, importo, data_rilevazione, source_file, creato_il
        )
        SELECT
            ?, sezione, voce, importo, ?, ?, datetime('now', 'localtime')
        FROM saldi_patrimonio_annuali
        WHERE anno = ?;
        """,
        (target_year, opening_date, source_label, prev_year),
    )
    return cur.rowcount


class SqlitePatrimonioRepository(IPatrimonioRepository):
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS saldi_patrimonio_annuali (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                anno INTEGER NOT NULL,
                sezione TEXT NOT NULL,
                voce TEXT NOT NULL,
                importo REAL NOT NULL,
                data_rilevazione TEXT NOT NULL,
                source_file TEXT NOT NULL,
                creato_il TEXT DEFAULT (datetime('now', 'localtime')),
                UNIQUE(anno, sezione, voce)
            );
            """
        )

    def upsert_annual_balances(
        self,
        records: List[SaldoPatrimonialeRecord],
        anni: List[int],
    ) -> Tuple[int, Dict[int, float], Dict[int, float], Dict[int, float]]:
        conn = get_connection(self.db_path)
        liquidita: Dict[int, float] = {}
        materiali: Dict[int, float] = {}
        finanziari: Dict[int, float] = {}
        try:
            self._ensure_table(conn)
            for yr in sorted({int(rec.anno) for rec in records}):
                ensure_year_rollover(conn, yr)
            cur = conn.cursor()
            for rec in records:
                # Upsert su (anno, sezione, voce): consente re-importazioni idempotenti dei fogli Excel senza duplicare saldi
                cur.execute(
                    """
                    INSERT INTO saldi_patrimonio_annuali (
                        anno, sezione, voce, importo, data_rilevazione, source_file
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(anno, sezione, voce) DO UPDATE SET
                        importo = excluded.importo,
                        data_rilevazione = excluded.data_rilevazione,
                        source_file = excluded.source_file;
                    """,
                    (rec.anno, rec.sezione, rec.voce, rec.importo, rec.data_rilevazione, rec.source_file),
                )
            conn.commit()

            for yr in anni:
                cur.execute(
                    "SELECT SUM(importo) FROM saldi_patrimonio_annuali WHERE anno = ? AND sezione = 'disponibilita_liquide'",
                    (yr,),
                )
                liquidita[yr] = round(cur.fetchone()[0] or 0.0, 2)

                cur.execute(
                    "SELECT SUM(importo) FROM saldi_patrimonio_annuali WHERE anno = ? AND sezione = 'immobilizzazioni_materiali'",
                    (yr,),
                )
                materiali[yr] = round(cur.fetchone()[0] or 0.0, 2)

                cur.execute(
                    "SELECT SUM(importo) FROM saldi_patrimonio_annuali WHERE anno = ? AND sezione = 'immobilizzazioni_finanziarie'",
                    (yr,),
                )
                finanziari[yr] = round(cur.fetchone()[0] or 0.0, 2)

            return len(records), liquidita, materiali, finanziari
        finally:
            conn.close()
