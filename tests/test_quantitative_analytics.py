import sqlite3
import pandas as pd
import pytest

from config import DATABASE_PATH
from src.adapters.outbound.persistence.sqlite_analytics_repo import SqliteAnalyticsRepository
from src.core.usecases.quantitative_analytics_usecase import (
    QuantitativeAnalyticsUseCase,
    CashRiskMetrics,
    LifestyleElasticityMetrics,
    TimeSeriesAnomalyMetrics,
    MonteCarloMetrics,
    PortfolioAuditMetrics,
    MacroStressTestMetrics,
    FinecoPacRebalancingMetrics,
    LiquidityAnalysisMetrics,
)


@pytest.fixture
def usecase():
    return QuantitativeAnalyticsUseCase(SqliteAnalyticsRepository(DATABASE_PATH))


@pytest.fixture
def df_tx():
    conn = sqlite3.connect(str(DATABASE_PATH))
    df = pd.read_sql_query(
        """
        SELECT 
            t.id, t.data, t.tipologia, t.importo, c.nome AS conto,
            cat.nome AS categoria, cat.macrocategoria,
            t.controparte, t.credito_origine_id, t.descrizione
        FROM transazioni t
        JOIN conti c ON t.conto_id = c.id
        LEFT JOIN categorie cat ON t.categoria_id = cat.id
        ORDER BY t.data ASC;
        """,
        conn,
    )
    conn.close()
    return df


def test_monthly_cash_flows(usecase, df_tx):
    df_monthly = usecase.get_monthly_cash_flows(df_tx)
    assert not df_monthly.empty
    assert "spese" in df_monthly.columns
    assert "entrate" in df_monthly.columns
    assert "flusso_netto" in df_monthly.columns
    assert len(df_monthly) >= 36


def test_cash_risk_and_runway(usecase, df_tx):
    metrics = usecase.analyze_cash_risk_and_runway(df_tx)
    assert isinstance(metrics, CashRiskMetrics)
    assert metrics.var_95 > 0
    assert metrics.var_99 >= metrics.var_95
    assert metrics.cvar_95 >= metrics.var_95
    assert metrics.runway_black_swan_mesi > 0
    assert not metrics.df_runway_scenarios.empty
    assert len(metrics.df_runway_scenarios) == 37


def test_lifestyle_elasticity(usecase, df_tx):
    metrics = usecase.analyze_lifestyle_elasticity(df_tx)
    assert isinstance(metrics, LifestyleElasticityMetrics)
    assert metrics.sample_size >= 5
    assert isinstance(metrics.beta_elasticita, float)
    assert 0.0 <= metrics.r_squared <= 1.0
    assert metrics.mps > 0


def test_time_series_and_outliers(usecase, df_tx):
    metrics = usecase.analyze_time_series_and_outliers(df_tx)
    assert isinstance(metrics, TimeSeriesAnomalyMetrics)
    assert not metrics.df_monthly.empty
    assert "mod_z" in metrics.df_monthly.columns
    assert len(metrics.seasonality_by_month) == 12


def test_monte_carlo_wealth(usecase, df_tx):
    metrics = usecase.simulate_monte_carlo_wealth(
        df_tx=df_tx,
        n_simulations=500,
        horizon_months=36,
        random_seed=42,
    )
    assert isinstance(metrics, MonteCarloMetrics)
    assert metrics.patrimonio_iniziale > 0
    assert not metrics.df_fan_chart.empty
    assert len(metrics.df_fan_chart) == 37
    assert metrics.kpi_1y["mediana"] > 0
    assert metrics.kpi_3y["mediana"] > 0
    assert 0.0 <= metrics.kpi_1y["prob_crescita"] <= 100.0


def test_audit_portfolio_quant(usecase):
    audit = usecase.audit_portfolio_quant()
    assert isinstance(audit, PortfolioAuditMetrics)
    assert audit.total_valore_mercato > 0
    assert audit.hhi > 0
    assert audit.n_eff > 0
    assert not audit.df_holdings.empty
    assert len(audit.df_holdings) == 6
    assert len(audit.structured_warnings) >= 3
    assert all(w.severita in ["ALTA", "MEDIA", "ATTENZIONE"] for w in audit.structured_warnings)


def test_macro_stress_test(usecase):
    stress = usecase.macro_stress_test_portfolio()
    assert isinstance(stress, MacroStressTestMetrics)
    assert not stress.df_results.empty
    assert len(stress.df_results) == 8
    assert len(stress.scenarios_detail) == 8
    assert any(s.scenario_id == "ai_bubble_burst" for s in stress.scenarios_detail)
    assert any(s.scenario_id == "ai_productivity_boom" for s in stress.scenarios_detail)
    assert stress.worst_scenario_loss_euro < 0
    assert stress.best_scenario_gain_euro > 0


def test_macro_stress_test_dynamic_factors_and_volatility(usecase):
    from src.core.usecases.quantitative_analytics_usecase import (
        PortfolioAuditMetrics,
        QuantitativeAnalyticsUseCase,
    )

    assert QuantitativeAnalyticsUseCase.classify_instrument_factor(
        "XIFE2", "Xtrackers Global Infrastructure ESG UCITS ETF 1C", "ETF"
    ) == "infra_utility"
    assert QuantitativeAnalyticsUseCase.classify_instrument_factor(
        "WHCS2", "iShares MSCI World Health Care Sector Advanced UCITS ETF", "ETF"
    ) == "healthcare_defensive"
    assert QuantitativeAnalyticsUseCase.classify_instrument_factor(
        "BTC", "Bitcoin", "Crypto"
    ) == "crypto"

    custom_holdings = pd.DataFrame([
        {"ticker": "XINF_NEW", "nome": "Xtrackers Global Infrastructure ESG UCITS ETF 1C", "asset_class": "ETF", "valore_mercato": 2000.0},
        {"ticker": "BTC", "nome": "Bitcoin", "asset_class": "Crypto", "valore_mercato": 1000.0},
    ])
    fake_audit = PortfolioAuditMetrics(
        total_valore_mercato=3000.0,
        hhi=0.55,
        n_eff=1.8,
        top3_concentration_pct=100.0,
        df_holdings=custom_holdings,
        overlap_warnings=[],
    )

    stress_base = usecase.macro_stress_test_portfolio(audit=fake_audit)
    infra_scen = next(s for s in stress_base.scenarios_detail if s.scenario_id == "infra_supercycle")
    # Entrambi gli asset nuovi devono ricevere shock positivi coerenti con i fattori (non il vecchio fallback -5%)
    assert infra_scen.shocks_per_asset["XINF_NEW"] == pytest.approx(0.220)
    assert infra_scen.shocks_per_asset["BTC"] == pytest.approx(0.080)
    assert "XINF_NEW" in infra_scen.asset_piu_colpito

    stress_vol = usecase.macro_stress_test_portfolio(
        audit=fake_audit,
        vol_multipliers={"XINF_NEW": 0.80, "BTC": 1.50},
    )
    infra_vol = next(s for s in stress_vol.scenarios_detail if s.scenario_id == "infra_supercycle")
    assert infra_vol.shocks_per_asset["XINF_NEW"] == pytest.approx(0.220 * 0.80)
    assert infra_vol.shocks_per_asset["BTC"] == pytest.approx(0.080 * 1.50)


def test_dynamic_probabilities_respond_to_macro_regime_signals(usecase):
    from src.core.usecases.quantitative_analytics_usecase import QuantitativeAnalyticsUseCase

    calm_signals = {
        "vix": 15.0,
        "yield_10y": 3.4,
        "yield_10y_chg_6m_bps": -25.0,
        "curve_10y_3m_bps": 45.0,
        "oil_chg_6m_pct": -4.0,
        "hy_spread_stress_pct": -0.5,
        "ndx_mom_6m_pct": 10.0,
        "source": "live_yahoo",
    }
    probs_calm = QuantitativeAnalyticsUseCase.compute_dynamic_scenario_probabilities(calm_signals)
    assert sum(v["prob_pct"] for v in probs_calm.values()) == pytest.approx(100.0, abs=0.5)
    assert probs_calm["monetary_tightening"]["prob_pct"] < 6.0
    assert probs_calm["soft_landing"]["prob_pct"] > probs_calm["monetary_tightening"]["prob_pct"]

    hawkish_signals = {
        "vix": 26.0,
        "yield_10y": 5.1,
        "yield_10y_chg_6m_bps": 140.0,
        "curve_10y_3m_bps": -35.0,
        "oil_chg_6m_pct": 35.0,
        "hy_spread_stress_pct": 4.5,
        "ndx_mom_6m_pct": -8.0,
        "source": "live_yahoo",
    }
    probs_hawk = QuantitativeAnalyticsUseCase.compute_dynamic_scenario_probabilities(hawkish_signals)
    assert sum(v["prob_pct"] for v in probs_hawk.values()) == pytest.approx(100.0, abs=0.5)
    assert probs_hawk["monetary_tightening"]["prob_pct"] > probs_calm["monetary_tightening"]["prob_pct"] * 2.0
    assert probs_hawk["stagflation"]["prob_pct"] > probs_calm["stagflation"]["prob_pct"]

    stress = usecase.macro_stress_test_portfolio(regime_signals=calm_signals)
    assert stress.regime_signals["source"] == "live_yahoo"
    assert sum(s.expected_impact_euro for s in stress.scenarios_detail) == pytest.approx(stress.expected_return_euro)


def test_fineco_pac_rebalancing(usecase):
    reb = usecase.fineco_pac_rebalancing_plan(monthly_pac=350.0)
    assert isinstance(reb, FinecoPacRebalancingMetrics)
    assert not reb.df_rebalance.empty
    assert reb.tax_drag_risparmiato > 0
    assert reb.commissioni_vendita_risparmiate > 0

    # Test con pesi custom e modalita vendite
    custom_weights = {"SWDA": 0.50, "WITS": 0.10, "EIMI": 0.15, "WHCS": 0.10, "XIFE": 0.10, "HYS": 0.05}
    reb_custom = usecase.fineco_pac_rebalancing_plan(
        monthly_pac=500.0,
        target_weights=custom_weights,
        allow_sales=True,
        strategy_name="Custom Test",
    )
    assert reb_custom.strategia_nome == "Custom Test"
    assert reb_custom.budget_pac_mensile == 500.0
    assert not reb_custom.df_rebalance.empty



def test_analyze_liquidity_composition(usecase):
    metrics = usecase.analyze_liquidity_composition(target_year=2026)
    assert isinstance(metrics, LiquidityAnalysisMetrics)
    assert metrics.totale_liquidita > 0
    assert not metrics.df_conti.empty
    assert not metrics.df_clusters.empty
    assert metrics.hhi_liquidita > 0
    assert metrics.n_eff_conti > 0
    assert metrics.copertura_debito_pct > 0
    assert metrics.debito_passivo >= 0

