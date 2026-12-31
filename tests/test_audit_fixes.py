# -*- coding: utf-8 -*-
from decimal import Decimal
import io
from pathlib import Path
import sqlite3

import openpyxl
import pandas as pd

from src.adapters.outbound.market_data.market_price_adapter import MarketPriceAdapter
from src.adapters.outbound.persistence.sqlite_analytics_repo import SqliteAnalyticsRepository
from src.adapters.outbound.persistence.sqlite_patrimonio_repo import SqlitePatrimonioRepository
from src.adapters.outbound.persistence.sqlite_portfolio_repo import SqlitePortfolioRepository
from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository
from src.core.usecases.calculate_net_worth_usecase import CalculateNetWorthUseCase
from src.core.usecases.ingest_broker.value_parsing import parse_decimal
from src.core.usecases.ingest_fineco_movements_usecase import IngestFinecoMovementsUseCase
from src.core.usecases.quantitative_analytics_usecase import QuantitativeAnalyticsUseCase
from src.core.usecases.record_quick_entry_usecase import RecordQuickEntryUseCase


def _init_schema_db(db_path: Path) -> None:
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(str(db_path))
    conn.executescript(schema_sql)
    conn.execute("INSERT INTO conti (nome, istituto, valuta, saldo_iniziale, attivo) VALUES ('Conto Principale', 'Banca', 'EUR', 0.0, 1)")
    conn.execute("INSERT INTO conti (nome, istituto, valuta, saldo_iniziale, attivo) VALUES ('Portafoglio Contanti', 'Cassa', 'EUR', 0.0, 1)")
    conn.execute("INSERT INTO categorie (nome, macrocategoria, attiva) VALUES ('Cibo', 'Necessità', 1)")
    conn.execute("INSERT INTO categorie (nome, macrocategoria, attiva) VALUES ('Casa', 'Spese Fisse', 1)")
    conn.execute("INSERT INTO categorie (nome, macrocategoria, attiva) VALUES ('Altro', 'Varie', 1)")
    conn.commit()
    conn.close()


def test_quick_entry_word_boundaries_and_date_before_amount(tmp_path: Path):
    db_path = tmp_path / "quick_test.db"
    _init_schema_db(db_path)
    repo = SqliteTransactionRepository(db_path)
    uc = RecordQuickEntryUseCase(repo, repo)

    # Parole che contengono 'reso' come sottostringa devono restare spese positive
    tx_coffee = uc.execute("2.50 espresso al bar")
    assert tx_coffee.importo == Decimal("2.50")

    tx_ticket = uc.execute("15 ingresso museo")
    assert tx_ticket.importo == Decimal("15.00")

    # Storno esplicito con parola intera resta negativo
    tx_refund = uc.execute("30 reso scarpe")
    assert tx_refund.importo == Decimal("-30.00")

    # Data prima dell'importo non deve essere catturata come cifra monetaria
    tx_iso = uc.execute("2026-05-10 25.50 pranzo")
    assert tx_iso.data == "2026-05-10"
    assert tx_iso.importo == Decimal("25.50")

    tx_eu = uc.execute("11/05/2026 42,80 cena")
    assert tx_eu.data == "2026-05-11"
    assert tx_eu.importo == Decimal("42.80")

    # Separatore migliaia italiano
    tx_k = uc.execute("1.250,00 affitto casa")
    assert tx_k.importo == Decimal("1250.00")

    # 'incassato' non deve deviare su Portafoglio Contanti per la sottostringa 'cassa'
    tx_inc = uc.execute("50 incassato consulenza")
    assert tx_inc.conto_id == repo.get_account_id_by_name("Conto Principale")


def test_fineco_multicurrency_reimport_idempotency_and_fx_cash_guard(tmp_path: Path):
    db_path = tmp_path / "mc_idemp.db"
    _init_schema_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        INSERT INTO transazioni (data, tipologia, importo, conto_id, categoria_id, descrizione, source_hash)
        VALUES ('2025-08-19', 'spesa', 200.0, 1, 1, 'Compravendita Divise', 'eur_fx_idemp_1')
        """
    )
    conn.commit()
    conn.close()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Conto Corrente: USD014397213"])
    ws.append(["Periodo Dal: 17/09/2022 Al: 16/12/2026"])
    ws.append(["Saldo Finale: 1.234,56"])
    ws.append(["Data", "Data_Valuta", "Entrate", "Uscite", "Descrizione", "Descrizione_Completa"])
    ws.append(["19/08/2025", "19/08/2025", 233.26, None, "Cambio valuta", "Compravendita Divise"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    portfolio_repo = SqlitePortfolioRepository(db_path)
    patrimonio_repo = SqlitePatrimonioRepository(db_path)
    usecase = IngestFinecoMovementsUseCase(portfolio_repo, patrimonio_repo=patrimonio_repo, db_path=db_path)

    res1 = usecase.execute(buf)
    assert res1.errori == []
    assert res1.operazioni_titoli_inserite == 1
    assert res1.saldo_liquidita_aggiornato is None

    # La seconda importazione dello stesso file deve scartare il duplicato senza generare falsi errori
    buf.seek(0)
    res2 = usecase.execute(buf)
    assert res2.errori == []
    assert res2.operazioni_titoli_inserite == 0
    assert res2.duplicati_scartati == 1

    conn = sqlite3.connect(str(db_path))
    liq_cnt = conn.execute("SELECT COUNT(*) FROM saldi_patrimonio_annuali WHERE sezione = 'disponibilita_liquide'").fetchone()[0]
    conn.close()
    assert liq_cnt == 0


def test_lifestyle_elasticity_constant_income_no_crash(tmp_path: Path):
    db_path = tmp_path / "const_inc.db"
    _init_schema_db(db_path)
    uc = QuantitativeAnalyticsUseCase(SqliteAnalyticsRepository(db_path))

    rows = []
    for m in range(1, 7):
        rows.append({"data": f"2026-{m:02d}-01", "tipologia": "entrata", "importo": 2000.0})
        rows.append({"data": f"2026-{m:02d}-10", "tipologia": "spesa", "importo": 800.0 + m * 20.0})
    df_tx = pd.DataFrame(rows)

    metrics = uc.analyze_lifestyle_elasticity(df_tx)
    assert metrics.sample_size == 6
    assert metrics.beta_elasticita == 0.0
    assert metrics.r_squared == 0.0


def test_market_price_adapter_skips_isin_search_when_primary_hits_and_skips_query2_on_404(monkeypatch, tmp_path: Path):
    adapter = MarketPriceAdapter(tmp_path / "dummy.db")
    called_urls: list[str] = []

    class _Resp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def _fake_get(url: str, timeout: float = 4.0):
        called_urls.append(url)
        if "SWDA.MI" in url and "query1" in url:
            return _Resp(200, {"chart": {"result": [{"meta": {"regularMarketPrice": 105.5, "currency": "EUR"}}]}})
        return _Resp(404, {})

    monkeypatch.setattr(adapter.session, "get", _fake_get)

    hit = adapter.fetch_live_quote("SWDA", preferred_symbol="SWDA.MI", isin="IE00B4L5Y983")
    assert hit == (Decimal("105.5"), "EUR", "SWDA.MI")
    assert len(called_urls) == 1
    assert "/v1/finance/search" not in called_urls[0]

    called_urls.clear()
    miss = adapter.fetch_live_quote("UNKNOWN_TICKER")
    assert miss is None
    # Con HTTP 404 su query1 non deve ripetere inutilmente lo stesso simbolo su query2
    assert all("query2" not in u for u in called_urls)


def test_calculate_net_worth_bulk_historical_consistency(tmp_path: Path):
    db_path = tmp_path / "nw_bulk.db"
    _init_schema_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prezzi_storici_mensili (
            strumento_id INTEGER NOT NULL REFERENCES strumenti_finanziari(id) ON DELETE CASCADE,
            mese TEXT NOT NULL,
            chiusura REAL NOT NULL,
            PRIMARY KEY (strumento_id, mese)
        );
        """
    )
    conn.execute("INSERT INTO transazioni (data, tipologia, importo, conto_id, descrizione) VALUES ('2025-01-10', 'entrata', 3000.0, 1, 'Stipendio')")
    conn.execute("INSERT INTO transazioni (data, tipologia, importo, conto_id, categoria_id, descrizione) VALUES ('2025-02-15', 'spesa', 500.0, 1, 1, 'Spesa')")
    conn.execute("INSERT INTO transazioni (data, tipologia, importo, conto_id, controparte, descrizione) VALUES ('2025-03-05', 'credito', 400.0, 1, 'Mario', 'Prestito')")
    conn.execute("INSERT INTO transazioni (data, tipologia, importo, conto_id, controparte, descrizione) VALUES ('2025-03-06', 'credito', 200.0, 1, 'Familiare', 'Interno')")
    conn.execute("INSERT INTO strumenti_finanziari (id, ticker, nome, asset_class) VALUES (1, 'SWDA', 'MSCI World', 'ETF')")
    conn.execute("INSERT INTO operazioni_investimenti (strumento_id, data, tipo_operazione, quote, prezzo_unitario, totale) VALUES (1, '2025-02-20', 'acquisto', 10.0, 100.0, 1000.0)")
    conn.execute("INSERT INTO prezzi_mercato (strumento_id, prezzo_corrente, valuta) VALUES (1, 120.0, 'EUR')")
    conn.execute("INSERT INTO prezzi_storici_mensili (strumento_id, mese, chiusura) VALUES (1, '2025-02', 110.0)")
    conn.execute("INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione, source_file) VALUES (2025, 'debiti', 'Prestito', 1000.0, '2025-12-31', 'test')")
    conn.commit()
    conn.close()

    uc = CalculateNetWorthUseCase(SqliteAnalyticsRepository(db_path), SqlitePortfolioRepository(db_path))
    annual, monthly = uc.get_historical_series()

    assert len(annual) == 1
    assert len(monthly) == 3

    by_m = {s.periodo: s for s in monthly}
    # A febbraio il debito pre-PAC (2025-03) non va ancora applicato e la valorizzazione usa la chiusura 110 EUR
    assert by_m["2025-02"].investimenti == Decimal("1100.00")
    assert by_m["2025-02"].debiti_passivi == Decimal("0.00")
    # A marzo i crediti escludono 'Familiare' (400 EUR), l'ultimo mese usa il prezzo live 120 EUR (1200) e si attiva il debito 1000 EUR
    assert by_m["2025-03"].crediti_attivi == Decimal("400.00")
    assert by_m["2025-03"].investimenti == Decimal("1200.00")
    assert by_m["2025-03"].debiti_passivi == Decimal("1000.00")

    port_hist = uc.get_portfolio_monthly_history()
    assert len(port_hist) == 1
    assert port_hist[0]["capitale_cumulato"] == Decimal("1000.00")
    assert port_hist[0]["valore_portafoglio"] == Decimal("1200.00")


def test_parse_decimal_handles_bool_and_non_finite():
    assert parse_decimal(True) is None
    assert parse_decimal(False) is None
    assert parse_decimal(float("inf")) is None
    assert parse_decimal(float("-inf")) is None
    assert parse_decimal("1.234,56 €") == Decimal("1234.56")


def test_macro_regime_signals_parallel_mock(tmp_path: Path):
    class _FakeAdapter:
        def fetch_weekly_closes(self, symbol: str, range_period: str = "6mo", timeout: float = 2.0):
            data = {
                "^VIX": [20.0, 16.5],
                "^TNX": [4.2, 4.0],
                "^IRX": [3.8, 3.7],
                "CL=F": [70.0, 73.5],
                "HYG": [78.0, 79.56],
                "IEF": [95.0, 95.95],
                "^NDX": [18000.0, 19800.0],
            }
            return data.get(symbol, [])

    uc = QuantitativeAnalyticsUseCase(SqliteAnalyticsRepository(tmp_path / "unused.db"), market_data_adapter=_FakeAdapter())
    sig = uc.fetch_macro_regime_signals()
    assert sig["source"] == "live_yahoo"
    assert sig["vix"] == 16.5
    assert sig["yield_10y"] == 4.0
    assert sig["ndx_mom_6m_pct"] == 10.0


def test_market_price_adapter_historical_prices_batch_and_skip(monkeypatch, tmp_path: Path):
    db_path = tmp_path / "hist_batch.db"
    _init_schema_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute("INSERT INTO strumenti_finanziari (id, ticker, nome, asset_class, attivo) VALUES (1, 'SWDA', 'MSCI World', 'ETF', 1)")
    conn.execute("INSERT INTO prezzi_mercato (strumento_id, prezzo_corrente, valuta, fonte) VALUES (1, 100.0, 'EUR', 'Yahoo (SWDA.MI)')")
    conn.commit()
    conn.close()

    adapter = MarketPriceAdapter(db_path)
    calls: list[str] = []

    class _HistResp:
        status_code = 200

        def json(self):
            return {
                "chart": {
                    "result": [
                        {
                            "timestamp": [1735689600, 1738368000],
                            "indicators": {"quote": [{"close": [98.5, 101.2]}]},
                        }
                    ]
                }
            }

    def _fake_get(url: str, timeout: float = 6.0):
        calls.append(url)
        return _HistResp()

    monkeypatch.setattr(adapter.session, "get", _fake_get)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    adapter._update_historical_prices(conn, force=True)
    rows = conn.execute("SELECT mese, chiusura FROM prezzi_storici_mensili ORDER BY mese ASC").fetchall()
    conn.close()

    assert len(calls) == 1
    assert [(r["mese"], r["chiusura"]) for r in rows] == [("2025-01", 98.5), ("2025-02", 101.2)]
