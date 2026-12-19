"""
Caso d'uso per l'analisi quantitativa, econometrica e probabilistica avanzata.
Fornisce quattro modelli deterministici calibrati sulle serie storiche reali:
1. Rischio di Cassa & Runway Dinamica (VaR, CVaR e Stress Test a 3 Scenari).
2. Econometria del Comportamento: Lifestyle Inflation ed Elasticita Spesa-Reddito (OLS Log-Log e MPS).
3. Scomposizione della Serie Temporale & Rilevamento Deterministico Outlier (Modified Z-Score MAD e STL).
4. Dinamica Patrimoniale Probabilistica (Simulazione Monte Carlo vettorizzata a 2.000 iterazioni).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.seasonal import seasonal_decompose

from src.core.ports.analytics_repository import IAnalyticsReadPort


@dataclass
class CashRiskMetrics:
    var_95: float
    var_99: float
    cvar_95: float
    cvar_99: float
    liquidita_attuale: float
    spesa_media_mensile: float
    spesa_mediana_mensile: float
    spesa_trailing_12m: float
    entrate_trailing_12m: float
    burn_base: float
    runway_base_mesi: float
    burn_severe: float
    runway_severe_mesi: float
    burn_black_swan: float
    runway_black_swan_mesi: float
    df_runway_scenarios: pd.DataFrame


@dataclass
class LifestyleElasticityMetrics:
    sample_size: int
    beta_elasticita: float
    beta_std_err: float
    beta_ci_low: float
    beta_ci_high: float
    p_value: float
    r_squared: float
    mps: float
    mps_r_squared: float
    classification: str
    df_points: pd.DataFrame


@dataclass
class TimeSeriesAnomalyMetrics:
    df_monthly: pd.DataFrame
    outlier_months: List[Dict[str, Any]]
    seasonality_by_month: Dict[int, float]
    outlier_transactions: List[Dict[str, Any]]


@dataclass
class MonteCarloMetrics:
    patrimonio_iniziale: float
    liquidita: float
    finanziario: float
    materiale: float
    quota_investita: float
    n_simulations: int
    horizon_months: int
    df_fan_chart: pd.DataFrame
    kpi_1y: Dict[str, float]
    kpi_3y: Dict[str, float]
    kpi_5y: Dict[str, float]



@dataclass
class PortfolioAuditWarning:
    id: str
    titolo: str
    severita: str  # 'ALTA', 'MEDIA', 'ATTENZIONE'
    badge_colore: str  # '#ef4444', '#f59e0b', '#3b82f6'
    metrica_evidenza: str
    descrizione: str
    impatto_operativo: str


@dataclass
class PortfolioAuditMetrics:
    total_valore_mercato: float
    hhi: float
    n_eff: float
    top3_concentration_pct: float
    df_holdings: pd.DataFrame
    overlap_warnings: List[str]
    structured_warnings: List[PortfolioAuditWarning] = field(default_factory=list)


@dataclass
class MacroScenarioDetail:
    scenario_id: str
    nome: str
    descrizione_trigger: str
    probabilita_condizionata_pct: float
    probabilita_label: str
    canale_trasmissione: str
    asset_piu_colpito: str
    asset_piu_resiliente: str
    impatto_pct: float
    impatto_euro: float
    shocks_per_asset: Dict[str, float]
    dettaglio_calcolo: List[Dict[str, Any]]
    regime: str = "Avverso"
    dinamica_macro: str = ""
    motivazione_probabilita: str = ""
    expected_impact_euro: float = 0.0


@dataclass
class MacroStressTestMetrics:
    df_results: pd.DataFrame
    worst_scenario_name: str
    worst_scenario_loss_pct: float
    worst_scenario_loss_euro: float
    best_scenario_name: str = ""
    best_scenario_gain_pct: float = 0.0
    best_scenario_gain_euro: float = 0.0
    expected_return_pct: float = 0.0
    expected_return_euro: float = 0.0
    regime_signals: Dict[str, Any] = field(default_factory=dict)
    scenarios_detail: List[MacroScenarioDetail] = field(default_factory=list)


@dataclass
class FinecoPacRebalancingMetrics:
    df_rebalance: pd.DataFrame
    tax_drag_risparmiato: float
    commissioni_vendita_risparmiate: float
    target_equity_core_pct: float
    budget_pac_mensile: float = 300.0
    strategia_nome: str = "Personalizzata"
    mesi_stimati_pareggio: int = 12
    totale_deficit_euro: float = 0.0
    top_deficit_ticker: str = "SWDA"
    top_deficit_euro: float = 0.0



@dataclass
class LiquidityAnalysisMetrics:
    totale_liquidita: float
    target_year: int
    prev_year: Optional[int]
    df_conti: pd.DataFrame
    df_clusters: pd.DataFrame
    hhi_liquidita: float
    n_eff_conti: float
    banca_principale: str
    peso_banca_principale_pct: float
    totale_bancario: float
    peso_bancario_pct: float
    totale_contante: float
    peso_contante_pct: float
    totale_carte_fintech: float
    peso_carte_fintech_pct: float
    debito_passivo: float
    liquidita_netta: float
    copertura_debito_pct: float


class QuantitativeAnalyticsUseCase:
    """
    Motore analitico per l'elaborazione dei modelli quantitativi e statistici.
    Opera in modalita deterministica sui dati estratti da database SQLite.
    """

    def __init__(self, analytics_repo: IAnalyticsReadPort):
        self.analytics_repo = analytics_repo

    def get_monthly_cash_flows(self, df_tx: pd.DataFrame) -> pd.DataFrame:
        """
        Costruisce una serie temporale mensile continua e priva di buchi
        per entrate, spese ordinarie, investimenti e saldo netto.
        """
        if df_tx.empty:
            return pd.DataFrame()

        df_work = df_tx.copy()
        df_work["mese"] = df_work["data"].str.slice(0, 7)

        spese_m = (
            df_work[df_work["tipologia"].isin(["spesa", "beneficienza"])]
            .groupby("mese")["importo"]
            .sum()
        )
        entrate_m = (
            df_work[df_work["tipologia"].isin(["entrata", "rimborso_credito"])]
            .groupby("mese")["importo"]
            .sum()
        )
        inv_m = (
            df_work[df_work["tipologia"] == "investimento"]
            .groupby("mese")["importo"]
            .sum()
        )

        min_m = df_work["data"].min()[:7]
        max_m = df_work["data"].max()[:7]
        all_months = pd.date_range(
            start=f"{min_m}-01", end=f"{max_m}-01", freq="MS"
        ).strftime("%Y-%m")

        df_monthly = pd.DataFrame(index=all_months)
        df_monthly.index.name = "mese"
        df_monthly["spese"] = spese_m.reindex(all_months).fillna(0.0)
        df_monthly["entrate"] = entrate_m.reindex(all_months).fillna(0.0)
        df_monthly["investimenti"] = inv_m.reindex(all_months).fillna(0.0)
        df_monthly["flusso_netto"] = (
            df_monthly["entrate"] - df_monthly["spese"] - df_monthly["investimenti"]
        )
        df_monthly["risparmio_primario"] = df_monthly["entrate"] - df_monthly["spese"]

        return df_monthly.reset_index()

    def get_latest_liquidita(self) -> float:
        """Recupera la liquidita totale certificata dall'ultimo bilancio patrimoniale."""
        with self.analytics_repo.session() as db:
            row = db.fetch_one(
                """
                SELECT SUM(importo) AS totale
                FROM saldi_patrimonio_annuali
                WHERE anno = (SELECT MAX(anno) FROM saldi_patrimonio_annuali)
                  AND sezione = 'disponibilita_liquide'
                """
            )
            if row and row["totale"] is not None:
                return float(row["totale"])

            # Fallback su saldo progressivo delle transazioni
            row_alt = db.fetch_one(
                "SELECT saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data DESC, transazione_id DESC LIMIT 1"
            )
            return float(row_alt["saldo_progressivo"]) if row_alt else 5000.0

    def analyze_cash_risk_and_runway(
        self, df_tx: pd.DataFrame, liquidita_override: Optional[float] = None
    ) -> CashRiskMetrics:
        """
        Calcola Value at Risk e Conditional VaR empirici sulle uscite mensili
        e simula la dinamica di de-cumulo della liquidita sotto tre scenari di stress test.
        """
        df_monthly = self.get_monthly_cash_flows(df_tx)
        liquidita = (
            liquidita_override
            if liquidita_override is not None
            else self.get_latest_liquidita()
        )

        spese_serie = df_monthly[df_monthly["spese"] > 0]["spese"]
        if spese_serie.empty:
            spese_serie = pd.Series([200.0])

        spesa_media = float(spese_serie.mean())
        spesa_mediana = float(spese_serie.median())

        # Stima empirica non parametrica: evita l'assunzione gaussiana che sottostima le code asimmetriche delle spese mensili
        var_95 = float(np.percentile(spese_serie, 95))
        var_99 = float(np.percentile(spese_serie, 99))

        # CVaR (Expected Shortfall) cattura la severità media nella coda oltre la soglia VaR, più conservativo del solo quantile
        tail_95 = spese_serie[spese_serie >= var_95]
        cvar_95 = float(tail_95.mean()) if not tail_95.empty else var_95

        tail_99 = spese_serie[spese_serie >= var_99]
        cvar_99 = float(tail_99.mean()) if not tail_99.empty else var_99

        # Finestra trailing 12M per ancorare il burn rate al regime corrente anziche a fasi passate
        trailing_12 = df_monthly.tail(12)
        spesa_tr12 = (
            float(trailing_12["spese"].mean()) if not trailing_12.empty else spesa_media
        )
        entrate_tr12 = (
            float(trailing_12["entrate"].mean()) if not trailing_12.empty else 0.0
        )

        # Scenario 1: Base (tasso di assorbimento ordinario trailing)
        burn_base = max(0.0, spesa_tr12 - entrate_tr12)
        runway_base = (liquidita / burn_base) if burn_base > 0 else 999.0

        # Scenario 2: Severe Cut (riduzione del 70% dei ricavi, spesa ordinaria costante)
        entrate_severe = entrate_tr12 * 0.30
        burn_severe = max(1.0, spesa_tr12 - entrate_severe)
        runway_severe = liquidita / burn_severe

        # Scenario 3: Black Swan (entrate totalmente azzerate e uscite al VaR 95%)
        burn_black_swan = var_95
        runway_black_swan = liquidita / burn_black_swan

        # Proiezione temporale mese per mese (0..36 mesi)
        mesi_orizzonte = 36
        timeline = list(range(mesi_orizzonte + 1))
        scen_base = [
            max(0.0, liquidita - (burn_base * m))
            if burn_base > 0
            else (liquidita + (entrate_tr12 - spesa_tr12) * m)
            for m in timeline
        ]
        scen_severe = [max(0.0, liquidita - (burn_severe * m)) for m in timeline]
        scen_black = [max(0.0, liquidita - (burn_black_swan * m)) for m in timeline]

        df_scenarios = pd.DataFrame(
            {
                "mese_futuro": timeline,
                "scenario_base": scen_base,
                "scenario_severe_cut": scen_severe,
                "scenario_black_swan": scen_black,
            }
        )

        return CashRiskMetrics(
            var_95=var_95,
            var_99=var_99,
            cvar_95=cvar_95,
            cvar_99=cvar_99,
            liquidita_attuale=liquidita,
            spesa_media_mensile=spesa_media,
            spesa_mediana_mensile=spesa_mediana,
            spesa_trailing_12m=spesa_tr12,
            entrate_trailing_12m=entrate_tr12,
            burn_base=burn_base,
            runway_base_mesi=runway_base,
            burn_severe=burn_severe,
            runway_severe_mesi=runway_severe,
            burn_black_swan=burn_black_swan,
            runway_black_swan_mesi=runway_black_swan,
            df_runway_scenarios=df_scenarios,
        )

    def analyze_lifestyle_elasticity(
        self, df_tx: pd.DataFrame
    ) -> LifestyleElasticityMetrics:
        """
        Esegue la regressione econometrica OLS in forma logaritmica (Log-Log)
        per stimare l'elasticita spesa-reddito e calcola la Propensione Marginale al Risparmio (MPS).
        """
        df_monthly = self.get_monthly_cash_flows(df_tx)

        # Soglia minima 50 EUR per escludere mesi incompleti o micro-flussi che esplodono in scala logaritmica (high leverage)
        df_valid = df_monthly[
            (df_monthly["entrate"] >= 50.0) & (df_monthly["spese"] >= 50.0)
        ].copy()

        if len(df_valid) < 5:
            # Sotto 5 osservazioni i gradi di libertà (n - 2) rendono gli intervalli di confidenza statisticamente inutilizzabili
            return LifestyleElasticityMetrics(
                sample_size=len(df_valid),
                beta_elasticita=0.0,
                beta_std_err=0.0,
                beta_ci_low=0.0,
                beta_ci_high=0.0,
                p_value=1.0,
                r_squared=0.0,
                mps=1.0,
                mps_r_squared=0.0,
                classification="Dati insufficienti",
                df_points=df_valid,
            )

        log_x = np.log(df_valid["entrate"].values)
        log_y = np.log(df_valid["spese"].values)

        # Specificazione log-log: la pendenza beta stima l'elasticità percentuale della spesa rispetto al reddito
        res_ols = stats.linregress(log_x, log_y)
        beta = float(res_ols.slope)
        intercept = float(res_ols.intercept)
        r_squared = float(res_ols.rvalue**2)
        p_val = float(res_ols.pvalue)
        std_err = float(res_ols.stderr)

        # Intervallo di confidenza al 95% per il coefficiente di elasticita
        t_crit = stats.t.ppf(0.975, df=len(df_valid) - 2)
        ci_low = float(beta - t_crit * std_err)
        ci_high = float(beta + t_crit * std_err)

        # Calcolo punti stimati per la retta di regressione
        df_valid["log_entrate"] = log_x
        df_valid["log_spese"] = log_y
        df_valid["fitted_spese"] = np.exp(intercept + beta * log_x)

        # Propensione Marginale al Risparmio (MPS = dRisparmio/dEntrate): misura quanta parte di ogni euro extra resta liquida o investita
        res_mps = stats.linregress(
            df_valid["entrate"].values, df_valid["risparmio_primario"].values
        )
        mps = float(res_mps.slope)
        mps_r2 = float(res_mps.rvalue**2)

        # Classificazione economica della risposta ai ricavi
        if beta <= 0.05:
            classification = "Completamente Disaccoppiata (Disciplina Massima)"
        elif beta < 0.40:
            classification = "Anelastica & Protetta (Basso Lifestyle Creep)"
        elif beta < 0.85:
            classification = "Moderata Elasticita (Espansione Parziale)"
        else:
            classification = "Lifestyle Inflation Elevata (Assorbimento Ricavi)"

        return LifestyleElasticityMetrics(
            sample_size=len(df_valid),
            beta_elasticita=beta,
            beta_std_err=std_err,
            beta_ci_low=ci_low,
            beta_ci_high=ci_high,
            p_value=p_val,
            r_squared=r_squared,
            mps=mps,
            mps_r_squared=mps_r2,
            classification=classification,
            df_points=df_valid[
                [
                    "mese",
                    "entrate",
                    "spese",
                    "log_entrate",
                    "log_spese",
                    "fitted_spese",
                    "risparmio_primario",
                ]
            ],
        )

    def analyze_time_series_and_outliers(
        self, df_tx: pd.DataFrame
    ) -> TimeSeriesAnomalyMetrics:
        """
        Esegue la scomposizione della serie storica mensile (STL / additiva)
        e applica l'algoritmo Modified Z-Score basato su MAD per isolare gli outlier.
        """
        df_monthly = self.get_monthly_cash_flows(df_tx)
        if df_monthly.empty:
            return TimeSeriesAnomalyMetrics(
                df_monthly=pd.DataFrame(),
                outlier_months=[],
                seasonality_by_month={},
                outlier_transactions=[],
            )

        spese_arr = df_monthly["spese"].values
        mediana_spese = float(np.median(spese_arr))
        scarti_assoluti = np.abs(spese_arr - mediana_spese)
        mad = float(np.median(scarti_assoluti))
        # Con oltre metà dei mesi uguali alla mediana (MAD = 0), ripiega sullo scarto medio per evitare divisioni per zero
        if mad == 0.0:
            mad = (
                float(np.mean(scarti_assoluti))
                if np.mean(scarti_assoluti) > 0
                else 100.0
            )

        # Modified Z-Score (Iglewicz & Hoaglin): il fattore 0.6745 normalizza il MAD sulla scala della deviazione standard gaussiana,
        # resistendo all'effetto masking che gli outlier estremi esercitano sulla media campionaria
        mod_z = 0.6745 * (spese_arr - mediana_spese) / mad
        df_monthly["mod_z"] = mod_z
        df_monthly["is_outlier"] = mod_z > 3.0

        # Decomposizione della serie temporale additiva se sono presenti almeno 24 mesi
        seasonality_map: Dict[int, float] = {m: 0.0 for m in range(1, 13)}
        df_monthly["trend"] = np.nan
        df_monthly["seasonal"] = np.nan
        df_monthly["residual"] = np.nan

        # La decomposizione stagionale a periodo 12 richiede almeno 2 cicli completi (24 mesi) per stimare la componente ricorrente
        if len(df_monthly) >= 24:
            try:
                date_idx = pd.date_range(
                    start=f"{df_monthly['mese'].iloc[0]}-01",
                    periods=len(df_monthly),
                    freq="MS",
                )
                ts_series = pd.Series(df_monthly["spese"].values, index=date_idx)
                decomp = seasonal_decompose(ts_series, model="additive", period=12)

                df_monthly["trend"] = decomp.trend.values
                df_monthly["seasonal"] = decomp.seasonal.values
                df_monthly["residual"] = decomp.resid.values

                # Profilo medio della componente stagionale per mese di calendario (1..12)
                mean_seasonal = decomp.seasonal.groupby(decomp.seasonal.index.month).mean()
                for m_int in range(1, 13):
                    seasonality_map[m_int] = float(mean_seasonal.get(m_int, 0.0))
            except Exception:
                pass

        # Lista mesi outlier ordinata per scostamento decrescente
        outliers_df = df_monthly[df_monthly["is_outlier"]].sort_values(
            by="mod_z", ascending=False
        )
        outlier_months = [
            {
                "mese": row["mese"],
                "spese": float(row["spese"]),
                "mod_z": float(row["mod_z"]),
            }
            for _, row in outliers_df.iterrows()
        ]

        # Rilevamento delle singole transazioni di spesa eccezionali
        df_spese_tx = df_tx[
            df_tx["tipologia"].isin(["spesa", "beneficienza"])
        ].copy()
        tx_outliers: List[Dict[str, Any]] = []

        if not df_spese_tx.empty:
            tx_importi = df_spese_tx["importo"].values
            med_tx = float(np.median(tx_importi))
            mad_tx = float(np.median(np.abs(tx_importi - med_tx)))
            if mad_tx > 0:
                df_spese_tx["mod_z"] = 0.6745 * (tx_importi - med_tx) / mad_tx
                high_tx = df_spese_tx[df_spese_tx["mod_z"] > 5.0].sort_values(
                    by="importo", ascending=False
                )
                tx_outliers = [
                    {
                        "data": str(r["data"]),
                        "importo": float(r["importo"]),
                        "categoria": str(r.get("categoria", "—")),
                        "descrizione": str(r.get("descrizione", "—")),
                        "mod_z": float(r["mod_z"]),
                    }
                    for _, r in high_tx.head(10).iterrows()
                ]

        return TimeSeriesAnomalyMetrics(
            df_monthly=df_monthly,
            outlier_months=outlier_months,
            seasonality_by_month=seasonality_map,
            outlier_transactions=tx_outliers,
        )

    def simulate_monte_carlo_wealth(
        self,
        df_tx: pd.DataFrame,
        n_simulations: int = 2000,
        horizon_months: int = 60,
        expected_annual_return: float = 0.065,
        annual_volatility: float = 0.14,
        random_seed: int = 42,
    ) -> MonteCarloMetrics:
        """
        Esegue la simulazione Monte Carlo vettorizzata del Patrimonio Netto
        combinando la distribuzione log-normale del portafoglio titoli
        con il bootstrapping non parametrico dei risparmi mensili storici.
        """
        with self.analytics_repo.session() as db:
            # Estrazione dei saldi patrimoniali attuali certificati
            max_row = db.fetch_one("SELECT MAX(anno) AS max_anno FROM saldi_patrimonio_annuali")
            cur_year = max_row["max_anno"] if max_row else None
            rows_saldi = db.fetch_all(
                """
                SELECT sezione, SUM(importo) AS totale
                FROM saldi_patrimonio_annuali
                WHERE anno = ?
                GROUP BY sezione
                """,
                (cur_year,),
            )
            saldi_dict = {r["sezione"]: float(r["totale"]) for r in rows_saldi}

        liquidita = saldi_dict.get("disponibilita_liquide", 6500.0)
        finanziario = saldi_dict.get("immobilizzazioni_finanziarie", 12400.0)
        materiale = saldi_dict.get("immobilizzazioni_materiali", 3950.0)
        patrimonio_iniziale = liquidita + finanziario + materiale

        quota_investita = (
            (finanziario / patrimonio_iniziale) if patrimonio_iniziale > 0 else 0.50
        )

        # Estrazione flussi di risparmio mensile reale per il bootstrapping
        df_monthly = self.get_monthly_cash_flows(df_tx)
        flussi_risparmio = (
            df_monthly["risparmio_primario"].values
            if not df_monthly.empty
            else np.array([150.0])
        )

        rng = np.random.default_rng(random_seed)

        # Conversione geometrica del rendimento annuo atteso e scaling sqrt(12) della volatilità sotto ipotesi i.i.d.
        mu_m = (1.0 + expected_annual_return) ** (1 / 12) - 1.0
        sigma_m = annual_volatility / np.sqrt(12)

        paths = np.zeros((horizon_months + 1, n_simulations))
        paths[0, :] = patrimonio_iniziale

        # Bootstrap non parametrico sui flussi di risparmio reali per preservarne asimmetria ed episodi straordinari
        boot_savings = rng.choice(
            flussi_risparmio, size=(horizon_months, n_simulations), replace=True
        )

        market_returns = rng.normal(
            mu_m, sigma_m, size=(horizon_months, n_simulations)
        )

        # Mantiene costante il peso investito ipotizzando ribilanciamento continuo e rendimento nullo sulla cassa liquida
        for t in range(1, horizon_months + 1):
            prev_nw = paths[t - 1, :]
            invested_part = prev_nw * quota_investita * (1.0 + market_returns[t - 1, :])
            cash_part = prev_nw * (1.0 - quota_investita)
            paths[t, :] = invested_part + cash_part + boot_savings[t - 1, :]

        # Calcolo dei percentili della distribuzione a ogni mese futuro
        timeline = list(range(horizon_months + 1))
        p10 = np.percentile(paths, 10, axis=1)
        p25 = np.percentile(paths, 25, axis=1)
        p50 = np.percentile(paths, 50, axis=1)
        p75 = np.percentile(paths, 75, axis=1)
        p90 = np.percentile(paths, 90, axis=1)

        df_fan = pd.DataFrame(
            {
                "mese_futuro": timeline,
                "p10": p10,
                "p25": p25,
                "p50": p50,
                "p75": p75,
                "p90": p90,
            }
        )

        def make_kpi(target_m: int) -> Dict[str, float]:
            m_idx = min(target_m, horizon_months)
            return {
                "mediana": float(p50[m_idx]),
                "p10": float(p10[m_idx]),
                "p90": float(p90[m_idx]),
                "prob_crescita": float(
                    np.mean(paths[m_idx, :] >= patrimonio_iniziale) * 100.0
                ),
            }

        return MonteCarloMetrics(
            patrimonio_iniziale=patrimonio_iniziale,
            liquidita=liquidita,
            finanziario=finanziario,
            materiale=materiale,
            quota_investita=quota_investita,
            n_simulations=n_simulations,
            horizon_months=horizon_months,
            df_fan_chart=df_fan,
            kpi_1y=make_kpi(12),
            kpi_3y=make_kpi(36),
            kpi_5y=make_kpi(60),
        )

    def audit_portfolio_quant(self) -> PortfolioAuditMetrics:
        """
        Esegue l'audit quantitativo dell'asset allocation del portafoglio titoli reale
        calcolando pesi, indice HHI, numero effettivo di posizioni e sovrapposizioni.
        """
        with self.analytics_repo.session() as db:
            df = db.read_dataframe(
                """
                SELECT s.ticker, s.nome, s.isin, s.asset_class,
                       v.quote_possedute, v.pmc, v.prezzo_attuale, v.valore_mercato,
                       v.plusvalenza_euro, v.total_return_pct
                FROM v_portafoglio_sintesi v
                JOIN strumenti_finanziari s ON v.strumento_id = s.id
                WHERE v.quote_possedute > 0
                ORDER BY v.valore_mercato DESC;
                """
            )

        if df.empty:
            return PortfolioAuditMetrics(
                total_valore_mercato=0.0,
                hhi=0.0,
                n_eff=0.0,
                top3_concentration_pct=0.0,
                df_holdings=pd.DataFrame(),
                overlap_warnings=[],
            )

        tot_val = float(df["valore_mercato"].sum())
        df["peso"] = df["valore_mercato"] / tot_val
        df["peso_pct"] = df["peso"] * 100.0

        pesi = df["peso"].values
        hhi = float(np.sum(pesi ** 2))
        n_eff = float(1.0 / hhi) if hhi > 0 else 0.0

        top3_pct = float(df.head(3)["peso_pct"].sum())

        warnings = []
        structured_w = []

        if hhi > 0.18:
            msg = f"Concentrazione elevata: HHI pari a {hhi:.4f} ({hhi*10000:.0f} pt). I primi 3 asset coprono il {top3_pct:.1f}% del portafoglio."
            warnings.append(msg)
            structured_w.append(
                PortfolioAuditWarning(
                    id="concentration",
                    titolo="Concentrazione Elevata",
                    severita="ALTA",
                    badge_colore="#ef4444",
                    metrica_evidenza=f"HHI {hhi*10000:.0f} pt | Top 3: {top3_pct:.1f}%",
                    descrizione=(
                        f"Il portafoglio presenta una concentrazione severa sui 3 asset dominanti "
                        f"(HYS, EIMI e WITS che coprono oltre l'84% del valore complessivo). "
                        f"Il numero effettivo di asset indipendenti è pari a sole {n_eff:.2f} posizioni."
                    ),
                    impatto_operativo="Ribilanciare progressivamente i flussi verso il nucleo globale SWDA e il decorrelatore XIFE.",
                )
            )

        if "WITS" in df["ticker"].values and "SWDA" in df["ticker"].values:
            msg = "Overlap tecnologico: WITS sovraespone il portafoglio ai titoli Big Tech USA già presenti nel nucleo core di SWDA."
            warnings.append(msg)
            structured_w.append(
                PortfolioAuditWarning(
                    id="tech_overlap",
                    titolo="Overlap Tecnologico Big Tech",
                    severita="MEDIA",
                    badge_colore="#f59e0b",
                    metrica_evidenza="WITS + SWDA Factor Overlap",
                    descrizione=(
                        "WITS replica specificamente il settore Information Technology USA, "
                        "sovrapponendosi ai medesimi giganti tecnologici che già costituiscono oltre "
                        "il 25% dell'indice MSCI World (SWDA), amplificando il beta settoriale."
                    ),
                    impatto_operativo="Evitare ulteriori acquisti su WITS e concentrare la componente azionaria sul paniere diversificato SWDA.",
                )
            )

        if "HYS" in df["ticker"].values:
            msg = "Rischio di correlazione asimmetrica: HYS è un fondo High Yield la cui duration breve non protegge in scenari di credit crunch o allargamento degli spread."
            warnings.append(msg)
            structured_w.append(
                PortfolioAuditWarning(
                    id="credit_risk",
                    titolo="Rischio di Credito & Spread HY",
                    severita="ATTENZIONE",
                    badge_colore="#3b82f6",
                    metrica_evidenza="HYS: 30,2% del Portafoglio",
                    descrizione=(
                        "HYS offre cedole elevate con bassa duration, ma comporta esposizione a debito corporate "
                        "sub-investment grade. In scenari di recessione o credit crunch gli spread si allargano provocando "
                        "perdite di capitale che non beneficiano del classico flight-to-safety dei governativi."
                    ),
                    impatto_operativo="Mantenere la quota senza incrementi, impiegando le cedole per l'accumulo sul comparto azionario globale.",
                )
            )

        return PortfolioAuditMetrics(
            total_valore_mercato=tot_val,
            hhi=hhi,
            n_eff=n_eff,
            top3_concentration_pct=top3_pct,
            df_holdings=df,
            overlap_warnings=warnings,
            structured_warnings=structured_w,
        )

    @staticmethod
    def classify_instrument_factor(ticker: str, nome: str = "", asset_class: str = "") -> str:
        """
        Classifica dinamicamente uno strumento nel fattore macro dominante
        a partire da ticker, denominazione estesa e asset_class.
        """
        t = str(ticker or "").strip().upper()
        n = str(nome or "").strip().lower()
        ac = str(asset_class or "").strip().lower()

        if t in {"WITS"} or any(k in n for k in ["information technology", "tech", "nasdaq", "semiconductor", "software", "artificial intelligence", "ai "]):
            return "tech_ai"
        if t in {"EIMI"} or any(k in n for k in ["emerging", "emergent", "asia", "china", "latam"]):
            return "emerging"
        if t in {"XIFE"} or any(k in n for k in ["infrastructure", "infrastrutt", "utility", "utilities", "grid", "water", "energy transition"]):
            return "infra_utility"
        if t in {"WHCS"} or any(k in n for k in ["health", "sanit", "pharma", "biotech", "consumer staples"]):
            return "healthcare_defensive"
        if t in {"HYS"} or any(k in n for k in ["high yield", "sub-investment", "fallen angel"]):
            return "high_yield_credit"
        if "crypto" in ac or any(k in n for k in ["bitcoin", "ethereum", "crypto", "solana"]):
            return "crypto"
        if "materie" in ac or any(k in n for k in ["gold", "oro", "silver", "commodity", "commodities", "materie prime"]):
            return "commodities"
        if "obbligazion" in ac or any(k in n for k in ["bond", "treasury", "govt", "government", "btp", "bund", "obbligaz", "aggregate"]):
            return "gov_bond_ig"
        return "global_equity"

    def fetch_portfolio_volatility_multipliers(self, df_holdings: pd.DataFrame) -> Dict[str, float]:
        """
        Stima un moltiplicatore di volatilita realizzata su finestra 1Y (base 15% annuo)
        tramite endpoint Yahoo Finance, con fallback deterministico 1.0x offline.
        """
        if df_holdings.empty:
            return {}
        import numpy as _np
        import requests

        multipliers: Dict[str, float] = {}
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        baseline_vol = 0.15

        for _, row in df_holdings.iterrows():
            t = str(row["ticker"]).strip().upper()
            candidates = [t] if "." in t or "-" in t else [f"{t}.MI", f"{t}.DE", t]
            vol_mult = 1.0
            for sym in candidates:
                try:
                    resp = session.get(
                        f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1wk",
                        timeout=2.0,
                    )
                    if resp.status_code != 200:
                        continue
                    res = resp.json().get("chart", {}).get("result") or []
                    if not res:
                        continue
                    closes = res[0].get("indicators", {}).get("quote", [{}])[0].get("close") or []
                    clean_closes = [float(c) for c in closes if c is not None and c > 0]
                    if len(clean_closes) >= 12:
                        rets = _np.diff(_np.log(clean_closes))
                        ann_vol = float(_np.std(rets, ddof=1) * _np.sqrt(52.0))
                        if ann_vol > 0:
                            vol_mult = float(_np.clip(ann_vol / baseline_vol, 0.65, 1.50))
                        break
                except Exception:
                    continue
            multipliers[t] = round(vol_mult, 3)
        return multipliers

    def fetch_macro_regime_signals(self) -> Dict[str, Any]:
        """
        Recupera i segnali macro osservabili su finestra 6M (VIX, tassi 10Y/3M, petrolio,
        spread proxy HY vs Treasury, momentum Nasdaq) per stimare le probabilita di regime.
        """
        import requests

        signals: Dict[str, Any] = {
            "vix": 18.0,
            "yield_10y": 4.0,
            "yield_10y_chg_6m_bps": 0.0,
            "curve_10y_3m_bps": 25.0,
            "oil_chg_6m_pct": 0.0,
            "hy_spread_stress_pct": 0.0,
            "ndx_mom_6m_pct": 5.0,
            "source": "offline_neutral",
        }
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})

        def _fetch_series(sym: str) -> List[float]:
            try:
                resp = session.get(
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=6mo&interval=1wk",
                    timeout=2.0,
                )
                if resp.status_code != 200:
                    return []
                res = resp.json().get("chart", {}).get("result") or []
                if not res:
                    return []
                closes = res[0].get("indicators", {}).get("quote", [{}])[0].get("close") or []
                return [float(c) for c in closes if c is not None]
            except Exception:
                return []

        hits = 0
        vix_s = _fetch_series("^VIX")
        if len(vix_s) >= 2:
            signals["vix"] = round(vix_s[-1], 2)
            hits += 1

        tnx_s = _fetch_series("^TNX")
        if len(tnx_s) >= 2:
            signals["yield_10y"] = round(tnx_s[-1], 2)
            signals["yield_10y_chg_6m_bps"] = round((tnx_s[-1] - tnx_s[0]) * 100.0, 1)
            hits += 1

        irx_s = _fetch_series("^IRX")
        if len(irx_s) >= 1 and len(tnx_s) >= 1:
            signals["curve_10y_3m_bps"] = round((tnx_s[-1] - irx_s[-1]) * 100.0, 1)
            hits += 1

        oil_s = _fetch_series("CL=F")
        if len(oil_s) >= 2 and oil_s[0] > 0:
            signals["oil_chg_6m_pct"] = round((oil_s[-1] / oil_s[0] - 1.0) * 100.0, 2)
            hits += 1

        hyg_s = _fetch_series("HYG")
        ief_s = _fetch_series("IEF")
        if len(hyg_s) >= 2 and len(ief_s) >= 2 and hyg_s[0] > 0 and ief_s[0] > 0:
            hyg_ret = (hyg_s[-1] / hyg_s[0] - 1.0) * 100.0
            ief_ret = (ief_s[-1] / ief_s[0] - 1.0) * 100.0
            signals["hy_spread_stress_pct"] = round(ief_ret - hyg_ret, 2)
            hits += 1

        ndx_s = _fetch_series("^NDX")
        if len(ndx_s) >= 2 and ndx_s[0] > 0:
            signals["ndx_mom_6m_pct"] = round((ndx_s[-1] / ndx_s[0] - 1.0) * 100.0, 2)
            hits += 1

        if hits >= 2:
            signals["source"] = "live_yahoo"
        return signals

    @staticmethod
    def compute_dynamic_scenario_probabilities(signals: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
        """
        Calcola la distribuzione di probabilita normalizzata (somma 100%) sugli 8 scenari
        a partire dai segnali di regime osservati, con spiegazione trasparente dei driver.
        """
        s = signals or {}
        vix = float(s.get("vix", 18.0))
        y10_chg = float(s.get("yield_10y_chg_6m_bps", 0.0))
        curve = float(s.get("curve_10y_3m_bps", 25.0))
        oil_chg = float(s.get("oil_chg_6m_pct", 0.0))
        hy_stress = float(s.get("hy_spread_stress_pct", 0.0))
        ndx_mom = float(s.get("ndx_mom_6m_pct", 5.0))

        # Logit scores calibrati sui segnali osservabili di mercato
        scores = {
            "soft_landing": 1.15 - 0.05 * max(0.0, vix - 18.0) + 0.004 * min(100.0, max(-100.0, curve)) - 0.008 * abs(y10_chg),
            "ai_productivity_boom": 0.85 + 0.03 * min(25.0, max(-15.0, ndx_mom)) - 0.04 * max(0.0, vix - 20.0),
            "infra_supercycle": 0.65 + 0.015 * min(30.0, max(-20.0, oil_chg)),
            "ai_bubble_burst": -0.35 + 0.05 * max(0.0, vix - 20.0) + 0.04 * max(0.0, -ndx_mom),
            "global_recession": -0.45 + 0.06 * max(0.0, vix - 21.0) + 0.012 * max(0.0, -curve) + 0.08 * max(0.0, hy_stress),
            "stagflation": -0.30 + 0.03 * max(0.0, oil_chg) + 0.008 * max(0.0, y10_chg),
            "monetary_tightening": -1.10 + 0.018 * max(0.0, y10_chg - 15.0) + 0.02 * max(0.0, oil_chg - 10.0),
            "credit_crunch": -0.95 + 0.14 * max(0.0, hy_stress) + 0.04 * max(0.0, vix - 22.0),
        }

        # Softmax con clipping [-4, 4] sui logit dei segnali macro: adatta le probabilità al regime evitando pesi degeneri 0% o 100%
        exps = {k: float(np.exp(np.clip(v, -4.0, 4.0))) for k, v in scores.items()}
        tot_exp = sum(exps.values()) or 1.0
        probs = {k: (v / tot_exp) * 100.0 for k, v in exps.items()}

        reasons = {
            "soft_landing": f"VIX a {vix:.1f}, curva 10Y-3M a {curve:+.0f} bps e variazione 10Y 6M a {y10_chg:+.0f} bps.",
            "ai_productivity_boom": f"Momentum Nasdaq 6M a {ndx_mom:+.1f}% con VIX a {vix:.1f}.",
            "infra_supercycle": f"Trend energia/materie prime (WTI 6M {oil_chg:+.1f}%) e ciclo CapEx infrastrutturale.",
            "ai_bubble_burst": f"Sensibile a inversioni tech (Nasdaq 6M {ndx_mom:+.1f}%) e volatilità implicita (VIX {vix:.1f}).",
            "global_recession": f"Guidato da pendenza curva ({curve:+.0f} bps), VIX ({vix:.1f}) e stress credito ({hy_stress:+.1f}%).",
            "stagflation": f"Guidato da pressione energetica (WTI 6M {oil_chg:+.1f}%) e rialzo rendimenti ({y10_chg:+.0f} bps).",
            "monetary_tightening": f"Probabilità bassa se i tassi 10Y sono stabili/calanti (6M {y10_chg:+.0f} bps, WTI {oil_chg:+.1f}%).",
            "credit_crunch": f"Guidato dal differenziale HYG vs IEF 6M ({hy_stress:+.1f}%) e VIX ({vix:.1f}).",
        }

        out: Dict[str, Dict[str, Any]] = {}
        for k, p in probs.items():
            p_round = round(p, 1)
            band = "Alta" if p_round >= 18.0 else ("Moderata" if p_round >= 9.0 else "Bassa")
            out[k] = {
                "prob_pct": p_round,
                "prob_label": f"{p_round:.1f}% ({band})",
                "motivazione": reasons[k],
            }
        return out

    def macro_stress_test_portfolio(
        self,
        audit: Optional[PortfolioAuditMetrics] = None,
        vol_multipliers: Optional[Dict[str, float]] = None,
        regime_signals: Optional[Dict[str, Any]] = None,
    ) -> MacroStressTestMetrics:
        """
        Esegue la simulazione quantitativa del portafoglio titoli su scenari macroeconomici
        mappando dinamicamente ogni strumento per fattore/asset class e scalando per volatilita realizzata.
        """
        audit = audit if audit is not None else self.audit_portfolio_quant()
        df = audit.df_holdings
        tot_val = audit.total_valore_mercato

        if df.empty or tot_val == 0.0:
            return MacroStressTestMetrics(
                df_results=pd.DataFrame(),
                worst_scenario_name="Nessun dato",
                worst_scenario_loss_pct=0.0,
                worst_scenario_loss_euro=0.0,
            )

        scenarios_definitions = [
            # Scenari di espansione e favorevoli (upside)
            {
                "id": "ai_productivity_boom",
                "nome": "Boom Produttività AI & Margini Tech in Espansione",
                "regime": "Favorevole (Espansione)",
                "dinamica": (
                    "L'adozione enterprise di massa dei modelli di intelligenza artificiale nei processi aziendali globali "
                    "converte i massicci investimenti infrastrutturali (CapEx) in ricavi ricorrenti ad altissima marginalità "
                    "per gli hyperscaler e per l'intera filiera hardware, innescando una crescita degli utili oltre il 25%."
                ),
                "trigger": (
                    "Revisione al rialzo delle guidance trimestrali da parte dei leader Big Tech (Microsoft, Alphabet, Nvidia), "
                    "elevati tassi di conversione commerciale nel software aziendale e accelerazione degli ordini datacenter "
                    "supportata da un chiaro ritorno sul capitale investito (ROIC > WACC)."
                ),
                "prob_pct": 30.0,
                "prob_label": "30% (Alta plausibilità)",
                "canale": (
                    "Rally corale concentrato sul settore Information Technology (WITS decolla con un +28,0%), forte trascinamento "
                    "sull'azionario globale capital-weighted (SWDA +15,0%) e sui giganti della fonderia asiatica dei semiconduttori (EIMI +14,0%). "
                    "Rivalutazione solida delle utility infrastrutturali (XIFE +6,0%) e costante flusso cedolare del debito High Yield (HYS +3,0%)."
                ),
                "shocks": {
                    "WITS": 0.280, "SWDA": 0.150, "EIMI": 0.140,
                    "XIFE": 0.060, "WHCS": 0.040, "HYS": 0.030,
                },
                "factor_shocks": {
                    "tech_ai": 0.280, "global_equity": 0.150, "emerging": 0.140,
                    "infra_utility": 0.060, "healthcare_defensive": 0.040, "high_yield_credit": 0.030,
                    "gov_bond_ig": 0.010, "commodities": 0.040, "crypto": 0.350,
                },
                "asset_piu_colpito": "WITS (+28,0%) [Trainante]",
                "asset_piu_resiliente": "HYS (+3,0%) e WHCS (+4,0%) [Difensivi]",
            },
            {
                "id": "soft_landing",
                "nome": "Soft Landing Globale & Taglio Tassi Coordinato",
                "regime": "Favorevole (Espansione)",
                "dinamica": (
                    "Atterraggio morbido sincronizzato delle economie avanzate: disinflazione costante verso l'obiettivo del 2% "
                    "delle banche centrali in assenza di recessione, con avvio di un ciclo espansivo di allentamento monetario coordinato (FED e BCE)."
                ),
                "trigger": (
                    "Rientro controllato degli indici di inflazione core nei servizi sotto il 2,2%, tenuta del mercato del lavoro "
                    "e annunci di riduzioni coordinate dei tassi d'interesse guida pari ad almeno 75-100 bps nell'orizzonte di 12 mesi."
                ),
                "prob_pct": 35.0,
                "prob_label": "35% (Plausibilità molto alta)",
                "canale": (
                    "Allentamento generalizzato delle condizioni creditizie con espansione multipli. Forte sovraperformance dei mercati emergenti "
                    "sensibili alla liquidità globale (EIMI +16,0%), rivalutazione dell'equity mondiale (SWDA +12,0%), rally delle infrastrutture "
                    "capital-intensive (XIFE +12,0%) e forte contrazione degli spread sul debito High Yield (HYS +8,0%)."
                ),
                "shocks": {
                    "EIMI": 0.160, "SWDA": 0.120, "XIFE": 0.120,
                    "WITS": 0.100, "HYS": 0.080, "WHCS": 0.050,
                },
                "factor_shocks": {
                    "emerging": 0.160, "global_equity": 0.120, "infra_utility": 0.120,
                    "tech_ai": 0.100, "high_yield_credit": 0.080, "healthcare_defensive": 0.050,
                    "gov_bond_ig": 0.060, "commodities": 0.050, "crypto": 0.200,
                },
                "asset_piu_colpito": "EIMI (+16,0%) e XIFE (+12,0%) [Trainanti]",
                "asset_piu_resiliente": "WHCS (+5,0%) [Difensivo]",
            },
            {
                "id": "infra_supercycle",
                "nome": "Superciclo Infrastrutture Fisiche & Transizione Energetica",
                "regime": "Favorevole (Espansione)",
                "dinamica": (
                    "La convergenza tra l'enorme domanda energetica dei data center di calcolo AI e i programmi pubblici di potenziamento "
                    "delle reti elettriche e idriche innesca un superciclo di spesa in conto capitale su infrastrutture fisiche strategiche."
                ),
                "trigger": (
                    "Sottoscrizione di contratti di fornitura energetica pluriennali garantiti a tariffa regolata tra multinazionali tecnologiche "
                    "e gestori di rete infrastrutturale, con sblocco di ingenti sussidi statali per l'ammodernamento delle reti."
                ),
                "prob_pct": 25.0,
                "prob_label": "25% (Alta plausibilità)",
                "canale": (
                    "Forte rally del comparto infrastrutture globali (XIFE sovraperforma con un +22,0%), domanda sostenuta di connettività hardware "
                    "e server specializzati (WITS +12,0%), trascinamento dell'azionario globale (SWDA +9,0%) e stabilità della sanità (WHCS +7,0%)."
                ),
                "shocks": {
                    "XIFE": 0.220, "WITS": 0.120, "SWDA": 0.090,
                    "WHCS": 0.070, "EIMI": 0.060, "HYS": 0.040,
                },
                "factor_shocks": {
                    "infra_utility": 0.220, "tech_ai": 0.120, "global_equity": 0.090,
                    "healthcare_defensive": 0.070, "emerging": 0.060, "high_yield_credit": 0.040,
                    "gov_bond_ig": 0.015, "commodities": 0.140, "crypto": 0.080,
                },
                "asset_piu_colpito": "XIFE (+22,0%) [Trainante]",
                "asset_piu_resiliente": "HYS (+4,0%) [Difensivo]",
            },

            # Scenari avversi e stress test (downside)
            {
                "id": "ai_bubble_burst",
                "nome": "Collasso Settore AI & Sgonfiamento Bolla Tech",
                "regime": "Avverso (Stress Test)",
                "dinamica": (
                    "Disallineamento critico tra il volume vertiginoso degli investimenti infrastrutturali (oltre 200 miliardi di dollari annui di CapEx) "
                    "e l'effettiva monetizzazione commerciale dei servizi AI generativi. Il mercato constata che il ritorno sul capitale (ROIC) "
                    "è inferiore al costo del capitale (WACC), innescando una severa compressione dei multipli di borsa (P/E ed EV/Sales) oggi al 95° percentile storico."
                ),
                "trigger": (
                    "Revisione al ribasso delle guidance di fatturato da parte dei principali hyperscaler (Microsoft, Alphabet, Amazon), cancellazione "
                    "o posticipo massiccio degli ordini di GPU per eccesso di capacità computazionale non monetizzata e crisi di liquidità per startup AI non quotate."
                ),
                "prob_pct": 25.0,
                "prob_label": "25% (Alta plausibilità)",
                "canale": (
                    "Sell-off concentrato sull'indice Information Technology (WITS subisce un drawdown del -38,0%), contagio sull'azionario globale "
                    "capital-weighted (SWDA -18,0% per via del forte peso dei Magnifici 7) e sulla fonderia asiatica (EIMI -14,0%). Elevata tenuta "
                    "protettiva delle infrastrutture fisiche (XIFE -4,0%), della sanità difensiva (WHCS -5,0%) e del debito corporate breve (HYS -3,0%)."
                ),
                "shocks": {
                    "WITS": -0.380, "SWDA": -0.180, "EIMI": -0.140,
                    "WHCS": -0.050, "XIFE": -0.040, "HYS": -0.030,
                },
                "factor_shocks": {
                    "tech_ai": -0.380, "global_equity": -0.180, "emerging": -0.140,
                    "healthcare_defensive": -0.050, "infra_utility": -0.040, "high_yield_credit": -0.030,
                    "gov_bond_ig": 0.030, "commodities": -0.020, "crypto": -0.450,
                },
                "asset_piu_colpito": "WITS (-38,0%)",
                "asset_piu_resiliente": "HYS (-3,0%) e XIFE (-4,0%)",
            },
            {
                "id": "global_recession",
                "nome": "Recessione Globale / Panic Selling (-30% Equity)",
                "regime": "Avverso (Stress Test)",
                "dinamica": (
                    "Contrazione sincronizzata dell'attività economica e della domanda finale nelle principali macro-regioni (USA, Eurozona, Cina) "
                    "per oltre due trimestri consecutivi, con crollo degli utili aziendali oltre il -25% e massiccio deleveraging degli investitori istituzionali."
                ),
                "trigger": (
                    "Forte contrazione della fiducia delle imprese, drastico aumento del tasso di disoccupazione e rapido inasprimento "
                    "degli standard di concessione del credito bancario globale."
                ),
                "prob_pct": 15.0,
                "prob_label": "15% (Plausibilità moderata)",
                "canale": (
                    "Discesa generalizzata delle asset class azionarie con flight-to-safety verso la liquidità pura. "
                    "Pressione violenta sui mercati emergenti esportatori (EIMI -35,0%) e sul comparto tech ciclico (WITS -32,0%). "
                    "Tenuta difensiva parziale di sanità (WHCS -15,0%) e credito a breve (HYS -10,0%)."
                ),
                "shocks": {
                    "EIMI": -0.350, "WITS": -0.320, "SWDA": -0.280,
                    "XIFE": -0.180, "WHCS": -0.150, "HYS": -0.100,
                },
                "factor_shocks": {
                    "emerging": -0.350, "tech_ai": -0.320, "global_equity": -0.280,
                    "infra_utility": -0.180, "healthcare_defensive": -0.150, "high_yield_credit": -0.100,
                    "gov_bond_ig": 0.040, "commodities": -0.120, "crypto": -0.500,
                },
                "asset_piu_colpito": "EIMI (-35,0%) e WITS (-32,0%)",
                "asset_piu_resiliente": "HYS (-10,0%) e WHCS (-15,0%)",
            },
            {
                "id": "stagflation",
                "nome": "Stagflazione (Crescita 0, Inflazione > 4%)",
                "regime": "Avverso (Stress Test)",
                "dinamica": (
                    "Coesistenza anomala di stagnazione della crescita economica e inflazione persistente dell'offerta, alimentata da shock energetici "
                    "e frizioni geopolitiche sulle catene logistiche internazionali che impediscono l'allentamento monetario."
                ),
                "trigger": (
                    "Impennata repentina del petrolio oltre i 110-120 $/barile e nuovi dazi commerciali incrociati che mantengono i tassi alti "
                    "in presenza di crescita economica nulla."
                ),
                "prob_pct": 20.0,
                "prob_label": "20% (Plausibilità significativa)",
                "canale": (
                    "Margini erosi per il manifatturiero e per le aziende tech sensibili ai consumi (WITS -18,0%); sovraperformance delle infrastrutture "
                    "globali (XIFE +2,0%) grazie alla natura regolata dei pedaggi e delle tariffe con indicizzazione automatica all'inflazione."
                ),
                "shocks": {
                    "WITS": -0.180, "EIMI": -0.140, "SWDA": -0.100,
                    "WHCS": -0.060, "HYS": -0.040, "XIFE": 0.020,
                },
                "factor_shocks": {
                    "tech_ai": -0.180, "emerging": -0.140, "global_equity": -0.100,
                    "healthcare_defensive": -0.060, "high_yield_credit": -0.040, "infra_utility": 0.020,
                    "gov_bond_ig": -0.060, "commodities": 0.150, "crypto": -0.220,
                },
                "asset_piu_colpito": "WITS (-18,0%)",
                "asset_piu_resiliente": "XIFE (+2,0%)",
            },
            {
                "id": "monetary_tightening",
                "nome": "Stretta Monetaria Aggressiva (+150 bps)",
                "regime": "Avverso (Stress Test)",
                "dinamica": (
                    "Rigidità strutturale dell'inflazione salariale che costringe le banche centrali a un nuovo ciclo di rialzi inattesi dei tassi di riferimento."
                ),
                "trigger": (
                    "Surriscaldamento dei salari orari e ritorno dell'inflazione core sopra il 3,5%, con annunci falco delle banche centrali."
                ),
                "prob_pct": 15.0,
                "prob_label": "15% (Plausibilità moderata)",
                "canale": (
                    "Incremento del tasso privo di rischio con pesante svalutazione del valore attuale dei flussi futuri per i titoli growth (WITS -15,0%). "
                    "Pressione contenuta su SWDA (-8,0%), XIFE (-5,0%) e HYS (-5,0%)."
                ),
                "shocks": {
                    "WITS": -0.150, "EIMI": -0.120, "SWDA": -0.080,
                    "XIFE": -0.050, "HYS": -0.050, "WHCS": -0.040,
                },
                "factor_shocks": {
                    "tech_ai": -0.150, "emerging": -0.120, "global_equity": -0.080,
                    "infra_utility": -0.050, "high_yield_credit": -0.050, "healthcare_defensive": -0.040,
                    "gov_bond_ig": -0.090, "commodities": -0.060, "crypto": -0.250,
                },
                "asset_piu_colpito": "WITS (-15,0%)",
                "asset_piu_resiliente": "WHCS (-4,0%) e HYS (-5,0%)",
            },
            {
                "id": "credit_crunch",
                "nome": "Credit Crunch (Spread High Yield +300 bps)",
                "regime": "Avverso (Stress Test)",
                "dinamica": (
                    "Fuga repentina dal rischio di credito nel mercato corporate con forte allargamento degli spread di rendimento sulle emissioni sub-investment grade."
                ),
                "trigger": (
                    "Crisi di rifinanziamento per aziende con debito a leva elevata, fallimento inatteso di un grande emittente corporate e contagio sul private credit."
                ),
                "prob_pct": 10.0,
                "prob_label": "10% (Plausibilità bassa)",
                "canale": (
                    "Correzione marcata delle quotazioni obbligazionarie High Yield (HYS arretra del -8,0%) e deflussi dagli emergenti (EIMI -12,0%). "
                    "Eccellente tenuta difensiva della sanità (WHCS -3,0%) e delle infrastrutture fisiche essenziali (XIFE -6,0%)."
                ),
                "shocks": {
                    "EIMI": -0.120, "WITS": -0.100, "HYS": -0.080,
                    "SWDA": -0.070, "XIFE": -0.060, "WHCS": -0.030,
                },
                "factor_shocks": {
                    "emerging": -0.120, "tech_ai": -0.100, "high_yield_credit": -0.080,
                    "global_equity": -0.070, "infra_utility": -0.060, "healthcare_defensive": -0.030,
                    "gov_bond_ig": 0.025, "commodities": -0.040, "crypto": -0.280,
                },
                "asset_piu_colpito": "EIMI (-12,0%) e HYS (-8,0%)",
                "asset_piu_resiliente": "WHCS (-3,0%)",
            },
        ]

        results = []
        details_list = []
        vol_map = vol_multipliers or {}
        eff_signals = regime_signals if regime_signals is not None else {"source": "offline_neutral"}
        dyn_probs = self.compute_dynamic_scenario_probabilities(eff_signals)
        expected_return_euro = 0.0

        for s_def in scenarios_definitions:
            scen_id = str(s_def["id"])
            scen_name = str(s_def["nome"])
            scen_regime = str(s_def["regime"])
            scen_trigger = str(s_def["trigger"])
            scen_dinamica = str(s_def["dinamica"])
            scen_shocks: Dict[str, float] = s_def["shocks"]  # type: ignore[assignment]
            factor_shocks: Dict[str, float] = s_def["factor_shocks"]  # type: ignore[assignment]
            prob_info = dyn_probs.get(scen_id, {"prob_pct": s_def["prob_pct"], "prob_label": s_def["prob_label"], "motivazione": ""})
            prob_pct = float(prob_info["prob_pct"])
            prob_label = str(prob_info["prob_label"])
            prob_reason = str(prob_info["motivazione"])

            loss_euro = 0.0
            dettagli_str = []
            calc_items = []
            effective_shocks: Dict[str, float] = {}

            for _, row in df.iterrows():
                t = str(row["ticker"]).strip().upper()
                factor = self.classify_instrument_factor(
                    t,
                    nome=str(row.get("nome", "")),
                    asset_class=str(row.get("asset_class", "")),
                )
                base_shock = scen_shocks[t] if t in scen_shocks else factor_shocks.get(factor, -0.05)
                mult = float(vol_map.get(t, 1.0))
                s_val = max(-0.90, min(0.90, base_shock * mult))
                effective_shocks[t] = s_val

                v = float(row["valore_mercato"])
                delta_eur = v * s_val
                v_post = v + delta_eur
                loss_euro += delta_eur
                dettagli_str.append(f"{t}: {s_val*100:+.1f}% ({delta_eur:+,.2f} €)")
                calc_items.append({
                    "ticker": t,
                    "nome": row["nome"],
                    "fattore": factor,
                    "valore_pre": v,
                    "shock_pct": s_val * 100.0,
                    "delta_euro": delta_eur,
                    "valore_post": v_post,
                })

            is_upside = "Favorevole" in scen_regime
            sorted_by_shock = sorted(calc_items, key=lambda x: x["shock_pct"], reverse=is_upside)
            if sorted_by_shock:
                top_item = sorted_by_shock[0]
                def_item = sorted_by_shock[-1]
                dyn_hit = (
                    f"{top_item['ticker']} ({top_item['shock_pct']:+.1f}%) [Trainante]"
                    if is_upside
                    else f"{top_item['ticker']} ({top_item['shock_pct']:+.1f}%)"
                )
                dyn_res = (
                    f"{def_item['ticker']} ({def_item['shock_pct']:+.1f}%) [Difensivo]"
                    if is_upside
                    else f"{def_item['ticker']} ({def_item['shock_pct']:+.1f}%)"
                )
            else:
                dyn_hit = str(s_def["asset_piu_colpito"])
                dyn_res = str(s_def["asset_piu_resiliente"])

            top_contributors = sorted(calc_items, key=lambda x: abs(x["delta_euro"]), reverse=True)[:3]
            dyn_canale = "Trasmissione sul portafoglio attuale: " + ", ".join(
                f"{c['ticker']} ({c['shock_pct']:+.1f}%, {c['delta_euro']:+,.0f} €)" for c in top_contributors
            )

            pct_loss = (loss_euro / tot_val * 100.0) if tot_val > 0 else 0.0
            weighted_eur = loss_euro * (prob_pct / 100.0)
            expected_return_euro += weighted_eur

            results.append({
                "scenario": scen_name,
                "scenario_id": scen_id,
                "regime": s_def["regime"],
                "probabilita_pct": prob_pct,
                "probabilita_label": prob_label,
                "motivazione_probabilita": prob_reason,
                "impatto_pct": pct_loss,
                "impatto_euro": loss_euro,
                "impatto_atteso_euro": weighted_eur,
                "asset_piu_colpito": dyn_hit,
                "asset_piu_resiliente": dyn_res,
                "dettagli": ", ".join(dettagli_str),
            })

            details_list.append(
                MacroScenarioDetail(
                    scenario_id=scen_id,
                    nome=scen_name,
                    descrizione_trigger=scen_trigger,
                    probabilita_condizionata_pct=prob_pct,
                    probabilita_label=prob_label,
                    canale_trasmissione=dyn_canale,
                    asset_piu_colpito=dyn_hit,
                    asset_piu_resiliente=dyn_res,
                    impatto_pct=pct_loss,
                    impatto_euro=loss_euro,
                    shocks_per_asset=effective_shocks,
                    dettaglio_calcolo=calc_items,
                    regime=scen_regime,
                    dinamica_macro=scen_dinamica,
                    motivazione_probabilita=prob_reason,
                    expected_impact_euro=weighted_eur,
                )
            )

        df_res = pd.DataFrame(results).sort_values(by="impatto_euro", ascending=True)
        worst_row = df_res.iloc[0]
        best_row = df_res.sort_values(by="impatto_euro", ascending=False).iloc[0]
        expected_return_pct = (expected_return_euro / tot_val * 100.0) if tot_val > 0 else 0.0

        return MacroStressTestMetrics(
            df_results=df_res,
            worst_scenario_name=str(worst_row["scenario"]),
            worst_scenario_loss_pct=float(worst_row["impatto_pct"]),
            worst_scenario_loss_euro=float(worst_row["impatto_euro"]),
            best_scenario_name=str(best_row["scenario"]),
            best_scenario_gain_pct=float(best_row["impatto_pct"]),
            best_scenario_gain_euro=float(best_row["impatto_euro"]),
            expected_return_pct=expected_return_pct,
            expected_return_euro=expected_return_euro,
            regime_signals=eff_signals,
            scenarios_detail=details_list,
        )
    def fineco_pac_rebalancing_plan(
        self,
        monthly_pac: float = 300.0,
        target_weights: Optional[Dict[str, float]] = None,
        allow_sales: bool = False,
        strategy_name: str = "Personalizzata",
    ) -> FinecoPacRebalancingMetrics:
        """
        Determina il piano di ribilanciamento personalizzato per il portafoglio.
        Permette all'utente di definire i pesi target o scegliere strategie preimpostate.
        In modalita cash-flow (default), alloca il budget mensile sui soli asset sottopesati
        proporzionalmente al deficit stimato, eliminando vendite forzate e tax drag del 26%.
        """
        audit = self.audit_portfolio_quant()
        df = audit.df_holdings.copy()

        if df.empty:
            return FinecoPacRebalancingMetrics(
                df_rebalance=pd.DataFrame(),
                tax_drag_risparmiato=0.0,
                commissioni_vendita_risparmiate=0.0,
                target_equity_core_pct=40.0,
                budget_pac_mensile=monthly_pac,
                strategia_nome=strategy_name,
            )

        tot_val = audit.total_valore_mercato

        # Pesi target di default se non specificati dall'utente
        if target_weights is None or len(target_weights) == 0:
            target_pesi = {
                "SWDA": 0.40,
                "WITS": 0.15,
                "WHCS": 0.10,
                "EIMI": 0.15,
                "XIFE": 0.10,
                "HYS": 0.10,
            }
        else:
            # Normalizzazione pesi target a somma 1.0 se necessario
            tot_w = sum(target_weights.values())
            if tot_w > 0:
                target_pesi = {k: v / tot_w for k, v in target_weights.items()}
            else:
                target_pesi = target_weights.copy()

        # Stima fiscale italiana: evitare vendite dirette preserva il 26% sulle plusvalenze latenti e le commissioni d'uscita
        plusvalenze_tot = float(df[df["plusvalenza_euro"] > 0]["plusvalenza_euro"].sum())
        tax_drag_evitato = plusvalenze_tot * 0.26
        commissioni_evitate = len(df[df["peso_pct"] > 15.0]) * 2.95

        # Calcolo deficit in euro per ciascun asset rispetto al target
        deficits = {}
        for _, row in df.iterrows():
            t = row["ticker"]
            cur_val = float(row["valore_mercato"])
            tgt_pct = target_pesi.get(t, 0.10)
            tgt_val = tot_val * tgt_pct
            gap_eur = tgt_val - cur_val
            if gap_eur > 0:
                deficits[t] = gap_eur

        tot_deficit = sum(deficits.values())
        top_deficit_t = max(deficits, key=lambda k: deficits[k]) if deficits else "Nessuno"
        top_deficit_e = deficits.get(top_deficit_t, 0.0)

        mesi_pareggio = int(np.ceil(tot_deficit / monthly_pac)) if (tot_deficit > 0 and monthly_pac > 0) else 0

        rebal_rows = []
        for _, row in df.iterrows():
            t = row["ticker"]
            cur_pct = float(row["peso_pct"])
            tgt_pct = target_pesi.get(t, 0.10) * 100.0
            delta_pct = tgt_pct - cur_pct
            cur_val = float(row["valore_mercato"])
            tgt_val = tot_val * (tgt_pct / 100.0)
            gap_eur = tgt_val - cur_val

            if not allow_sales:
                # Modalita Cash-Flow: solo acquisti sui titoli sottopesati
                if t in deficits and tot_deficit > 0:
                    quota_pac_pct = (deficits[t] / tot_deficit) * 100.0
                    azione = "Accumula (PAC 0 €)"
                else:
                    quota_pac_pct = 0.0
                    azione = "Mantieni (No vendite)"
            else:
                # Modalita con Vendita e Ribilanciamento Totale
                if delta_pct > 0.5:
                    quota_pac_pct = (deficits.get(t, 0.0) / tot_deficit * 100.0) if tot_deficit > 0 else 0.0
                    azione = f"Acquista (+{gap_eur:,.0f} €)"
                elif delta_pct < -0.5:
                    quota_pac_pct = 0.0
                    azione = f"Vendi eccedenza ({gap_eur:,.0f} €)"
                else:
                    quota_pac_pct = 0.0
                    azione = "In linea con target"

            pac_alloc_eur = monthly_pac * (quota_pac_pct / 100.0)

            rebal_rows.append({
                "ticker": t,
                "nome": row["nome"],
                "peso_attuale_pct": cur_pct,
                "peso_target_pct": tgt_pct,
                "delta_pct": delta_pct,
                "azione_consigliata": azione,
                "quota_pac_pct": quota_pac_pct,
                "pac_mensile_euro": pac_alloc_eur,
                "gap_euro": gap_eur,
            })

        df_reb = pd.DataFrame(rebal_rows).sort_values(by="quota_pac_pct", ascending=False)
        target_core = target_pesi.get("SWDA", 0.40) * 100.0

        return FinecoPacRebalancingMetrics(
            df_rebalance=df_reb,
            tax_drag_risparmiato=tax_drag_evitato,
            commissioni_vendita_risparmiate=commissioni_evitate,
            target_equity_core_pct=target_core,
            budget_pac_mensile=monthly_pac,
            strategia_nome=strategy_name,
            mesi_stimati_pareggio=mesi_pareggio,
            totale_deficit_euro=tot_deficit,
            top_deficit_ticker=top_deficit_t,
            top_deficit_euro=top_deficit_e,
        )

    def analyze_liquidity_composition(self, target_year: Optional[int] = None) -> LiquidityAnalysisMetrics:
        """
        Esegue l'audit quantitativo e la classificazione per cluster delle disponibilita liquide,
        calcolando indici di concentrazione (HHI), copertura debiti e pesi per singolo rapporto.
        """
        with self.analytics_repo.session() as db:
            df_saldi = db.read_dataframe(
                """
                SELECT voce, importo, anno
                FROM saldi_patrimonio_annuali
                WHERE sezione = 'disponibilita_liquide'
                ORDER BY anno DESC, importo DESC
                """
            )

            if df_saldi.empty:
                return LiquidityAnalysisMetrics(
                    totale_liquidita=0.0,
                    target_year=target_year or 2026,
                    prev_year=None,
                    df_conti=pd.DataFrame(),
                    df_clusters=pd.DataFrame(),
                    hhi_liquidita=0.0,
                    n_eff_conti=0.0,
                    banca_principale="Nessuna",
                    peso_banca_principale_pct=0.0,
                    totale_bancario=0.0,
                    peso_bancario_pct=0.0,
                    totale_contante=0.0,
                    peso_contante_pct=0.0,
                    totale_carte_fintech=0.0,
                    peso_carte_fintech_pct=0.0,
                    debito_passivo=0.0,
                    liquidita_netta=0.0,
                    copertura_debito_pct=0.0,
                )

            cur_yr = int(target_year) if target_year else int(df_saldi["anno"].max())
            prev_yr = cur_yr - 1 if (cur_yr - 1) in df_saldi["anno"].values else None

            df_curr = df_saldi[df_saldi["anno"] == cur_yr].set_index("voce")["importo"]
            df_prev = (
                df_saldi[df_saldi["anno"] == prev_yr].set_index("voce")["importo"]
                if prev_yr
                else pd.Series(dtype=float)
            )

            df_merged = pd.DataFrame({"importo": df_curr})
            df_merged["importo_prec"] = df_prev
            df_merged["importo_prec"] = df_merged["importo_prec"].fillna(0.0)
            df_merged["delta"] = df_merged["importo"] - df_merged["importo_prec"]

            # Considera tutti i rapporti con saldo attivo corrente o storico
            df_active = df_merged[(df_merged["importo"] > 0) | (df_merged["importo_prec"] > 0)].copy()
            totale = float(df_active["importo"].sum())
            df_active["peso_pct"] = (df_active["importo"] / totale * 100.0) if totale > 0 else 0.0

            def categorize(name: str) -> str:
                n = name.lower()
                if "cassa" in n or "portafoglio" in n:
                    return "Contante Fisico"
                elif "paypal" in n or "prepagata" in n or "carta" in n or "wallet" in n:
                    return "Carte & Moneta Elettronica"
                elif "revolut" in n:
                    return "Fintech & Conto Online"
                elif "buoni" in n:
                    return "Buoni & Voucher"
                else:
                    return "Banca Tradizionale a Vista"

            df_active["cluster"] = [categorize(v) for v in df_active.index]
            df_active = df_active.sort_values(by="importo", ascending=False)

            # HHI = sum(w_i^2): misura la concentrazione effettiva (1/HHI corrisponde al numero equivalente di conti equiponderati)
            pesi_pos = (
                (df_active[df_active["importo"] > 0]["importo"] / totale).values
                if totale > 0
                else np.array([])
            )
            hhi = float(np.sum(pesi_pos**2)) if len(pesi_pos) > 0 else 0.0
            n_eff = float(1.0 / hhi) if hhi > 0 else 0.0

            banca_top = str(df_active.index[0]) if not df_active.empty else "Nessuna"
            peso_top_pct = float(df_active["peso_pct"].iloc[0]) if not df_active.empty else 0.0

            # Aggregazione per cluster di liquidita
            df_cl = (
                df_active.groupby("cluster")["importo"]
                .agg(["sum", "count"])
                .rename(columns={"sum": "totale", "count": "n_rapporti"})
            )
            df_cl["peso_pct"] = (df_cl["totale"] / totale * 100.0) if totale > 0 else 0.0
            df_cl = df_cl.sort_values(by="totale", ascending=False)

            tot_bancario = (
                float(df_cl.loc["Banca Tradizionale a Vista", "totale"])
                if "Banca Tradizionale a Vista" in df_cl.index
                else 0.0
            )
            peso_bancario = (
                float(df_cl.loc["Banca Tradizionale a Vista", "peso_pct"])
                if "Banca Tradizionale a Vista" in df_cl.index
                else 0.0
            )

            tot_contante = (
                float(df_cl.loc["Contante Fisico", "totale"])
                if "Contante Fisico" in df_cl.index
                else 0.0
            )
            peso_contante = (
                float(df_cl.loc["Contante Fisico", "peso_pct"])
                if "Contante Fisico" in df_cl.index
                else 0.0
            )

            tot_carte = 0.0
            for c_name in ["Carte & Moneta Elettronica", "Fintech & Conto Online"]:
                if c_name in df_cl.index:
                    tot_carte += float(df_cl.loc[c_name, "totale"])
            peso_carte = (tot_carte / totale * 100.0) if totale > 0 else 0.0

            # Rilevazione passivita
            row_deb = db.fetch_one(
                """
                SELECT SUM(importo) as tot FROM saldi_patrimonio_annuali
                WHERE anno <= ? AND sezione = 'debiti'
                GROUP BY anno ORDER BY anno DESC LIMIT 1
                """,
                (cur_yr,),
            )
            debito = float(row_deb["tot"]) if row_deb and row_deb["tot"] else 0.0

            liq_netta = totale - debito
            copertura_pct = (totale / debito * 100.0) if debito > 0 else 999.0

            return LiquidityAnalysisMetrics(
                totale_liquidita=totale,
                target_year=cur_yr,
                prev_year=prev_yr,
                df_conti=df_active.reset_index().rename(columns={"index": "voce"}),
                df_clusters=df_cl.reset_index(),
                hhi_liquidita=hhi,
                n_eff_conti=n_eff,
                banca_principale=banca_top,
                peso_banca_principale_pct=peso_top_pct,
                totale_bancario=tot_bancario,
                peso_bancario_pct=peso_bancario,
                totale_contante=tot_contante,
                peso_contante_pct=peso_contante,
                totale_carte_fintech=tot_carte,
                peso_carte_fintech_pct=peso_carte,
                debito_passivo=debito,
                liquidita_netta=liq_netta,
                copertura_debito_pct=copertura_pct,
            )

