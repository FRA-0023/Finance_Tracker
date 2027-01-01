"""
Adapter di persistenza per SQLite.
Implementa le porte ITransactionRepository e IAccountRepository
garantendo integrita referenziale attiva (foreign keys) e modalita WAL.
"""

import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

from db import get_connection
from src.core.domain.models import (
    Transazione,
    TipologiaMovimento,
    Conto,
    Categoria,
    PosizioneCredito,
    AuditReport,
)
from src.adapters.outbound.persistence.sqlite_patrimonio_repo import ensure_year_rollover
from src.core.ports.transaction_repository import ITransactionRepository
from src.core.ports.account_repository import IAccountRepository


def apply_liquidity_delta(conn: sqlite3.Connection, tx: Transazione, multiplier: int = 1) -> None:
    """
    Sincronizza automaticamente il saldo di cassa del conto associato alla transazione
    nella tabella saldi_patrimonio_annuali, mantenendo il saldo continuo aggiornato.
    """
    if not tx or not tx.conto_id:
        return

    row_acc = conn.execute("SELECT nome FROM conti WHERE id = ?;", (tx.conto_id,)).fetchone()
    if not row_acc:
        return

    acc_name = row_acc["nome"]
    # Il conto convenzionale "Conto Principale" aggrega movimenti storici importati in batch: i suoi saldi derivano dall'audit Excel
    if acc_name == "Conto Principale":
        return

    tipologia_str = tx.tipologia.value if hasattr(tx.tipologia, "value") else str(tx.tipologia)
    if tipologia_str in ("entrata", "rimborso_credito"):
        delta = float(tx.importo) * multiplier
    elif tipologia_str in ("spesa", "investimento", "credito", "beneficienza"):
        delta = -float(tx.importo) * multiplier
    else:
        delta = 0.0

    if abs(delta) < 0.001:
        return

    tx_year = int(str(tx.data)[:4])
    tx_date = str(tx.data)

    # Riporta i saldi di chiusura dell'esercizio precedente prima di applicare il primo delta del nuovo anno
    ensure_year_rollover(conn, tx_year)

    # Aggiorna il saldo incrementale preservando la data_rilevazione più recente in caso di registrazioni retroattive
    cur = conn.execute(
        """
        UPDATE saldi_patrimonio_annuali
        SET importo = ROUND(importo + ?, 2),
            data_rilevazione = CASE
                WHEN COALESCE(data_rilevazione, '') < ? THEN ?
                ELSE data_rilevazione
            END
        WHERE anno = ? AND sezione = 'disponibilita_liquide' AND voce = ?;
        """,
        (delta, tx_date, tx_date, tx_year, acc_name),
    )

    if cur.rowcount == 0:
        conn.execute(
            """
            INSERT INTO saldi_patrimonio_annuali (
                anno, sezione, voce, importo, data_rilevazione, source_file, creato_il
            )
            VALUES (?, 'disponibilita_liquide', ?, ROUND(?, 2), ?, 'Movimento Contabile Cassa', datetime('now', 'localtime'));
            """,
            (tx_year, acc_name, delta, tx_date),
        )


class SqliteTransactionRepository(ITransactionRepository, IAccountRepository):
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _get_connection(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    def _apply_liquidity_delta(self, conn: sqlite3.Connection, tx: Transazione, multiplier: int = 1) -> None:
        apply_liquidity_delta(conn, tx, multiplier=multiplier)

    def add(self, tx: Transazione) -> int:
        conn = self._get_connection()
        try:
            with conn:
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
                self._apply_liquidity_delta(conn, tx, multiplier=1)
                return tx_id
        finally:
            conn.close()


    def update(self, tx: Transazione) -> bool:
        if tx.id is None:
            return False

        conn = self._get_connection()
        try:
            with conn:
                old_row = conn.execute(
                    "SELECT * FROM transazioni WHERE id = ?;",
                    (tx.id,),
                ).fetchone()
                if not old_row:
                    return False

                old_tx = Transazione(
                    id=old_row["id"],
                    data=old_row["data"],
                    tipologia=TipologiaMovimento(old_row["tipologia"]),
                    importo=Decimal(str(old_row["importo"])),
                    conto_id=old_row["conto_id"],
                    categoria_id=old_row["categoria_id"],
                    controparte=old_row["controparte"],
                    credito_origine_id=old_row["credito_origine_id"],
                    descrizione=old_row["descrizione"] or "",
                    source_hash=old_row["source_hash"],
                    creato_il=old_row["creato_il"],
                )
                # Storna prima il delta precedente nella stessa transazione SQLite, così un cambio conto o importo resta coerente
                self._apply_liquidity_delta(conn, old_tx, multiplier=-1)

                # Scollega i rimborsi collegati se il credito originario cambia natura o controparte,
                # evitando disallineamenti contabili nelle partite aperte per persona.
                if old_row["tipologia"] == "credito" and (
                    tx.tipologia.value != "credito" or old_row["controparte"] != tx.controparte
                ):
                    conn.execute(
                        "UPDATE transazioni SET credito_origine_id = NULL WHERE credito_origine_id = ?;",
                        (tx.id,),
                    )

                # Rimuove la classificazione ricavi qualora il movimento venga convertito in altra tipologia,
                # poiche il vincolo ON DELETE CASCADE non interviene sugli aggiornamenti in-place.
                if old_row["tipologia"] == "entrata" and tx.tipologia.value != "entrata":
                    has_income_detail = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'entrate_dettaglio';"
                    ).fetchone()
                    if has_income_detail:
                        conn.execute(
                            "DELETE FROM entrate_dettaglio WHERE transazione_id = ?;",
                            (tx.id,),
                        )

                cur = conn.execute(
                    """
                    UPDATE transazioni
                    SET data = ?,
                        tipologia = ?,
                        importo = ?,
                        conto_id = ?,
                        categoria_id = ?,
                        controparte = ?,
                        credito_origine_id = ?,
                        descrizione = ?,
                        source_hash = ?
                    WHERE id = ?;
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
                        tx.id,
                    ),
                )
                self._apply_liquidity_delta(conn, tx, multiplier=1)
                return cur.rowcount > 0
        finally:
            conn.close()

    @staticmethod
    def _build_search_where(
        query: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []

        if start_date:
            clauses.append("t.data >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("t.data <= ?")
            params.append(end_date)

        clean_q = (query or "").strip()
        if clean_q:
            like_pat = f"%{clean_q}%"
            exact_id = clean_q.lstrip("#")
            known_tipologie = {
                "spesa",
                "entrata",
                "investimento",
                "credito",
                "rimborso_credito",
                "beneficienza",
            }
            if clean_q.lower() in known_tipologie:
                clauses.append("t.tipologia = ?")
                params.append(clean_q.lower())
            else:
                clauses.append(
                    """
                    (CAST(t.id AS TEXT) = ?
                     OR CAST(t.id AS TEXT) LIKE ?
                     OR t.data LIKE ?
                     OR COALESCE(t.descrizione, '') LIKE ?
                     OR COALESCE(t.controparte, '') LIKE ?
                     OR COALESCE(cat.nome, '') LIKE ?
                     OR c.nome LIKE ?)
                    """
                )
                params.extend([exact_id, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat])

        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def search_transactions(
        self,
        query: Optional[str] = None,
        limit: int = 150,
        order_by: str = "data",
    ) -> List[Dict[str, Any]]:
        rows, _ = self.search_transactions_paginated(
            query=query,
            limit=max(1, int(limit)),
            offset=0,
            order_by=order_by,
        )
        return rows

    def search_transactions_paginated(
        self,
        query: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: Optional[int] = 10,
        offset: int = 0,
        order_by: str = "data",
    ) -> Tuple[List[Dict[str, Any]], int]:
        conn = self._get_connection()
        try:
            base_from = """
                FROM transazioni t
                JOIN conti c ON t.conto_id = c.id
                LEFT JOIN categorie cat ON t.categoria_id = cat.id
            """
            where_sql, params = self._build_search_where(
                query=query,
                start_date=start_date,
                end_date=end_date,
            )

            total_count = int(
                conn.execute(f"SELECT COUNT(*) {base_from} {where_sql};", params).fetchone()[0]
            )

            order_sql = " ORDER BY t.id DESC" if order_by == "id" else " ORDER BY t.data DESC, t.id DESC"
            sql = f"""
                SELECT
                    t.id,
                    t.data,
                    t.tipologia,
                    t.importo,
                    t.conto_id,
                    c.nome AS conto_nome,
                    t.categoria_id,
                    cat.nome AS categoria_nome,
                    cat.macrocategoria,
                    t.controparte,
                    t.credito_origine_id,
                    t.descrizione
                {base_from}
                {where_sql}
                {order_sql}
            """
            query_params = list(params)
            if limit is not None:
                sql += " LIMIT ? OFFSET ?"
                query_params.extend([max(1, int(limit)), max(0, int(offset))])
            sql += ";"

            rows = conn.execute(sql, query_params).fetchall()
            return [dict(r) for r in rows], total_count
        finally:
            conn.close()

    def get_by_id(self, tx_id: int) -> Optional[Transazione]:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT * FROM transazioni WHERE id = ?;", (tx_id,)).fetchone()
            if not row:
                return None
            return Transazione(
                id=row["id"],
                data=row["data"],
                tipologia=TipologiaMovimento(row["tipologia"]),
                importo=Decimal(str(row["importo"])),
                conto_id=row["conto_id"],
                categoria_id=row["categoria_id"],
                controparte=row["controparte"],
                credito_origine_id=row["credito_origine_id"],
                descrizione=row["descrizione"] or "",
                source_hash=row["source_hash"],
                creato_il=row["creato_il"],
            )
        finally:
            conn.close()

    def find_duplicate_transaction(
        self,
        data: str,
        tipologia: str,
        importo: Any,
        conto_id: int,
        categoria_id: Optional[int] = None,
        controparte: Optional[str] = None,
    ) -> Optional[int]:
        conn = self._get_connection()
        try:
            # Tolleranza 0.005 EUR sull'importo per assorbire arrotondamenti float tra fonti CSV e inserimento manuale
            query = """
                SELECT id FROM transazioni
                WHERE data = ?
                  AND tipologia = ?
                  AND abs(importo - ?) < 0.005
                  AND conto_id = ?
                  AND (categoria_id IS ? OR categoria_id = ?)
                  AND (controparte IS ? OR controparte = ?)
                LIMIT 1;
            """
            row = conn.execute(
                query,
                (data, tipologia, float(importo), conto_id, categoria_id, categoria_id, controparte, controparte),
            ).fetchone()
            return int(row["id"]) if row else None
        finally:
            conn.close()


    def get_by_hash(self, source_hash: str) -> Optional[Transazione]:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT * FROM transazioni WHERE source_hash = ?;", (source_hash,)).fetchone()
            if not row:
                return None
            return Transazione(
                id=row["id"],
                data=row["data"],
                tipologia=TipologiaMovimento(row["tipologia"]),
                importo=Decimal(str(row["importo"])),
                conto_id=row["conto_id"],
                categoria_id=row["categoria_id"],
                controparte=row["controparte"],
                credito_origine_id=row["credito_origine_id"],
                descrizione=row["descrizione"] or "",
                source_hash=row["source_hash"],
                creato_il=row["creato_il"],
            )
        finally:
            conn.close()


    def update_credito_origine(self, rimborso_id: int, credito_id: Optional[int]) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE transazioni SET credito_origine_id = ? WHERE id = ?;",
                    (credito_id, rimborso_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()


    def update_controparte(self, tx_id: int, nuova_controparte: str) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE transazioni SET controparte = ? WHERE id = ?;",
                    (nuova_controparte, tx_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()

    def update_categoria(self, tx_id: int, nuova_categoria_id: int) -> bool:
        conn = self._get_connection()
        try:
            with conn:
                cur = conn.execute(
                    "UPDATE transazioni SET categoria_id = ? WHERE id = ? AND tipologia = 'spesa';",
                    (nuova_categoria_id, tx_id),
                )
                return cur.rowcount > 0
        finally:
            conn.close()


    def get_crediti_e_rimborsi(self, controparte: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            query = """
                SELECT id, data, tipologia, importo, controparte, descrizione, credito_origine_id
                FROM transazioni
                WHERE tipologia IN ('credito', 'rimborso_credito')
            """
            params = []
            if controparte:
                query += " AND controparte = ?"
                params.append(controparte)
            query += " ORDER BY data ASC, id ASC;"

            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


    def get_stato_crediti(self) -> List[PosizioneCredito]:
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT * FROM v_stato_crediti;").fetchall()
            return [
                PosizioneCredito(
                    credito_id=r["credito_id"],
                    data_erogazione=r["data_erogazione"],
                    controparte=r["controparte"],
                    importo_erogato=Decimal(str(r["importo_erogato"])),
                    totale_rimborsato=Decimal(str(r["totale_rimborsato"])),
                    debito_residuo=Decimal(str(r["debito_residuo"])),
                    stato=r["stato_credito"],
                    ultima_data_rimborso=r["ultima_data_rimborso"],
                    descrizione=r["descrizione"] or "",
                )
                for r in rows
            ]
        finally:
            conn.close()


    def get_andamento_patrimoniale(self) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT data, variazione, saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data ASC, transazione_id ASC;").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


    def get_audit_report(self) -> AuditReport:
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*), COUNT(DISTINCT source_hash), MIN(data), MAX(data) FROM transazioni;")
            tot_tx, tot_hash, min_dt, max_dt = cur.fetchone()

            cur.execute("SELECT COUNT(*) FROM transazioni WHERE importo = 0;")
            zero_count = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM transazioni WHERE tipologia = 'spesa' AND categoria_id IS NULL;")
            spese_senza_cat = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM transazioni WHERE tipologia != 'spesa' AND categoria_id IS NOT NULL;")
            non_spese_con_cat = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM transazioni WHERE tipologia IN ('credito', 'rimborso_credito') AND (controparte IS NULL OR trim(controparte) = '');")
            crediti_senza_cp = cur.fetchone()[0]

            cur.execute("""
                SELECT 
                    substr(data, 1, 4) AS anno,
                    COUNT(*) AS n_tx,
                    ROUND(SUM(CASE WHEN tipologia IN ('entrata', 'rimborso_credito') THEN importo ELSE 0 END), 2) AS entrate,
                    ROUND(SUM(CASE WHEN tipologia IN ('spesa', 'beneficienza') THEN importo ELSE 0 END), 2) AS uscite,
                    ROUND(SUM(CASE WHEN tipologia = 'investimento' THEN importo ELSE 0 END), 2) AS investimenti,
                    ROUND(SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END), 2) AS crediti_netti
                FROM transazioni
                GROUP BY anno
                ORDER BY anno ASC;
            """)
            tx_bilancio = cur.fetchall()

            cur.execute("""
                SELECT substr(data, 1, 4) AS anno, ROUND(SUM(totale), 2) AS broker_inv
                FROM operazioni_investimenti
                WHERE tipo_operazione = 'acquisto'
                GROUP BY anno;
            """)
            broker_by_year = {r[0]: (r[1] or 0.0) for r in cur.fetchall()}

            bilancio_rows = []
            for row in tx_bilancio:
                d = dict(zip(["anno", "n_tx", "entrate", "uscite", "investimenti", "crediti_netti"], row, strict=False))
                anno_str = str(d["anno"])
                if anno_str in broker_by_year:
                    d["investimenti"] = round(d["investimenti"] + broker_by_year[anno_str], 2)
                bilancio_rows.append(d)

            cur.execute("""
                SELECT 
                    controparte,
                    ROUND(SUM(CASE WHEN tipologia = 'credito' THEN importo ELSE 0 END), 2) AS erogato,
                    ROUND(SUM(CASE WHEN tipologia = 'rimborso_credito' THEN importo ELSE 0 END), 2) AS rimborsato,
                    ROUND(SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END), 2) AS residuo
                FROM transazioni
                WHERE tipologia IN ('credito', 'rimborso_credito')
                GROUP BY controparte
                ORDER BY residuo DESC;
            """)
            crediti_rows = [dict(zip(["controparte", "erogato", "rimborsato", "residuo"], row, strict=False)) for row in cur.fetchall()]

            return AuditReport(
                totale_transazioni=tot_tx,
                totale_hash_distinti=tot_hash,
                integrita_hash_ok=(tot_tx == tot_hash),
                data_inizio=min_dt or "",
                data_fine=max_dt or "",
                transazioni_zero=zero_count,
                spese_senza_categoria=spese_senza_cat,
                non_spese_con_categoria=non_spese_con_cat,
                crediti_senza_controparte=crediti_senza_cp,
                bilancio_per_anno=bilancio_rows,
                crediti_per_controparte=crediti_rows,
            )
        finally:
            conn.close()


    def get_account_id_by_name(self, name: str) -> Optional[int]:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT id FROM conti WHERE nome = ?;", (name,)).fetchone()
            if row:
                return row["id"]
            first_row = conn.execute("SELECT id FROM conti LIMIT 1;").fetchone()
            return first_row["id"] if first_row else None
        finally:
            conn.close()


    def get_categories_map(self) -> Dict[str, int]:
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT id, nome FROM categorie WHERE attiva = 1;").fetchall()
            return {r["nome"].lower().strip(): r["id"] for r in rows}
        finally:
            conn.close()


    def get_all_accounts(self) -> List[Conto]:
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT * FROM conti;").fetchall()
            return [
                Conto(
                    id=r["id"],
                    nome=r["nome"],
                    istituto=r["istituto"],
                    valuta=r["valuta"],
                    saldo_iniziale=Decimal(str(r["saldo_iniziale"])),
                    attivo=bool(r["attivo"]),
                )
                for r in rows
            ]
        finally:
            conn.close()


    def get_all_categories(self) -> List[Categoria]:
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT * FROM categorie;").fetchall()
            return [
                Categoria(
                    id=r["id"],
                    nome=r["nome"],
                    macrocategoria=r["macrocategoria"],
                    attiva=bool(r["attiva"]),
                )
                for r in rows
            ]
        finally:
            conn.close()

