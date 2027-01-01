"""Test di regressione per il riporto automatico dei saldi patrimoniali al cambio d'anno."""

from datetime import date
from decimal import Decimal
import sqlite3

from src.adapters.outbound.persistence.sqlite_patrimonio_repo import (
    SqlitePatrimonioRepository,
    ensure_year_rollover,
)
from src.adapters.outbound.persistence.sqlite_transaction_repo import apply_liquidity_delta
from src.core.domain.models import TipologiaMovimento, Transazione
from src.core.ports.patrimonio_repository import SaldoPatrimonialeRecord
from src.core.usecases.calculate_net_worth_usecase import CalculateNetWorthUseCase


def _init_minimal_db(db_path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE conti (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE
        );
        CREATE TABLE saldi_patrimonio_annuali (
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
        INSERT INTO conti (id, nome) VALUES (1, 'Revolut'), (2, 'Fineco'), (3, 'PORTAFOGLIO');
        INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione, source_file) VALUES
            (2026, 'disponibilita_liquide', 'Revolut', 500.00, '2026-12-31', 'audit'),
            (2026, 'disponibilita_liquide', 'Fineco', 3000.00, '2026-12-31', 'audit'),
            (2026, 'disponibilita_liquide', 'PORTAFOGLIO', 120.00, '2026-12-31', 'audit'),
            (2026, 'debiti', 'Prestito', 5000.00, '2026-12-31', 'audit'),
            (2026, 'immobilizzazioni_materiali', 'Auto', 8000.00, '2026-12-31', 'audit');
        """
    )
    conn.commit()
    return conn


def test_first_transaction_of_new_year_rolls_over_all_prior_balances(tmp_path):
    db_path = tmp_path / "test_rollover.db"
    conn = _init_minimal_db(db_path)
    try:
        tx = Transazione(
            id=None,
            data="2027-01-01",
            conto_id=1,
            categoria_id=1,
            tipologia=TipologiaMovimento.SPESA,
            importo=Decimal("17.82"),
            descrizione="Spesa Capodanno",
        )
        apply_liquidity_delta(conn, tx)
        conn.commit()

        rows = {
            (r["sezione"], r["voce"]): float(r["importo"])
            for r in conn.execute(
                "SELECT sezione, voce, importo FROM saldi_patrimonio_annuali WHERE anno = 2027"
            ).fetchall()
        }
        assert rows[("disponibilita_liquide", "Revolut")] == 482.18
        assert rows[("disponibilita_liquide", "Fineco")] == 3000.00
        assert rows[("disponibilita_liquide", "PORTAFOGLIO")] == 120.00
        assert rows[("debiti", "Prestito")] == 5000.00
        assert rows[("immobilizzazioni_materiali", "Auto")] == 8000.00

        # Second call in the same year must be a no-op
        assert ensure_year_rollover(conn, 2027) == 0
    finally:
        conn.close()


def test_upsert_annual_balances_preserves_other_accounts_on_new_year(tmp_path):
    db_path = tmp_path / "test_upsert_rollover.db"
    conn = _init_minimal_db(db_path)
    conn.close()

    repo = SqlitePatrimonioRepository(db_path)
    _, liq, _, _ = repo.upsert_annual_balances(
        [
            SaldoPatrimonialeRecord(
                anno=2027,
                sezione="disponibilita_liquide",
                voce="Fineco",
                importo=3250.00,
                data_rilevazione="2027-01-05",
                source_file="fineco_movements_excel",
            )
        ],
        [2027],
    )
    assert liq[2027] == 3870.00


def test_latest_year_fallback_uses_current_calendar_year():
    class _EmptyDb:
        def fetch_one(self, _sql, _params=()):
            return {"max_anno": None}

    assert CalculateNetWorthUseCase._get_latest_year_with_session(_EmptyDb()) == str(date.today().year)
