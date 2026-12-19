from datetime import date, timedelta
from decimal import Decimal
import hashlib
from pathlib import Path
import sqlite3
import pytest

from src.adapters.outbound.persistence.sqlite_income_repo import SqliteIncomeRepository
from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository
from src.core.domain.exceptions import (
    AccountNotFoundError,
    InvalidAmountError,
    RelationalConstraintError,
    TransactionNotFoundError,
    ValidationError,
)
from src.core.domain.models import TipologiaMovimento, Transazione
from src.core.usecases.audit_integrity_usecase import AuditIntegrityUseCase
from src.core.usecases.update_transaction_usecase import UpdateTransactionUseCase


@pytest.fixture
def isolated_env(tmp_path: Path):
    db_file = tmp_path / "test_finance.db"
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")

    conn = sqlite3.connect(str(db_file))
    conn.executescript(schema_sql)
    with conn:
        conn.execute("INSERT INTO conti (nome, istituto) VALUES ('Conto Principale', 'Banca Alpha');")
        conn.execute("INSERT INTO conti (nome, istituto) VALUES ('Portafoglio Contanti', 'Cassa');")
        conn.execute("INSERT INTO categorie (nome, macrocategoria) VALUES ('Cibo', 'Spese Essenziali');")
        conn.execute("INSERT INTO categorie (nome, macrocategoria) VALUES ('Trasporto', 'Trasporti');")
        conn.execute(
            "INSERT INTO sorgenti_entrate (nome, natura, canale) VALUES ('Consulenza Strategica', 'una_tantum', 'consulenza_progetti');"
        )
        conn.execute(
            "INSERT INTO sorgenti_entrate (nome, natura, canale) VALUES ('Stipendio Base', 'ricorrente', 'lavoro_dipendente');"
        )
    conn.close()

    tx_repo = SqliteTransactionRepository(db_file)
    income_repo = SqliteIncomeRepository(db_file)
    update_uc = UpdateTransactionUseCase(tx_repo, tx_repo, income_repo)
    audit_uc = AuditIntegrityUseCase(tx_repo)
    return {
        "db_file": db_file,
        "tx_repo": tx_repo,
        "income_repo": income_repo,
        "update_uc": update_uc,
        "audit_uc": audit_uc,
    }


def _make_manual_hash(
    data: str,
    tipo: str,
    importo: Decimal,
    conto_id: int,
    cat_id=None,
    cp=None,
    desc: str = "",
) -> str:
    payload = f"{data}|{tipo}|{importo:.2f}|{conto_id}|{cat_id}|{cp}|{desc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_update_past_expense_and_negative_storno(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    update_uc = isolated_env["update_uc"]

    orig_hash = _make_manual_hash("2025-05-10", "spesa", Decimal("42.50"), 1, 1, None, "Cena fuori")
    tx_id = tx_repo.add(
        Transazione(
            id=None,
            data="2025-05-10",
            tipologia=TipologiaMovimento.SPESA,
            importo=Decimal("42.50"),
            conto_id=1,
            categoria_id=1,
            descrizione="Cena fuori",
            source_hash=orig_hash,
        )
    )

    updated = update_uc.execute(
        tx_id=tx_id,
        data="2025-05-11",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("38.90"),
        conto_id=2,
        categoria_id=2,
        descrizione="Biglietto treno regionale",
    )

    reloaded = tx_repo.get_by_id(tx_id)
    assert reloaded is not None
    assert reloaded.data == "2025-05-11"
    assert reloaded.importo == Decimal("38.90")
    assert reloaded.conto_id == 2
    assert reloaded.categoria_id == 2
    assert reloaded.descrizione == "Biglietto treno regionale"
    assert reloaded.source_hash == updated.source_hash
    assert reloaded.source_hash != orig_hash

    # Verifica che gli storni con segno negativo restino modificabili senza blocchi sul dominio
    storno = update_uc.execute(
        tx_id=tx_id,
        data="2025-05-12",
        tipologia=TipologiaMovimento.SPESA,
        importo="-12.50",
        conto_id=1,
        categoria_id=2,
        descrizione="Rimborso ritardo treno",
    )
    assert storno.importo == Decimal("-12.50")


def test_update_validation_and_constraints(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    update_uc = isolated_env["update_uc"]

    tx_id = tx_repo.add(
        Transazione(
            id=None,
            data="2025-06-01",
            tipologia=TipologiaMovimento.SPESA,
            importo=Decimal("20.00"),
            conto_id=1,
            categoria_id=1,
            descrizione="Pranzo",
            source_hash=_make_manual_hash("2025-06-01", "spesa", Decimal("20.00"), 1, 1, None, "Pranzo"),
        )
    )

    with pytest.raises(TransactionNotFoundError):
        update_uc.execute(tx_id=9999, data="2025-06-01", tipologia="spesa", importo=10, conto_id=1, categoria_id=1)

    with pytest.raises(InvalidAmountError):
        update_uc.execute(tx_id=tx_id, data="2025-06-01", tipologia="spesa", importo=0, conto_id=1, categoria_id=1)

    future_dt = (date.today() + timedelta(days=5)).isoformat()
    with pytest.raises(ValidationError):
        update_uc.execute(tx_id=tx_id, data=future_dt, tipologia="spesa", importo=15, conto_id=1, categoria_id=1)

    with pytest.raises(AccountNotFoundError):
        update_uc.execute(tx_id=tx_id, data="2025-06-01", tipologia="spesa", importo=15, conto_id=99, categoria_id=1)

    with pytest.raises(RelationalConstraintError):
        update_uc.execute(tx_id=tx_id, data="2025-06-01", tipologia="credito", importo=15, conto_id=1, controparte="")


def test_credit_and_refund_link_integrity_on_edit(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    update_uc = isolated_env["update_uc"]

    cred_id = tx_repo.add(
        Transazione(
            id=None,
            data="2025-03-01",
            tipologia=TipologiaMovimento.CREDITO,
            importo=Decimal("100.00"),
            conto_id=1,
            controparte="Persona Alpha",
            descrizione="Anticipo viaggio",
            source_hash="hash_cred_1",
        )
    )
    rimb_id = tx_repo.add(
        Transazione(
            id=None,
            data="2025-03-10",
            tipologia=TipologiaMovimento.RIMBORSO_CREDITO,
            importo=Decimal("100.00"),
            conto_id=1,
            controparte="Persona Alpha",
            credito_origine_id=cred_id,
            descrizione="Saldo anticipo",
            source_hash="hash_rimb_1",
        )
    )

    # Modifica del solo importo/data mantenendo natura e controparte preserva il legame FIFO
    update_uc.execute(
        tx_id=rimb_id,
        data="2025-03-11",
        tipologia=TipologiaMovimento.RIMBORSO_CREDITO,
        importo=Decimal("95.00"),
        conto_id=1,
        controparte="Persona Alpha",
        descrizione="Saldo parziale anticipo",
    )
    assert tx_repo.get_by_id(rimb_id).credito_origine_id == cred_id

    # Cambiare la controparte del credito madre scollega automaticamente il rimborso figlio
    update_uc.execute(
        tx_id=cred_id,
        data="2025-03-01",
        tipologia=TipologiaMovimento.CREDITO,
        importo=Decimal("100.00"),
        conto_id=1,
        controparte="Persona Beta",
        descrizione="Anticipo rettificato",
    )
    assert tx_repo.get_by_id(rimb_id).credito_origine_id is None


def test_income_classification_sync_and_orphan_cleanup(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    income_repo = isolated_env["income_repo"]
    update_uc = isolated_env["update_uc"]

    inc_id = tx_repo.add(
        Transazione(
            id=None,
            data="2025-09-15",
            tipologia=TipologiaMovimento.ENTRATA,
            importo=Decimal("1200.00"),
            conto_id=1,
            descrizione="Fattura progetto dati",
            source_hash="excel_migration_hash_preserve_me",
        )
    )
    income_repo.classify_transaction(inc_id, sorgente_id=1, progetto_commessa="Progetto Q3")

    # Aggiornamento entrata con cambio sorgente preserva la commessa e l'hash di migrazione Excel
    updated_inc = update_uc.execute(
        tx_id=inc_id,
        data="2025-09-16",
        tipologia=TipologiaMovimento.ENTRATA,
        importo=Decimal("1250.00"),
        conto_id=1,
        descrizione="Fattura progetto dati rettificata",
        sorgente_id=2,
        update_income_source=True,
    )
    assert updated_inc.source_hash == "excel_migration_hash_preserve_me"
    cls_after = income_repo.get_classification_by_tx_id(inc_id)
    assert cls_after is not None
    assert cls_after["sorgente_id"] == 2
    assert cls_after["progetto_commessa"] == "Progetto Q3"

    # Convertire l'entrata in spesa rimuove il record da entrate_dettaglio evitando orfani
    update_uc.execute(
        tx_id=inc_id,
        data="2025-09-16",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("50.00"),
        conto_id=1,
        categoria_id=1,
        descrizione="Rettifica in spesa",
    )
    assert income_repo.get_classification_by_tx_id(inc_id) is None


def test_hash_collision_disambiguation_and_search(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    update_uc = isolated_env["update_uc"]
    audit_uc = isolated_env["audit_uc"]

    h1 = _make_manual_hash("2025-10-01", "spesa", Decimal("15.00"), 1, 1, None, "Caffe e pranzo")
    h2 = _make_manual_hash("2025-10-02", "spesa", Decimal("22.00"), 1, 1, None, "Cena")

    id1 = tx_repo.add(
        Transazione(
            id=None,
            data="2025-10-01",
            tipologia=TipologiaMovimento.SPESA,
            importo=Decimal("15.00"),
            conto_id=1,
            categoria_id=1,
            descrizione="Caffe e pranzo",
            source_hash=h1,
        )
    )
    id2 = tx_repo.add(
        Transazione(
            id=None,
            data="2025-10-02",
            tipologia=TipologiaMovimento.SPESA,
            importo=Decimal("22.00"),
            conto_id=1,
            categoria_id=1,
            descrizione="Cena",
            source_hash=h2,
        )
    )

    # Allineare tutti i campi di id2 a quelli di id1 non viola il vincolo UNIQUE su source_hash
    update_uc.execute(
        tx_id=id2,
        data="2025-10-01",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("15.00"),
        conto_id=1,
        categoria_id=1,
        descrizione="Caffe e pranzo",
    )

    report = audit_uc.execute()
    assert report.integrita_hash_ok is True
    assert report.totale_transazioni == 2
    assert report.totale_hash_distinti == 2

    found_by_id = tx_repo.search_transactions(query=f"#{id1}")
    assert any(r["id"] == id1 for r in found_by_id)
    found_by_text = tx_repo.search_transactions(query="pranzo")
    assert len(found_by_text) == 2


def test_transactions_tab_ui_and_edit_dialog_render():
    from streamlit.testing.v1 import AppTest

    script = """
import pandas as pd
from src.ui.tabs.transactions_tab import render_transactions_tab

df = pd.DataFrame([
    {
        "id": 1,
        "data": "2026-01-10",
        "tipologia": "spesa",
        "importo": 25.50,
        "conto": "Conto Principale",
        "categoria": "Cibo",
        "controparte": None,
        "descrizione": "Pranzo test",
    }
])
render_transactions_tab(df)
"""
    at = AppTest.from_string(script).run(timeout=15)
    assert not at.exception
    button_labels = [b.label for b in at.button]
    assert "✏️ Modifica" in button_labels

    # Verifica apertura modale di modifica al click sul pulsante
    edit_btn = next(b for b in at.button if b.label == "✏️ Modifica")
    edit_btn.click().run(timeout=15)
    assert not at.exception


def test_update_categoria_in_place(isolated_env):
    tx_repo = isolated_env["tx_repo"]
    tx = Transazione(
        id=None,
        data="2026-11-01",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("45.00"),
        conto_id=1,
        categoria_id=1,  # Cibo
        descrizione="Test Spesa",
    )
    tx_id = tx_repo.add(tx)
    assert tx_id > 0

    # Sposta la spesa da Cibo (1) a Trasporto (2)
    success = tx_repo.update_categoria(tx_id, 2)
    assert success is True

    updated_tx = tx_repo.get_by_id(tx_id)
    assert updated_tx.categoria_id == 2


