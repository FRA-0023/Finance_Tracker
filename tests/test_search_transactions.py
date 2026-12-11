from decimal import Decimal
from pathlib import Path
import sqlite3
import pytest

from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository
from src.core.domain.models import TipologiaMovimento, Transazione


@pytest.fixture
def search_env(tmp_path: Path):
    db_file = tmp_path / "test_search.db"
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")

    conn = sqlite3.connect(str(db_file))
    conn.executescript(schema_sql)
    with conn:
        conn.execute("INSERT INTO conti (nome, istituto) VALUES ('Revolut', 'Revolut');")
        conn.execute("INSERT INTO categorie (nome, macrocategoria) VALUES ('Alimentari', 'Spese Essenziali');")
    conn.close()

    repo = SqliteTransactionRepository(db_file)

    # Inserimento transazioni con date e ID asimmetrici per verificare l'ordinamento
    # tx1: 2026-11-05 (ID 1)
    # tx2: 2026-11-08 (ID 2)
    # tx3: 2026-10-31 (ID 3 - data antecedente ma inserita dopo)
    tx1 = Transazione(
        id=None,
        data="2026-11-05",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("15.50"),
        conto_id=1,
        categoria_id=1,
        descrizione="Spesa Supermercato",
    )
    tx2 = Transazione(
        id=None,
        data="2026-11-08",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("42.00"),
        conto_id=1,
        categoria_id=1,
        descrizione="Cena Amici",
    )
    tx3 = Transazione(
        id=None,
        data="2026-10-31",
        tipologia=TipologiaMovimento.ENTRATA,
        importo=Decimal("100.00"),
        conto_id=1,
        descrizione="Stipendio Mensile",
    )

    repo.add(tx1)
    repo.add(tx2)
    repo.add(tx3)

    return repo


def test_search_transactions_order_by_data(search_env):
    repo = search_env
    rows = repo.search_transactions(query="", limit=10, order_by="data")
    assert len(rows) == 3
    # Ordinamento per data decrescente: 2026-11-08 (ID 2), poi 2026-11-05 (ID 1), poi 2026-10-31 (ID 3)
    assert [r["id"] for r in rows] == [2, 1, 3]
    assert [r["data"] for r in rows] == ["2026-11-08", "2026-11-05", "2026-10-31"]


def test_search_transactions_order_by_id(search_env):
    repo = search_env
    rows = repo.search_transactions(query="", limit=10, order_by="id")
    assert len(rows) == 3
    # Ordinamento per ID decrescente: 3, 2, 1
    assert [r["id"] for r in rows] == [3, 2, 1]


def test_search_transactions_filter_query(search_env):
    repo = search_env
    # Filtro su testo parziale
    res_cena = repo.search_transactions(query="Cena")
    assert len(res_cena) == 1
    assert res_cena[0]["id"] == 2

    # Filtro per ID con cancelletto
    res_id = repo.search_transactions(query="#1")
    assert len(res_id) == 1
    assert res_id[0]["id"] == 1

    # Filtro per tipologia esatta
    res_entrata = repo.search_transactions(query="entrata")
    assert len(res_entrata) == 1
    assert res_entrata[0]["tipologia"] == "entrata"
