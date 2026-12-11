"""
Modulo di gestione della connessione e persistenza per il database SQLite locale.
Garantisce l'integrità referenziale, la modalità WAL e l'inizializzazione controllata.
"""

import sqlite3
from contextlib import contextmanager
from typing import Generator, Any, List, Dict, Optional
from config import DATABASE_PATH, SCHEMA_PATH, DEFAULT_CATEGORIES, DEFAULT_ACCOUNTS


def get_connection(db_path=DATABASE_PATH) -> sqlite3.Connection:
    """
    Crea una connessione SQLite configurata con chiavi esterne attive e timeout adeguato.
    """
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    # SQLite disattiva i vincoli referenziali ad ogni nuova connessione: l'attivazione esplicita protegge l'integrità tra tabelle
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def transaction(db_path=DATABASE_PATH) -> Generator[sqlite3.Cursor, None, None]:
    """
    Context manager transazionale: esegue commit automatico o rollback in caso di eccezione.
    """
    conn = get_connection(db_path)
    cursor = conn.cursor()
    try:
        yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=DATABASE_PATH, schema_path=SCHEMA_PATH) -> None:
    """
    Inizializza lo schema del database ed inserisce i dati minimi di base se non presenti.
    """
    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = get_connection(db_path)
    try:
        # WAL consente letture concorrenti dalla dashboard Streamlit mentre CLI o importatori scrivono, riducendo i lock
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(schema_sql)
        
        # INSERT OR IGNORE rende il bootstrap idempotente su database già popolati senza sovrascrivere modifiche utente
        for cat in DEFAULT_CATEGORIES:
            conn.execute(
                """
                INSERT OR IGNORE INTO categorie (nome, macrocategoria, attiva)
                VALUES (?, ?, 1)
                """,
                (cat["nome"], cat["macrocategoria"]),
            )

        for acc in DEFAULT_ACCOUNTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO conti (nome, istituto, valuta, saldo_iniziale, attivo)
                VALUES (?, ?, ?, ?, 1)
                """,
                (acc["nome"], acc["istituto"], acc["valuta"], acc["saldo_iniziale"]),
            )

        conn.commit()
    finally:
        conn.close()


def get_categories_map(db_path=DATABASE_PATH) -> Dict[str, int]:
    """
    Restituisce una mappa nome_categoria -> id per velocizzare il matching del parser.
    """
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT id, nome FROM categorie WHERE attiva = 1").fetchall()
        return {row["nome"].lower().strip(): row["id"] for row in rows}
    finally:
        conn.close()


def get_default_account_id(db_path=DATABASE_PATH, account_name="Conto Principale") -> int:
    """
    Recupera l'id del conto di default configurato.
    """
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT id FROM conti WHERE nome = ?", (account_name,)).fetchone()
        if row:
            return row["id"]
        # Ripiega sul primo conto censito qualora il conto predefinito sia stato rinominato dall'utente
        first_row = conn.execute("SELECT id FROM conti LIMIT 1").fetchone()
        if first_row:
            return first_row["id"]
        raise ValueError("Nessun conto presente nel database.")
    finally:
        conn.close()
