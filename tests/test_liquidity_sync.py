"""
Unit test per la sincronizzazione automatica della liquidita di cassa su saldi_patrimonio_annuali.
Verifica che l'inserimento e la modifica di transazioni aggiornino in tempo reale la cassa dell'istituto.
"""

from decimal import Decimal
import sqlite3
import pytest

from src.core.domain.models import Transazione, TipologiaMovimento
from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository


@pytest.fixture
def temp_repo(tmp_path):
    db_file = tmp_path / "test_liq.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE conti (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            istituto TEXT NOT NULL,
            valuta TEXT NOT NULL DEFAULT 'EUR',
            saldo_iniziale REAL NOT NULL DEFAULT 0.0,
            attivo INTEGER NOT NULL DEFAULT 1,
            creato_il TEXT DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE categorie (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            macrocategoria TEXT NOT NULL,
            attiva INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE transazioni (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            tipologia TEXT NOT NULL,
            importo REAL NOT NULL,
            conto_id INTEGER NOT NULL REFERENCES conti(id),
            categoria_id INTEGER REFERENCES categorie(id),
            controparte TEXT,
            credito_origine_id INTEGER,
            descrizione TEXT,
            source_hash TEXT UNIQUE,
            creato_il TEXT DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE saldi_patrimonio_annuali (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            anno INTEGER NOT NULL,
            sezione TEXT NOT NULL,
            voce TEXT NOT NULL,
            importo REAL NOT NULL,
            data_rilevazione TEXT,
            source_file TEXT,
            creato_il TEXT DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute("INSERT INTO conti (id, nome, istituto, saldo_iniziale) VALUES (1, 'Revolut', 'Revolut', 500.0);")
    conn.execute("INSERT INTO categorie (id, nome, macrocategoria) VALUES (1, 'Cibo', 'Sopravvivenza');")
    conn.execute(
        "INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione) VALUES (2026, 'disponibilita_liquide', 'Revolut', 500.0, '2026-01-01');"
    )
    conn.commit()
    conn.close()
    return SqliteTransactionRepository(db_file)


def test_add_spesa_decrements_liquidity(temp_repo):
    tx = Transazione(
        id=None,
        data="2026-11-08",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("45.50"),
        conto_id=1,
        categoria_id=1,
        controparte=None,
        descrizione="Cena sushi",
        source_hash="h1",
    )
    temp_repo.add(tx)

    conn = temp_repo._get_connection()
    row = conn.execute(
        "SELECT importo FROM saldi_patrimonio_annuali WHERE anno = 2026 AND voce = 'Revolut';"
    ).fetchone()
    conn.close()

    assert round(row["importo"], 2) == 454.50


def test_add_entrata_increments_liquidity(temp_repo):
    tx = Transazione(
        id=None,
        data="2026-11-08",
        tipologia=TipologiaMovimento.ENTRATA,
        importo=Decimal("120.00"),
        conto_id=1,
        categoria_id=None,
        controparte=None,
        descrizione="Consulenza spot",
        source_hash="h2",
    )
    temp_repo.add(tx)

    conn = temp_repo._get_connection()
    row = conn.execute(
        "SELECT importo FROM saldi_patrimonio_annuali WHERE anno = 2026 AND voce = 'Revolut';"
    ).fetchone()
    conn.close()

    assert round(row["importo"], 2) == 620.00
