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
    for ticker, info in res.items():
        assert info.get("status") == "cached"
        assert "prezzo" in info
        assert info["prezzo"] > 0


def test_market_price_cache_expired_logic():
    adapter = default_container.market_price_adapter
    # Setting max_age_hours to 0 forces cache invalidation logic
    status = adapter.get_cache_status(max_age_hours=0.0)
    assert status["is_fresh"] is False
