"""
Adapter SQLite per la gestione delle regole ricorrenti e delle occorrenze in attesa.
Garantisce atomicita della conferma nel ledger e idempotenza tramite vincolo UNIQUE.
"""

from datetime import datetime
from decimal import Decimal
import hashlib
from pathlib import Path
import sqlite3
from typing import List, Optional

from db import get_connection
from src.adapters.outbound.persistence.sqlite_transaction_repo import apply_liquidity_delta
from src.core.domain.exceptions import TransactionNotFoundError, ValidationError
from src.core.domain.models import (
    FrequenzaRicorrenza,
    OccorrenzaRicorrente,
    Ricorrenza,
    StatoOccorrenza,
    StatoRicorrenza,
    TipologiaMovimento,
    Transazione,
)
from src.core.ports.recurring_repository import IRecurringRepository


class SqliteRecurringRepository(IRecurringRepository):
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._schema_ensured = False

    def _get_connection(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    def ensure_schema(self) -> None:
        if self._schema_ensured:
            return
        conn = self._get_connection()
        try:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS ricorrenze (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        nome TEXT NOT NULL,
                        tipologia TEXT NOT NULL CHECK (tipologia IN ('spesa', 'entrata')),
                        importo REAL NOT NULL CHECK (importo > 0),
                        conto_id INTEGER NOT NULL REFERENCES conti(id) ON DELETE RESTRICT,
                        categoria_id INTEGER REFERENCES categorie(id) ON DELETE RESTRICT,
                        sorgente_id INTEGER REFERENCES sorgenti_entrate(id) ON DELETE SET NULL,
                        descrizione TEXT NOT NULL DEFAULT '',
                        frequenza TEXT NOT NULL DEFAULT 'mensile' CHECK (frequenza IN ('settimanale', 'mensile', 'trimestrale', 'annuale')),
                        giorno_ancora INTEGER NOT NULL CHECK (giorno_ancora BETWEEN 1 AND 31),
                        data_inizio TEXT NOT NULL,
                        prossima_data TEXT NOT NULL,
                        data_fine TEXT,
                        stato TEXT NOT NULL DEFAULT 'attiva' CHECK (stato IN ('attiva', 'pausa', 'terminata')),
                        origin_key TEXT UNIQUE,
                        terminata_il TEXT,
                        creato_il TEXT DEFAULT (datetime('now', 'localtime')),
                        CHECK (
                            (tipologia = 'spesa' AND categoria_id IS NOT NULL) OR
                            (tipologia = 'entrata' AND categoria_id IS NULL)
                        )
                    );

                    CREATE INDEX IF NOT EXISTS idx_ricorrenze_stato_data
                        ON ricorrenze(stato, prossima_data);

                    CREATE TABLE IF NOT EXISTS occorrenze_ricorrenti (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ricorrenza_id INTEGER NOT NULL REFERENCES ricorrenze(id) ON DELETE CASCADE,
                        data_prevista TEXT NOT NULL,
                        data_effettiva TEXT NOT NULL,
                        tipologia TEXT NOT NULL CHECK (tipologia IN ('spesa', 'entrata')),
                        importo REAL NOT NULL CHECK (importo > 0),
                        conto_id INTEGER NOT NULL REFERENCES conti(id) ON DELETE RESTRICT,
                        categoria_id INTEGER REFERENCES categorie(id) ON DELETE RESTRICT,
                        sorgente_id INTEGER REFERENCES sorgenti_entrate(id) ON DELETE SET NULL,
                        descrizione TEXT NOT NULL DEFAULT '',
                        stato TEXT NOT NULL DEFAULT 'pending' CHECK (stato IN ('pending', 'confermata', 'saltata', 'negata')),
                        transazione_id INTEGER REFERENCES transazioni(id) ON DELETE SET NULL,
                        gestita_il TEXT,
                        creato_il TEXT DEFAULT (datetime('now', 'localtime')),
                        UNIQUE(ricorrenza_id, data_prevista),
                        CHECK (
                            (tipologia = 'spesa' AND categoria_id IS NOT NULL) OR
                            (tipologia = 'entrata' AND categoria_id IS NULL)
                        )
                    );

                    CREATE INDEX IF NOT EXISTS idx_occorrenze_stato_data
                        ON occorrenze_ricorrenti(stato, data_effettiva ASC);
                    """
                )
                # Migrazione incrementale idempotente su DB esistenti: partial unique index consente più regole manuali con origin_key NULL
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(ricorrenze);").fetchall()}
                if "origin_key" not in cols:
                    conn.execute("ALTER TABLE ricorrenze ADD COLUMN origin_key TEXT;")
                if "importo_variabile" not in cols:
                    conn.execute("ALTER TABLE ricorrenze ADD COLUMN importo_variabile INTEGER NOT NULL DEFAULT 0;")
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_ricorrenze_origin_key ON ricorrenze(origin_key) WHERE origin_key IS NOT NULL;"
                )
            self._schema_ensured = True
        finally:
            conn.close()

    @staticmethod
    def _row_to_rule(r: sqlite3.Row) -> Ricorrenza:
        keys = r.keys()
        return Ricorrenza(
            id=r["id"],
            nome=r["nome"],
            tipologia=TipologiaMovimento(r["tipologia"]),
            importo=Decimal(str(r["importo"])).quantize(Decimal("0.01")),
            conto_id=r["conto_id"],
            categoria_id=r["categoria_id"],
            sorgente_id=r["sorgente_id"],
            descrizione=r["descrizione"] or "",
            frequenza=FrequenzaRicorrenza(r["frequenza"]),
            giorno_ancora=int(r["giorno_ancora"]),
            data_inizio=r["data_inizio"],
            prossima_data=r["prossima_data"],
            data_fine=r["data_fine"],
            stato=StatoRicorrenza(r["stato"]),
            importo_variabile=bool(r["importo_variabile"]) if "importo_variabile" in keys else False,
            origin_key=r["origin_key"] if "origin_key" in keys else None,
            terminata_il=r["terminata_il"],
            creato_il=r["creato_il"],
        )

    @staticmethod
    def _row_to_occ(r: sqlite3.Row) -> OccorrenzaRicorrente:
        keys = r.keys()
        return OccorrenzaRicorrente(
            id=r["id"],
            ricorrenza_id=r["ricorrenza_id"],
            data_prevista=r["data_prevista"],
            data_effettiva=r["data_effettiva"],
            tipologia=TipologiaMovimento(r["tipologia"]),
            importo=Decimal(str(r["importo"])).quantize(Decimal("0.01")),
            conto_id=r["conto_id"],
            categoria_id=r["categoria_id"],
            sorgente_id=r["sorgente_id"],
            descrizione=r["descrizione"] or "",
            stato=StatoOccorrenza(r["stato"]),
            transazione_id=r["transazione_id"],
            gestita_il=r["gestita_il"],
            creato_il=r["creato_il"],
            nome_ricorrenza=r["nome_ricorrenza"] if "nome_ricorrenza" in keys else None,
            frequenza=r["frequenza"] if "frequenza" in keys else None,
            conto_nome=r["conto_nome"] if "conto_nome" in keys else None,
            categoria_nome=r["categoria_nome"] if "categoria_nome" in keys else None,
            sorgente_nome=r["sorgente_nome"] if "sorgente_nome" in keys else None,
            importo_variabile=bool(r["importo_variabile"]) if "importo_variabile" in keys else False,
        )

    def create_rule(self, rule: Ricorrenza) -> int:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO ricorrenze (
                        nome, tipologia, importo, conto_id, categoria_id, sorgente_id,
                        descrizione, frequenza, giorno_ancora, data_inizio, prossima_data,
                        data_fine, stato, importo_variabile, origin_key
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        rule.nome.strip(),
                        rule.tipologia.value,
                        float(rule.importo),
                        rule.conto_id,
                        rule.categoria_id,
                        rule.sorgente_id,
                        rule.descrizione.strip(),
                        rule.frequenza.value,
                        int(rule.giorno_ancora),
                        rule.data_inizio,
                        rule.prossima_data or rule.data_inizio,
                        rule.data_fine,
                        rule.stato.value,
                        1 if rule.importo_variabile else 0,
                        rule.origin_key,
                    ),
                )
                return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def get_rule_by_id(self, rule_id: int) -> Optional[Ricorrenza]:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT * FROM ricorrenze WHERE id = ?;", (rule_id,)).fetchone()
            return self._row_to_rule(row) if row else None
        finally:
            conn.close()

    def get_rule_by_origin_key(self, origin_key: str) -> Optional[Ricorrenza]:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT * FROM ricorrenze WHERE origin_key = ?;", (origin_key,)).fetchone()
            return self._row_to_rule(row) if row else None
        finally:
            conn.close()

    def list_rules(self, active_only: bool = False) -> List[Ricorrenza]:
        conn = self._get_connection()
        try:
            sql = "SELECT * FROM ricorrenze"
            if active_only:
                sql += " WHERE stato = 'attiva'"
            sql += " ORDER BY CASE stato WHEN 'attiva' THEN 0 WHEN 'pausa' THEN 1 ELSE 2 END, prossima_data ASC, id DESC;"
            rows = conn.execute(sql).fetchall()
            return [self._row_to_rule(r) for r in rows]
        finally:
            conn.close()

    def update_rule_status(self, rule_id: int, stato: StatoRicorrenza, terminata_il: Optional[str] = None) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE ricorrenze SET stato = ?, terminata_il = ? WHERE id = ?;",
                    (stato.value, terminata_il, rule_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def update_rule(self, rule: Ricorrenza) -> bool:
        if rule.id is None:
            return False
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE ricorrenze
                    SET nome = ?,
                        importo = ?,
                        conto_id = ?,
                        categoria_id = ?,
                        sorgente_id = ?,
                        descrizione = ?,
                        frequenza = ?,
                        giorno_ancora = ?,
                        prossima_data = ?,
                        data_fine = ?,
                        importo_variabile = ?
                    WHERE id = ?;
                    """,
                    (
                        rule.nome.strip(),
                        float(rule.importo),
                        rule.conto_id,
                        rule.categoria_id,
                        rule.sorgente_id,
                        rule.descrizione.strip(),
                        rule.frequenza.value,
                        int(rule.giorno_ancora),
                        rule.prossima_data,
                        rule.data_fine,
                        1 if rule.importo_variabile else 0,
                        rule.id,
                    ),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def insert_occurrence_idempotent(self, occ: OccorrenzaRicorrente) -> Optional[int]:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO occorrenze_ricorrenti (
                        ricorrenza_id, data_prevista, data_effettiva, tipologia, importo,
                        conto_id, categoria_id, sorgente_id, descrizione, stato
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        occ.ricorrenza_id,
                        occ.data_prevista,
                        occ.data_effettiva,
                        occ.tipologia.value,
                        float(occ.importo),
                        occ.conto_id,
                        occ.categoria_id,
                        occ.sorgente_id,
                        occ.descrizione,
                        occ.stato.value,
                    ),
                )
                # rowcount == 0 segnala che (ricorrenza_id, data_prevista) esisteva gia
                return int(cur.lastrowid or 0) if cur.rowcount > 0 else None
        finally:
            conn.close()

    def advance_rule_next_date(self, rule_id: int, prossima_data: str) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE ricorrenze SET prossima_data = ? WHERE id = ?;",
                    (prossima_data, rule_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def list_pending_occurrences(self) -> List[OccorrenzaRicorrente]:
        conn = self._get_connection()
        try:
            has_sources = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sorgenti_entrate';"
            ).fetchone()
            if has_sources:
                sql = """
                    SELECT o.*,
                           r.nome AS nome_ricorrenza,
                           r.frequenza AS frequenza,
                           r.importo_variabile AS importo_variabile,
                           c.nome AS conto_nome,
                           cat.nome AS categoria_nome,
                           s.nome AS sorgente_nome
                    FROM occorrenze_ricorrenti o
                    JOIN ricorrenze r ON o.ricorrenza_id = r.id
                    JOIN conti c ON o.conto_id = c.id
                    LEFT JOIN categorie cat ON o.categoria_id = cat.id
                    LEFT JOIN sorgenti_entrate s ON o.sorgente_id = s.id
                    WHERE o.stato = 'pending'
                    ORDER BY o.data_effettiva ASC, o.id ASC;
                """
            else:
                sql = """
                    SELECT o.*,
                           r.nome AS nome_ricorrenza,
                           r.frequenza AS frequenza,
                           r.importo_variabile AS importo_variabile,
                           c.nome AS conto_nome,
                           cat.nome AS categoria_nome,
                           NULL AS sorgente_nome
                    FROM occorrenze_ricorrenti o
                    JOIN ricorrenze r ON o.ricorrenza_id = r.id
                    JOIN conti c ON o.conto_id = c.id
                    LEFT JOIN categorie cat ON o.categoria_id = cat.id
                    WHERE o.stato = 'pending'
                    ORDER BY o.data_effettiva ASC, o.id ASC;
                """
            rows = conn.execute(sql).fetchall()
            return [self._row_to_occ(r) for r in rows]
        finally:
            conn.close()

    def get_occurrence_by_id(self, occ_id: int) -> Optional[OccorrenzaRicorrente]:
        conn = self._get_connection()
        try:
            row = conn.execute(
                """
                SELECT o.*,
                       r.nome AS nome_ricorrenza,
                       r.frequenza AS frequenza,
                       r.importo_variabile AS importo_variabile,
                       c.nome AS conto_nome,
                       cat.nome AS categoria_nome
                FROM occorrenze_ricorrenti o
                JOIN ricorrenze r ON o.ricorrenza_id = r.id
                JOIN conti c ON o.conto_id = c.id
                LEFT JOIN categorie cat ON o.categoria_id = cat.id
                WHERE o.id = ?;
                """,
                (occ_id,),
            ).fetchone()
            return self._row_to_occ(row) if row else None
        finally:
            conn.close()

    def update_occurrence_effective_date(self, occ_id: int, new_date: str) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE occorrenze_ricorrenti
                    SET data_effettiva = ?
                    WHERE id = ? AND stato = 'pending';
                    """,
                    (new_date, occ_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def update_occurrence_amount(self, occ_id: int, new_amount: Decimal) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE occorrenze_ricorrenti
                    SET importo = ?
                    WHERE id = ? AND stato = 'pending';
                    """,
                    (float(new_amount), occ_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def confirm_occurrence_atomic(
        self,
        occ_id: int,
        effective_date: Optional[str] = None,
        effective_amount: Optional[Decimal] = None,
    ) -> int:
        conn = self._get_connection()
        try:
            # BEGIN IMMEDIATE acquisisce il lock di scrittura prima del SELECT di stato, serializzando doppi click concorrenti
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE;")
            try:
                row = conn.execute(
                    """
                    SELECT o.*, r.nome AS nome_ricorrenza, r.importo_variabile AS importo_variabile
                    FROM occorrenze_ricorrenti o
                    JOIN ricorrenze r ON o.ricorrenza_id = r.id
                    WHERE o.id = ?;
                    """,
                    (occ_id,),
                ).fetchone()
                if not row:
                    raise TransactionNotFoundError(f"Occorrenza ricorrente #{occ_id} non trovata.")

                # Rende la conferma idempotente in caso di doppio click o rerun ravvicinato
                if row["stato"] == "confermata" and row["transazione_id"] is not None:
                    conn.execute("COMMIT;")
                    return int(row["transazione_id"])

                if row["stato"] != "pending":
                    raise ValidationError(f"L'occorrenza #{occ_id} e gia stata gestita (stato: {row['stato']}).")

                final_date = effective_date or row["data_effettiva"]
                final_amount = (
                    effective_amount.quantize(Decimal("0.01"))
                    if effective_amount is not None
                    else Decimal(str(row["importo"])).quantize(Decimal("0.01"))
                )
                if final_amount <= Decimal("0.00"):
                    raise ValidationError("L'importo confermato deve essere strettamente positivo.")

                now_str = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
                desc_text = (row["descrizione"] or row["nome_ricorrenza"] or "").strip()

                # Hash deterministico sull'identità dell'occorrenza per impedire doppie righe nel ledger anche su retry parziali
                source_hash = hashlib.sha256(
                    f"recurring|{occ_id}|{row['ricorrenza_id']}|{row['data_prevista']}".encode("utf-8")
                ).hexdigest()

                existing_tx = conn.execute(
                    "SELECT id FROM transazioni WHERE source_hash = ?;",
                    (source_hash,),
                ).fetchone()

                if existing_tx:
                    tx_id = int(existing_tx["id"])
                else:
                    tx = Transazione(
                        id=None,
                        data=final_date,
                        tipologia=TipologiaMovimento(row["tipologia"]),
                        importo=final_amount,
                        conto_id=row["conto_id"],
                        categoria_id=row["categoria_id"],
                        controparte=None,
                        credito_origine_id=None,
                        descrizione=desc_text,
                        source_hash=source_hash,
                        creato_il=now_str,
                    )
                    cur = conn.execute(
                        """
                        INSERT INTO transazioni (
                            data, tipologia, importo, conto_id, categoria_id,
                            controparte, credito_origine_id, descrizione, source_hash, creato_il
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            tx.data,
                            tx.tipologia.value,
                            float(tx.importo),
                            tx.conto_id,
                            tx.categoria_id,
                            tx.controparte,
                            tx.credito_origine_id,
                            tx.descrizione,
                            tx.source_hash,
                            tx.creato_il,
                        ),
                    )
                    tx_id = int(cur.lastrowid or 0)
                    apply_liquidity_delta(conn, tx, multiplier=1)

                    if tx.tipologia == TipologiaMovimento.ENTRATA and row["sorgente_id"] is not None:
                        has_det = conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'entrate_dettaglio';"
                        ).fetchone()
                        if has_det:
                            conn.execute(
                                """
                                INSERT INTO entrate_dettaglio (transazione_id, sorgente_id)
                                VALUES (?, ?)
                                ON CONFLICT(transazione_id) DO UPDATE SET sorgente_id = excluded.sorgente_id;
                                """,
                                (tx_id, row["sorgente_id"]),
                            )

                conn.execute(
                    """
                    UPDATE occorrenze_ricorrenti
                    SET stato = 'confermata',
                        data_effettiva = ?,
                        importo = ?,
                        transazione_id = ?,
                        gestita_il = ?
                    WHERE id = ?;
                    """,
                    (final_date, float(final_amount), tx_id, now_str, occ_id),
                )

                # Per le regole con importo variabile, aggiorna il riferimento futuro all'ultimo importo reale
                if int(row["importo_variabile"] or 0) == 1:
                    conn.execute(
                        "UPDATE ricorrenze SET importo = ? WHERE id = ?;",
                        (float(final_amount), row["ricorrenza_id"]),
                    )

                conn.execute("COMMIT;")
                return tx_id
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
        finally:
            conn.close()

    def skip_occurrence(self, occ_id: int) -> bool:
        now_str = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE occorrenze_ricorrenti
                    SET stato = 'saltata', gestita_il = ?
                    WHERE id = ? AND stato = 'pending';
                    """,
                    (now_str, occ_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def deny_and_terminate(self, occ_id: int) -> bool:
        now_str = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        conn = self._get_connection()
        try:
            # BEGIN IMMEDIATE acquisisce il lock di scrittura prima del SELECT di stato, serializzando doppi click concorrenti
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE;")
            try:
                row = conn.execute(
                    "SELECT ricorrenza_id, data_prevista, stato FROM occorrenze_ricorrenti WHERE id = ?;",
                    (occ_id,),
                ).fetchone()
                if not row:
                    conn.execute("ROLLBACK;")
                    return False

                rule_id = int(row["ricorrenza_id"])
                # Chiude la regola e scarta tutte le pendenze da questa scadenza in poi per evitare residui orfani
                conn.execute(
                    """
                    UPDATE occorrenze_ricorrenti
                    SET stato = 'negata', gestita_il = ?
                    WHERE ricorrenza_id = ? AND stato = 'pending' AND data_prevista >= ?;
                    """,
                    (now_str, rule_id, row["data_prevista"]),
                )
                conn.execute(
                    """
                    UPDATE ricorrenze
                    SET stato = 'terminata', terminata_il = ?
                    WHERE id = ?;
                    """,
                    (now_str, rule_id),
                )
                conn.execute("COMMIT;")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
        finally:
            conn.close()
