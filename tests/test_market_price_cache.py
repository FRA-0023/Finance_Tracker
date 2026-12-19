# -*- coding: utf-8 -*-
from src.container import default_container


def test_market_price_cache_status():
    adapter = default_container.market_price_adapter
    adapter.update_portfolio_prices(force=False, max_age_hours=4.0)
    status = adapter.get_cache_status(max_age_hours=4.0)
    assert "is_fresh" in status
    assert "active_count" in status
    assert status["active_count"] > 0
    assert status["is_fresh"] is True


def test_market_price_cache_hit():
    adapter = default_container.market_price_adapter
    res = adapter.update_portfolio_prices(force=False, max_age_hours=4.0)
    assert len(res) > 0
    # All active items should return status 'cached'
    for _ticker, info in res.items():
        assert info.get("status") == "cached"
        assert "prezzo" in info
        assert info["prezzo"] > 0


def test_market_price_cache_expired_logic():
    adapter = default_container.market_price_adapter
    # Setting max_age_hours to 0 forces cache invalidation logic
    status = adapter.get_cache_status(max_age_hours=0.0)
    assert status["is_fresh"] is False


def test_fx_candidates_and_asset_class_detection():
    from src.adapters.outbound.market_data.market_price_adapter import MarketPriceAdapter
    from src.core.usecases.ingest_broker.instrument_catalog import detect_asset_class

    assert MarketPriceAdapter._build_fx_candidates("USD") == ["USDEUR=X", "EURUSD=X"]
    assert MarketPriceAdapter._build_fx_candidates("EUR/USD") == ["USDEUR=X", "EURUSD=X"]
    assert MarketPriceAdapter._build_fx_candidates("EURUSD=X") == ["USDEUR=X", "EURUSD=X"]
    assert detect_asset_class("USD", "Dollaro USA") == "Valute"
    assert detect_asset_class("EUR/USD", "Cambio Euro Dollaro") == "Valute"
    assert detect_asset_class("CUSTOMFX", "Valuta custom", explicit_class="Valute") == "Valute"


def test_fx_live_quote_inverts_eur_base_pair(monkeypatch):
    from decimal import Decimal
    from pathlib import Path
    from src.adapters.outbound.market_data.market_price_adapter import MarketPriceAdapter

    adapter = MarketPriceAdapter(Path("dummy.db"))

    class _FakeResponse:
        status_code = 200

        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    def _fake_get(url, timeout=4.0):
        # Simula fallimento su USDEUR=X e risposta in USD su EURUSD=X per verificare l'inversione in EUR
        if "USDEUR%3DX" in url:
            return _FakeResponse({"chart": {"result": []}})
        return _FakeResponse({
            "chart": {
                "result": [
                    {"meta": {"regularMarketPrice": 1.25, "currency": "USD"}}
                ]
            }
        })

    monkeypatch.setattr(adapter.session, "get", _fake_get)
    res = adapter.fetch_live_quote("EUR/USD")
    assert res is not None
    price, curr, symbol = res
    assert curr == "EUR"
    assert symbol == "EURUSD=X"
    assert price == Decimal("0.800000")
