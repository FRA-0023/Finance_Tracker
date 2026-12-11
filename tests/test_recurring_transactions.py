"""
Suite di test per l'automazione delle ricorrenze, idempotenza, integrita contabile,
sezione stato mensile persistente e regressioni emerse dall'audit.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlite3
import pandas as pd
import pytest

from src.adapters.outbound.persistence.sqlite_income_repo import SqliteIncomeRepository
from src.adapters.outbound.persistence.sqlite_patrimonio_repo import SqlitePatrimonioRepository
from src.adapters.outbound.persistence.sqlite_recurring_repo import SqliteRecurringRepository
from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository
from src.core.domain.models import (
    FrequenzaRicorrenza,
    StatoRicorrenza,
    TipologiaMovimento,
)
from src.core.usecases.ingest_patrimonio_usecase import IngestPatrimonioUseCase
from src.core.usecases.recurring_transactions_usecase import (
    RecurringTransactionsUseCase,
    advance_schedule_date,
)
from src.ui.tabs.overview_tab import compute_current_month_summary


@pytest.fixture
def recurring_env(tmp_path: Path):
    db_file = tmp_path / "test_recurring.db"
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")

    conn = sqlite3.connect(str(db_file))
    conn.executescript(schema_sql)
    with conn:
        conn.execute("INSERT INTO conti (id, nome, istituto, saldo_iniziale, attivo) VALUES (1, 'Revolut', 'Revolut', 0.0, 1);")
        conn.execute("INSERT INTO categorie (id, nome, macrocategoria, attiva) VALUES (1, 'Casa', 'Spese Fisse', 1);")
        conn.execute("INSERT INTO categorie (id, nome, macrocategoria, attiva) VALUES (2, 'Cibo', 'Necessita', 1);")
        conn.execute(
            "INSERT INTO sorgenti_entrate (id, nome, natura, canale, attiva) VALUES (1, 'Stipendio', 'ricorrente', 'lavoro_dipendente', 1);"
        )
        conn.execute(
            """
            INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione, source_file)
            VALUES (2026, 'disponibilita_liquide', 'Revolut', 1000.00, '2026-10-01', 'test');
            """
        )
    conn.close()

    tx_repo = SqliteTransactionRepository(db_file)
    income_repo = SqliteIncomeRepository(db_file)
    rec_repo = SqliteRecurringRepository(db_file)
    rec_uc = RecurringTransactionsUseCase(rec_repo)

    return {
        "db_file": db_file,
        "tx_repo": tx_repo,
        "income_repo": income_repo,
        "rec_repo": rec_repo,
        "rec_uc": rec_uc,
    }


def test_idempotent_generation_on_multiple_reruns(recurring_env):
    rec_uc = recurring_env["rec_uc"]
    tx_repo = recurring_env["tx_repo"]

    rec_uc.create_rule(
        nome="Affitto Mensile",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("400.00"),
        conto_id=1,
        categoria_id=1,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-10-02",
        generate_immediately=False,
    )
    rec_uc.create_rule(
        nome="Borsa Mensile",
        tipologia=TipologiaMovimento.ENTRATA,
        importo=Decimal("600.00"),
        conto_id=1,
        sorgente_id=1,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-11-15",
        generate_immediately=False,
    )

    first_gen = rec_uc.generate_due_occurrences(as_of_date=date(2026, 11, 28))
    second_gen = rec_uc.generate_due_occurrences(as_of_date=date(2026, 11, 28))
    third_gen = rec_uc.generate_due_occurrences(as_of_date=date(2026, 11, 28))

    assert first_gen == 3  # 2026-10-02, 2026-11-02 per affitto + 2026-11-15 per borsa
    assert second_gen == 0
    assert third_gen == 0

    pending = rec_uc.get_pending_queue()
    assert len(pending) == 3

    # Verifica che le voci pending non abbiano alterato il ledger o la cassa
    assert tx_repo.search_transactions(limit=50) == []
    conn = recurring_env["rec_repo"]._get_connection()
    liq = conn.execute("SELECT importo FROM saldi_patrimonio_annuali WHERE anno = 2026 AND voce = 'Revolut';").fetchone()
    conn.close()
    assert round(liq["importo"], 2) == 1000.00


def test_confirm_modify_date_and_atomic_ledger_sync(recurring_env):
    rec_uc = recurring_env["rec_uc"]
    tx_repo = recurring_env["tx_repo"]
    income_repo = recurring_env["income_repo"]

    rec_uc.create_rule(
        nome="Abbonamento Cloud",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("10.00"),
        conto_id=1,
        categoria_id=1,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-11-10",
        as_of_date=date(2026, 11, 28),
    )
    rec_uc.create_rule(
        nome="Compenso Fisso",
        tipologia=TipologiaMovimento.ENTRATA,
        importo=Decimal("500.00"),
        conto_id=1,
        sorgente_id=1,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-11-20",
        as_of_date=date(2026, 11, 28),
    )

    pending = rec_uc.get_pending_queue()
    assert len(pending) == 2

    exp_occ = next(o for o in pending if o.tipologia == TipologiaMovimento.SPESA)
    inc_occ = next(o for o in pending if o.tipologia == TipologiaMovimento.ENTRATA)

    # Modifica data effettiva prima della conferma e verifica preservazione data_prevista
    assert rec_uc.update_occurrence_date(exp_occ.id, "2026-11-12") is True
    updated_occ = recurring_env["rec_repo"].get_occurrence_by_id(exp_occ.id)
    assert updated_occ.data_prevista == "2026-11-10"
    assert updated_occ.data_effettiva == "2026-11-12"

    # Un ulteriore rerun non rigenera la data_prevista 2026-11-10 anche se data_effettiva e cambiata
    assert rec_uc.generate_due_occurrences(as_of_date=date(2026, 11, 28)) == 0

    tx_exp_id = rec_uc.confirm_occurrence(exp_occ.id)
    # Doppia chiamata di conferma deve risultare idempotente senza creare duplicati
    tx_exp_id_retry = rec_uc.confirm_occurrence(exp_occ.id)
    assert tx_exp_id == tx_exp_id_retry

    # Conferma entrata con modifica data contestuale
    tx_inc_id = rec_uc.confirm_occurrence(inc_occ.id, effective_date="2026-11-22")

    tx_exp = tx_repo.get_by_id(tx_exp_id)
    tx_inc = tx_repo.get_by_id(tx_inc_id)
    assert tx_exp.data == "2026-11-12"
    assert tx_exp.importo == Decimal("10.00")
    assert tx_inc.data == "2026-11-22"
    assert tx_inc.importo == Decimal("500.00")

    # Classificazione automatica dell'entrata ricorrente confermata
    cls_inc = income_repo.get_classification_by_tx_id(tx_inc_id)
    assert cls_inc is not None
    assert cls_inc["sorgente_id"] == 1

    # Saldo di cassa aggiornato solo dopo le conferme: 1000 - 10 + 500 = 1490
    conn = recurring_env["rec_repo"]._get_connection()
    liq = conn.execute("SELECT importo FROM saldi_patrimonio_annuali WHERE anno = 2026 AND voce = 'Revolut';").fetchone()
    conn.close()
    assert round(liq["importo"], 2) == 1490.00
    assert rec_uc.get_pending_queue() == []


def test_skip_single_and_deny_terminate_rule(recurring_env):
    rec_uc = recurring_env["rec_uc"]

    rule_skip_id = rec_uc.create_rule(
        nome="Palestra",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("30.00"),
        conto_id=1,
        categoria_id=2,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-10-05",
        as_of_date=date(2026, 11, 28),
    )
    rule_deny_id = rec_uc.create_rule(
        nome="Streaming",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("12.99"),
        conto_id=1,
        categoria_id=2,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-10-10",
        as_of_date=date(2026, 11, 28),
    )

    pending = rec_uc.get_pending_queue()
    palestra_oct = next(o for o in pending if o.ricorrenza_id == rule_skip_id and o.data_prevista == "2026-10-05")
    stream_oct = next(o for o in pending if o.ricorrenza_id == rule_deny_id and o.data_prevista == "2026-10-10")

    # Salta la singola rata di ottobre della palestra -> regola resta attiva e genera dicembre al passaggio mese
    assert rec_uc.skip_occurrence(palestra_oct.id) is True
    assert recurring_env["rec_repo"].get_rule_by_id(rule_skip_id).stato == StatoRicorrenza.ATTIVA

    # Nega / Termina sullo streaming -> scarta pendenze e blocca generazioni future
    assert rec_uc.deny_and_terminate(stream_oct.id) is True
    assert recurring_env["rec_repo"].get_rule_by_id(rule_deny_id).stato == StatoRicorrenza.TERMINATA

    # Simuliamo avanzamento al 2026-12-15
    added = rec_uc.generate_due_occurrences(as_of_date=date(2026, 12, 15))
    assert added == 1  # Solo Palestra 2026-12-05

    pending_dec = rec_uc.get_pending_queue()
    assert {(o.ricorrenza_id, o.data_prevista) for o in pending_dec} == {
        (rule_skip_id, "2026-11-05"),
        (rule_skip_id, "2026-12-05"),
    }


def test_end_of_month_and_leap_year_date_stepping():
    # Fine mese senza deriva: 31 Gen -> 28 Feb (2026 non bisestile) -> 31 Mar
    d1 = date(2026, 1, 31)
    d2 = advance_schedule_date(d1, FrequenzaRicorrenza.MENSILE, anchor_day=31)
    d3 = advance_schedule_date(d2, FrequenzaRicorrenza.MENSILE, anchor_day=31)
    assert d2 == date(2026, 2, 28)
    assert d3 == date(2026, 3, 31)

    # Anno bisestile 2024: 29 Feb -> 28 Feb 2025 -> ... -> 29 Feb 2028
    l1 = date(2024, 2, 29)
    l2 = advance_schedule_date(l1, FrequenzaRicorrenza.ANNUALE, anchor_day=29)
    l3 = advance_schedule_date(l2, FrequenzaRicorrenza.ANNUALE, anchor_day=29)
    l4 = advance_schedule_date(l3, FrequenzaRicorrenza.ANNUALE, anchor_day=29)
    l5 = advance_schedule_date(l4, FrequenzaRicorrenza.ANNUALE, anchor_day=29)
    assert l2 == date(2025, 2, 28)
    assert l5 == date(2028, 2, 29)

    # Trimestrale e settimanale
    assert advance_schedule_date(date(2026, 11, 30), FrequenzaRicorrenza.TRIMESTRALE, anchor_day=31) == date(2027, 2, 28)
    assert advance_schedule_date(date(2026, 11, 28), FrequenzaRicorrenza.SETTIMANALE, anchor_day=28) == date(2026, 12, 5)


def test_persistent_monthly_summary_and_audit_fixes():
    df_tx = pd.DataFrame([
        {"data": "2026-11-02", "tipologia": "entrata", "importo": 1000.0},
        {"data": "2026-11-05", "tipologia": "rimborso_credito", "importo": 50.0},
        {"data": "2026-11-10", "tipologia": "spesa", "importo": 400.0},
        {"data": "2026-11-12", "tipologia": "beneficienza", "importo": 20.0},
        {"data": "2026-11-15", "tipologia": "investimento", "importo": 100.0},
        {"data": "2026-10-20", "tipologia": "spesa", "importo": 999.0},
    ])
    df_op = pd.DataFrame([
        {"data": "2026-11-18", "tipo_operazione": "acquisto", "totale": 250.0},
        {"data": "2026-11-19", "tipo_operazione": "dividendo", "totale": 30.0},
    ])
    s = compute_current_month_summary(df_tx, df_op_inv=df_op, ref_date=date(2026, 11, 28))
    assert s["month_key"] == "2026-11"
    assert s["entrate"] == 1050.0
    assert s["uscite"] == 420.0
    assert s["investimenti"] == 350.0
    assert s["saldo_netto"] == 630.0
    assert s["flusso_netto"] == 280.0
    assert s["n_movimenti"] == 5

    # Regressione import date in IngestPatrimonioUseCase
    uc_pat = IngestPatrimonioUseCase(SqlitePatrimonioRepository(Path("finance.db")))
    assert uc_pat is not None


def test_new_transaction_dialog_dynamic_fields_render():
    from streamlit.testing.v1 import AppTest

    script = """
from src.ui.dialogs.new_transaction_dialog import open_new_transaction_dialog
open_new_transaction_dialog()
"""
    at = AppTest.from_string(script).run(timeout=15)
    assert not at.exception
    # Cambiando tipologia fuori dal form verso Credito, appare il campo Controparte
    sb = next(s for s in at.selectbox if s.label == "Tipologia Movimento")
    sb.select("Credito verso Terzi (Prestato)").run(timeout=15)
    assert not at.exception
    assert any("Controparte" in ti.label for ti in at.text_input)


def test_overview_tab_renders_monthly_status_and_recurring_queue(tmp_path: Path):
    from streamlit.testing.v1 import AppTest

    db_file = tmp_path / "ui_overview.db"
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(str(db_file))
    conn.executescript(schema_sql)
    with conn:
        conn.execute("INSERT INTO conti (id, nome, istituto, saldo_iniziale, attivo) VALUES (1, 'Revolut', 'Revolut', 0.0, 1);")
        conn.execute("INSERT INTO categorie (id, nome, macrocategoria, attiva) VALUES (1, 'Casa', 'Spese Fisse', 1);")
        conn.execute(
            "INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione, source_file) VALUES (2026, 'disponibilita_liquide', 'Revolut', 500.0, '2026-11-01', 'test');"
        )
    conn.close()

    rec_repo = SqliteRecurringRepository(db_file)
    rec_uc = RecurringTransactionsUseCase(rec_repo)
    rec_uc.create_rule(
        nome="Canone Test",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("100.00"),
        conto_id=1,
        categoria_id=1,
        data_inizio="2026-11-01",
        as_of_date=date(2026, 11, 28),
    )

    script = f"""
import pandas as pd
from pathlib import Path
from src.container import Container
import src.ui.tabs.overview_tab as ov

ov.default_container = Container(db_path=Path(r"{db_file}"))
df_tx = pd.DataFrame([
    {{"id": 1, "anno": "2026", "data": "2026-11-05", "tipologia": "entrata", "importo": 1200.0, "conto": "Revolut", "categoria": None, "macrocategoria": None, "controparte": None, "credito_origine_id": None, "descrizione": "Stipendio"}},
    {{"id": 2, "anno": "2026", "data": "2026-11-10", "tipologia": "spesa", "importo": 200.0, "conto": "Revolut", "categoria": "Casa", "macrocategoria": "Spese Fisse", "controparte": None, "credito_origine_id": None, "descrizione": "Bolletta"}},
])
df_pat = pd.DataFrame([
    {{"data": "2026-11-05", "variazione": 1200.0, "saldo_progressivo": 1200.0}},
    {{"data": "2026-11-10", "variazione": -200.0, "saldo_progressivo": 1000.0}},
])
ov.render_overview_tab(df_tx, df_pat, df_tx, "Esercizio 2026")
"""
    at = AppTest.from_string(script).run(timeout=20)
    assert not at.exception
    metric_labels = [m.label for m in at.metric]
    assert "Entrate Mese" in metric_labels
    assert "Uscite Mese" in metric_labels
    assert "Saldo Netto Mese" in metric_labels
    button_labels = [b.label for b in at.button]
    assert "✅ Conferma" in button_labels
    assert "🛑 Termina" in button_labels


def test_sync_from_active_contracts_and_palestra_fix(recurring_env):
    from dashboard import compute_monthly_liquidity_balance
    from src.core.usecases.detect_leakage_usecase import DetectLeakageUseCase

    df_tx = pd.DataFrame([
        {"id": 1, "data": "2026-09-21", "tipologia": "spesa", "importo": 3.06, "conto": "Revolut", "categoria": "Cibo", "macrocategoria": "Necessita", "descrizione": "Pre-palestra"},
        {"id": 2, "data": "2026-10-27", "tipologia": "spesa", "importo": 120.00, "conto": "Revolut", "categoria": "Salute", "macrocategoria": "Necessita", "descrizione": "Abbonamento Palestra 3 mesi"},
        {"id": 3, "data": "2026-11-02", "tipologia": "spesa", "importo": 400.00, "conto": "Revolut", "categoria": "Casa", "macrocategoria": "Spese Fisse", "descrizione": "Affitto Appartamento Novembre"},
        {"id": 4, "data": "2026-09-29", "tipologia": "spesa", "importo": 10.00, "conto": "Revolut", "categoria": "Cibo", "macrocategoria": "Necessita", "descrizione": "Ricarica Cellulare"},
    ])
    contratti = DetectLeakageUseCase()._audit_contracts(df_tx)

    # Verifica che 'Pre-palestra' non venga classificato come abbonamento palestra e che la cadenza sia 3 mesi
    palestra = next((c for c in contratti if c.nome_servizio == "Abbonamento Palestra"), None)
    assert palestra is not None
    assert palestra.cadenza_mesi == 3
    assert palestra.totale_pagamenti == 1
    assert palestra.costo_mensile_normalizzato == 40.0

    rec_uc = recurring_env["rec_uc"]
    created = rec_uc.sync_from_active_contracts(
        contratti=contratti,
        df_tx=df_tx,
        account_id_by_name={"Revolut": 1},
        categories_map={"casa": 1, "cibo": 2},
        default_account_id=1,
        as_of_date=date(2026, 11, 28),
    )
    assert created == 3  # Palestra, Affitto, Telefonia Mobile

    # Seconda sincronizzazione non crea duplicati
    assert rec_uc.sync_from_active_contracts(
        contratti=contratti,
        df_tx=df_tx,
        account_id_by_name={"Revolut": 1},
        categories_map={"casa": 1, "cibo": 2},
        default_account_id=1,
        as_of_date=date(2026, 11, 28),
    ) == 0

    # Solo Telefonia Mobile (2026-09-29 + 1 mese = 2026-10-29) e scaduta entro il 2026-11-28
    pending = rec_uc.get_pending_queue()
    assert len(pending) == 1
    assert pending[0].nome_ricorrenza == "Telefonia Mobile"
    assert pending[0].data_prevista == "2026-10-29"

    # Se l'utente termina la regola, una nuova sync non deve ricrearla
    assert rec_uc.deny_and_terminate(pending[0].id) is True
    assert rec_uc.sync_from_active_contracts(
        contratti=contratti,
        df_tx=df_tx,
        account_id_by_name={"Revolut": 1},
        categories_map={"casa": 1, "cibo": 2},
        default_account_id=1,
        as_of_date=date(2026, 11, 28),
    ) == 0
    assert rec_uc.get_pending_queue() == []

    # Verifica calcolo dinamico liquidita mensile su snapshot 2026
    df_saldi = pd.DataFrame([
        {"anno": 2025, "sezione": "disponibilita_liquide", "voce": "Revolut", "importo": 5000.0},
        {"anno": 2026, "sezione": "disponibilita_liquide", "voce": "Revolut", "importo": 7800.0},
    ])
    df_pat_view = pd.DataFrame([
        {"data": "2026-10-27", "variazione": -120.0, "saldo_progressivo": 2000.0},
    ])
    df_pat_all = pd.DataFrame([
        {"data": "2026-09-29", "variazione": -10.0, "saldo_progressivo": 2120.0},
        {"data": "2026-10-27", "variazione": -120.0, "saldo_progressivo": 2000.0},
        {"data": "2026-11-02", "variazione": -400.0, "saldo_progressivo": 1600.0},
    ])
    saldo_ott, delta_ott, pat_aligned = compute_monthly_liquidity_balance(
        df_tx=df_tx,
        df_saldi_pat=df_saldi,
        df_pat_view=df_pat_view,
        df_pat_all=df_pat_all,
        anno_sel="2026",
        mese_sel="10",
    )
    # Saldo 2026 (7800) meno flusso di novembre (-400) = 8200 a fine ottobre
    assert saldo_ott == 8200.0
    assert delta_ott == -120.0
    assert float(pat_aligned["saldo_progressivo"].iloc[-1]) == 8200.0


def test_server_side_paginated_transaction_search(recurring_env):
    tx_repo = recurring_env["tx_repo"]
    from src.core.domain.models import Transazione

    for idx in range(1, 16):
        tx_repo.add(
            Transazione(
                id=None,
                data=f"2026-11-{idx:02d}",
                tipologia=TipologiaMovimento.SPESA,
                importo=Decimal("10.00"),
                conto_id=1,
                categoria_id=2,
                descrizione=f"Spesa test {idx}" + (" speciale" if idx % 3 == 0 else ""),
            )
        )

    rows_p1, total_all = tx_repo.search_transactions_paginated(
        query=None,
        start_date="2026-11-01",
        end_date="2026-11-30",
        limit=10,
        offset=0,
    )
    rows_p2, total_p2 = tx_repo.search_transactions_paginated(
        query=None,
        start_date="2026-11-01",
        end_date="2026-11-30",
        limit=10,
        offset=10,
    )
    assert total_all == 15
    assert total_p2 == 15
    assert len(rows_p1) == 10
    assert len(rows_p2) == 5

    rows_q, total_q = tx_repo.search_transactions_paginated(
        query="speciale",
        start_date="2026-11-01",
        end_date="2026-11-30",
        limit=10,
        offset=0,
    )
    assert total_q == 5
    assert len(rows_q) == 5


def test_variable_amount_contract_updates_future_reference(recurring_env):
    from src.core.usecases.detect_leakage_usecase import DetectLeakageUseCase

    rec_uc = recurring_env["rec_uc"]
    tx_repo = recurring_env["tx_repo"]
    rec_repo = recurring_env["rec_repo"]

    df_tx = pd.DataFrame([
        {"id": 1, "data": "2026-10-11", "tipologia": "spesa", "importo": 32.81, "conto": "Revolut", "categoria": "Casa", "macrocategoria": "Spese Fisse", "descrizione": "Elettricità e riscaldamento Ottobre 2026"},
    ])
    contratti = DetectLeakageUseCase()._audit_contracts(df_tx)
    rec_uc.sync_from_active_contracts(
        contratti=contratti,
        df_tx=df_tx,
        account_id_by_name={"Revolut": 1},
        categories_map={"casa": 1},
        default_account_id=1,
        as_of_date=date(2026, 11, 28),
    )

    pending = rec_uc.get_pending_queue()
    assert len(pending) == 1
    occ = pending[0]
    assert occ.importo_variabile is True
    assert occ.importo == Decimal("32.81")

    # Modifica importo in attesa e poi conferma contestuale con importo reale della bolletta
    assert rec_uc.update_occurrence_amount(occ.id, Decimal("36.00")) is True
    tx_id = rec_uc.confirm_occurrence(occ.id, effective_date="2026-11-14", effective_amount=Decimal("41.25"))

    tx = tx_repo.get_by_id(tx_id)
    assert tx.importo == Decimal("41.25")
    assert tx.data == "2026-11-14"

    # La regola madre ha aggiornato la stima base per il mese successivo
    rule = rec_repo.get_rule_by_id(occ.ricorrenza_id)
    assert rule.importo == Decimal("41.25")

    # Al mese successivo la nuova occorrenza nasce con il riferimento aggiornato (41.25)
    assert rec_uc.generate_due_occurrences(as_of_date=date(2026, 12, 15)) == 1
    next_pending = rec_uc.get_pending_queue()
    assert len(next_pending) == 1
    assert next_pending[0].importo == Decimal("41.25")


def test_update_rule_persists_changes_and_validates_inputs(recurring_env):
    from src.core.domain.exceptions import InvalidAmountError, ValidationError

    rec_uc = recurring_env["rec_uc"]
    rec_repo = recurring_env["rec_repo"]

    rule_id = rec_uc.create_rule(
        nome="Luce Casa",
        tipologia=TipologiaMovimento.SPESA,
        importo=Decimal("45.00"),
        conto_id=1,
        categoria_id=1,
        frequenza=FrequenzaRicorrenza.MENSILE,
        data_inizio="2026-11-10",
        importo_variabile=False,
        generate_immediately=False,
    )

    updated = rec_uc.update_rule(
        rule_id=rule_id,
        nome="Elettricita Residenza",
        importo=Decimal("68.50"),
        conto_id=1,
        categoria_id=2,
        descrizione="Bolletta luce bimestrale",
        frequenza=FrequenzaRicorrenza.TRIMESTRALE,
        prossima_data="2026-12-01",
        data_fine="2027-12-31",
        importo_variabile=True,
        generate_immediately=True,
        as_of_date=date(2026, 12, 5),
    )
    assert updated is True

    rule = rec_repo.get_rule_by_id(rule_id)
    assert rule is not None
    assert rule.nome == "Elettricita Residenza"
    assert rule.tipologia == TipologiaMovimento.SPESA
    assert rule.importo == Decimal("68.50")
    assert rule.categoria_id == 2
    assert rule.descrizione == "Bolletta luce bimestrale"
    assert rule.frequenza == FrequenzaRicorrenza.TRIMESTRALE
    assert rule.giorno_ancora == 1
    assert rule.data_inizio == "2026-11-10"
    assert rule.data_fine == "2027-12-31"
    assert rule.importo_variabile is True

    pending = rec_uc.get_pending_queue()
    assert len(pending) == 1
    assert pending[0].importo == Decimal("68.50")
    assert pending[0].data_prevista == "2026-12-01"
    assert pending[0].categoria_id == 2

    assert rec_uc.update_rule(
        rule_id=999999,
        nome="Inesistente",
        importo=Decimal("10.00"),
        conto_id=1,
        categoria_id=1,
    ) is False

    with pytest.raises(ValidationError):
        rec_uc.update_rule(rule_id=rule_id, nome="   ", importo=Decimal("10.00"), conto_id=1, categoria_id=1)

    with pytest.raises(InvalidAmountError):
        rec_uc.update_rule(rule_id=rule_id, nome="Luce", importo=Decimal("0.00"), conto_id=1, categoria_id=1)

    with pytest.raises(ValidationError):
        rec_uc.update_rule(
            rule_id=rule_id,
            nome="Luce",
            importo=Decimal("10.00"),
            conto_id=1,
            categoria_id=1,
            data_fine="2026-10-01",
        )
