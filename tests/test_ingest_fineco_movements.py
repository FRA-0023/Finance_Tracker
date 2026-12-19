# -*- coding: utf-8 -*-
from datetime import datetime
from decimal import Decimal
import io
from pathlib import Path
import sqlite3

import openpyxl

from src.adapters.outbound.persistence.sqlite_patrimonio_repo import SqlitePatrimonioRepository
from src.adapters.outbound.persistence.sqlite_portfolio_repo import SqlitePortfolioRepository
from src.core.usecases.ingest_fineco_movements_usecase import IngestFinecoMovementsUseCase


def _init_temp_db(db_path: Path) -> None:
    schema_sql = Path("schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(str(db_path))
    conn.executescript(schema_sql)
    conn.execute("INSERT INTO conti (nome, istituto, valuta, saldo_iniziale, attivo) VALUES ('Fineco', 'FinecoBank', 'EUR', 0.0, 1)")
    conn.execute("INSERT INTO categorie (nome, macrocategoria, attiva) VALUES ('Spese Bancarie', 'Spese Ordinarie', 1)")
    conn.commit()
    conn.close()


def _build_fineco_excel_bytes() -> io.BytesIO:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Movimenti"
    ws.append(["Conto Corrente: 4397213"])
    ws.append(["Intestazione Conto Corrente: TEST USER"])
    ws.append(["Periodo Dal: 17/09/2026 Al: 16/12/2026"])
    ws.append([])
    ws.append(["Saldo Finale: 1.595,30"])
    for _ in range(7):
        ws.append([])
    ws.append(["Data_Operazione", "Data_Valuta", "Entrate", "Uscite", "Descrizione", "Descrizione_Completa", "Stato"])
    ws.append([datetime(2026, 12, 11), datetime(2026, 12, 11), None, -20.78, "Riten.DIVIDENDI ETF armoniz.", "Rit.div.su 24,000 LIF B EUR STHYB DD", "Contabilizzato"])
    ws.append([datetime(2026, 12, 11), datetime(2026, 12, 11), 79.92, None, "Dividendo Italia", "Div.su 24,000 LIF B EUR STHYB DD", "Contabilizzato"])
    ws.append([datetime(2026, 12, 8), datetime(2026, 12, 8), None, -138.34, "Compravendita Titoli", "Compravendita Titoli XTR GBL USD-1C-ACC Qta/Val.nom. 4,000000", "Contabilizzato"])
    ws.append([datetime(2026, 12, 5), datetime(2026, 12, 5), None, -920.00, "Cambio Valuta", "Cambio 1000,00 USD", "Contabilizzato"])
    ws.append([datetime(2026, 10, 7), datetime(2026, 9, 30), None, -3.80, "Imposta bollo dossier titoli", "Addebito imposta di bollo Dossier: 4397213", "Contabilizzato"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_ingest_fineco_movements_full_pipeline_and_idempotency(tmp_path):
    db_path = tmp_path / "test_fineco.db"
    _init_temp_db(db_path)

    portfolio_repo = SqlitePortfolioRepository(db_path)
    patrimonio_repo = SqlitePatrimonioRepository(db_path)
    usecase = IngestFinecoMovementsUseCase(
        portfolio_repo=portfolio_repo,
        patrimonio_repo=patrimonio_repo,
        market_price_adapter=None,
        db_path=db_path,
    )

    excel_buf = _build_fineco_excel_bytes()
    res1 = usecase.execute(excel_buf, asset_class_default="ETF")

    assert res1.errori == []
    assert res1.operazioni_titoli_inserite == 2
    assert res1.dividendi_netti_inseriti == 1
    assert res1.transazioni_conto_inserite == 1
    assert res1.saldo_liquidita_aggiornato == Decimal("1595.30")

    summary = portfolio_repo.get_portfolio_summary()
    tickers = {row["ticker"]: row for row in summary}
    assert "XIFE" in tickers
    assert tickers["XIFE"]["quote_possedute"] == 4.0
    assert tickers["XIFE"]["pmc"] == round(138.34 / 4.0, 4)

    assert "USD" in tickers
    assert tickers["USD"]["asset_class"] == "Valute"
    assert tickers["USD"]["quote_possedute"] == 1000.0
    assert tickers["USD"]["pmc"] == 0.92

    assert "HYS" in tickers
    assert tickers["HYS"]["totale_dividendi"] == 59.14

    conn = sqlite3.connect(str(db_path))
    tx_count = conn.execute("SELECT COUNT(*) FROM transazioni").fetchone()[0]
    liq_row = conn.execute(
        "SELECT importo FROM saldi_patrimonio_annuali WHERE anno = 2026 AND sezione = 'disponibilita_liquide'"
    ).fetchone()
    conn.close()
    assert tx_count == 1
    assert liq_row is not None and liq_row[0] == 1595.30

    # Verifica idempotenza su seconda importazione dello stesso file
    excel_buf.seek(0)
    res2 = usecase.execute(excel_buf, asset_class_default="ETF")
    assert res2.operazioni_titoli_inserite == 0
    assert res2.dividendi_netti_inseriti == 0
    assert res2.transazioni_conto_inserite == 0
    assert res2.duplicati_scartati == 4


def test_dividend_dedup_against_existing_dossier_row(tmp_path):
    db_path = tmp_path / "test_div_dedup.db"
    _init_temp_db(db_path)

    portfolio_repo = SqlitePortfolioRepository(db_path)
    s_id = portfolio_repo.get_or_create_instrument("HYS", "Amundi EUR Short Term High Yield ESG", asset_class="ETF")
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        INSERT INTO operazioni_investimenti (strumento_id, data, tipo_operazione, quote, prezzo_unitario, commissioni, totale, note, source_hash)
        VALUES (?, '2026-12-11', 'dividendo', 24.0, 2.4642, 0.0, 59.14, 'Importato da file intermediario', 'dossier_hash_1')
        """,
        (s_id,),
    )
    conn.commit()
    conn.close()

    usecase = IngestFinecoMovementsUseCase(portfolio_repo=portfolio_repo, db_path=db_path)
    res = usecase.execute(_build_fineco_excel_bytes(), asset_class_default="ETF")
    assert res.dividendi_netti_inseriti == 0
    assert res.duplicati_scartati >= 1


def test_multicurrency_usd_matches_eur_compravendita_divise(tmp_path):
    db_path = tmp_path / "test_mc_usd.db"
    _init_temp_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        INSERT INTO transazioni (data, tipologia, importo, conto_id, categoria_id, descrizione, source_hash)
        VALUES ('2025-08-19', 'spesa', 200.0, 1, 1, 'Compravendita Divise', 'eur_fx_1')
        """
    )
    conn.commit()
    conn.close()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Conto Corrente: USD014397213"])
    ws.append(["Periodo Dal: 17/09/2022 Al: 16/12/2026"])
    ws.append([])
    ws.append(["Data", "Data_Valuta", "Entrate", "Uscite", "Descrizione", "Descrizione_Completa"])
    ws.append(["19/08/2025", "19/08/2025", 233.26, None, "Cambio valuta", "Compravendita Divise"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    portfolio_repo = SqlitePortfolioRepository(db_path)
    usecase = IngestFinecoMovementsUseCase(portfolio_repo=portfolio_repo, db_path=db_path)
    res = usecase.execute(buf)

    assert res.errori == []
    assert res.operazioni_titoli_inserite == 1

    tickers = {r["ticker"]: r for r in portfolio_repo.get_portfolio_summary()}
    assert "USD" in tickers
    assert tickers["USD"]["asset_class"] == "Valute"
    assert tickers["USD"]["quote_possedute"] == 233.26
    assert tickers["USD"]["capitale_investito_netto"] == 200.0
    assert tickers["USD"]["pmc"] == round(200.0 / 233.26, 4)

    conn = sqlite3.connect(str(db_path))
    remaining_fx_tx = conn.execute("SELECT COUNT(*) FROM transazioni WHERE descrizione = 'Compravendita Divise'").fetchone()[0]
    conn.close()
    assert remaining_fx_tx == 0
