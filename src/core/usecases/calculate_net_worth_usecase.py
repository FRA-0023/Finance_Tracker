"""
Caso d'uso per il calcolo del Patrimonio Netto Complessivo (Net Worth).
Fornisce la doppia modalita: Snapshot Attuale (anno piu recente, es. 2025) e Serie Storiche Pluriennali.
Combina liquidita, portafoglio investimenti e partite creditorie attive.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Any, Tuple

from src.core.domain.models import SnapshotPatrimoniale, SintesiPatrimonioAttuale
from src.core.ports.analytics_repository import IAnalyticsReadPort, IAnalyticsSession
from src.core.ports.portfolio_repository import IPortfolioRepository


class CalculateNetWorthUseCase:
    def __init__(self, analytics_repo: IAnalyticsReadPort, portfolio_repo: IPortfolioRepository):
        self.analytics_repo = analytics_repo
        self.portfolio_repo = portfolio_repo

    def get_latest_year(self) -> str:
        with self.analytics_repo.session() as db:
            row = db.fetch_one(
                """
                SELECT MAX(anno) AS max_anno FROM (
                    SELECT substr(data, 1, 4) AS anno FROM transazioni
                    UNION
                    SELECT substr(data, 1, 4) AS anno FROM operazioni_investimenti
                )
                """
            )
            return str(row["max_anno"]) if row and row["max_anno"] else "2026"

    def get_current_snapshot(self, target_year: Optional[str] = None) -> SintesiPatrimonioAttuale:
        anno = target_year or self.get_latest_year()
        fine_anno = f"{anno}-12-31"

        with self.analytics_repo.session() as db:
            # Privilegia i saldi di chiusura censiti manualmente in Stato Patrimoniale rispetto alla curva transazionale,
            # assorbendo aggiustamenti o giroconti storici pregressi
            row_snap_liq = db.fetch_one(
                """
                SELECT SUM(importo) AS tot_liq
                FROM saldi_patrimonio_annuali
                WHERE anno = ? AND sezione = 'disponibilita_liquide'
                """,
                (anno,),
            )

            if row_snap_liq and row_snap_liq["tot_liq"] is not None and row_snap_liq["tot_liq"] > 0:
                liquidita = Decimal(str(row_snap_liq["tot_liq"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            else:
                row_liq = db.fetch_one(
                    """
                    SELECT saldo_progressivo 
                    FROM v_andamento_patrimoniale 
                    WHERE data <= ? 
                    ORDER BY data DESC, transazione_id DESC 
                    LIMIT 1
                    """,
                    (fine_anno,),
                )
                liquidita = Decimal(str(row_liq["saldo_progressivo"])) if row_liq else Decimal("0.00")

            # Gli acquisti manuali pre-broker vanno sommati ai movimenti di operazioni_investimenti per coprire l'intero storico
            row_tx_inv = db.fetch_one(
                "SELECT SUM(importo) AS tot FROM transazioni WHERE tipologia = 'investimento' AND data <= ?",
                (fine_anno,),
            )
            inv_manuale_costo = Decimal(str(row_tx_inv["tot"])) if row_tx_inv and row_tx_inv["tot"] is not None else Decimal("0.00")

            rows_op = db.fetch_one("SELECT COUNT(*) AS cnt FROM operazioni_investimenti WHERE data <= ?", (fine_anno,))
            has_detailed_ops = rows_op and rows_op["cnt"] > 0

            inv_costo = Decimal("0.00")
            inv_mercato = Decimal("0.00")
            plusvalenza_inv = Decimal("0.00")
            rendimento_inv = Decimal("0.00")
            dividendi_tot = Decimal("0.00")
            total_return_inv = Decimal("0.00")
            total_return_inv_pct = Decimal("0.00")

            latest_year = anno if target_year is None else self.get_latest_year()
            if has_detailed_ops:
                row_inv = db.fetch_one(
                    """
                    SELECT SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale WHEN tipo_operazione = 'vendita' THEN -totale ELSE 0 END) AS tot
                    FROM operazioni_investimenti
                    WHERE data <= ?
                    """,
                    (fine_anno,),
                )
                inv_costo_broker = Decimal(str(row_inv["tot"])) if row_inv and row_inv["tot"] is not None else Decimal("0.00")
                inv_costo = inv_costo_broker

                # Esercizio attivo valutato a prezzo live; esercizi chiusi ricostruiti con le chiusure storiche mensili (o al costo)
                if str(anno) >= str(latest_year):
                    row_view = db.fetch_one(
                        """
                        SELECT 
                            SUM(capitale_investito_netto) AS tot_costo,
                            SUM(valore_mercato) AS tot_mercato,
                            SUM(plusvalenza_euro) AS tot_plusvalenza,
                            SUM(totale_dividendi) AS tot_dividendi,
                            SUM(total_return_euro) AS tot_total_return
                        FROM v_portafoglio_sintesi
                        WHERE quote_possedute > 0
                        """
                    )

                    if row_view and row_view["tot_mercato"] is not None and row_view["tot_mercato"] > 0:
                        inv_costo = Decimal(str(row_view["tot_costo"] or inv_costo_broker))
                        inv_mercato_broker = Decimal(str(row_view["tot_mercato"]))
                        inv_mercato = inv_mercato_broker
                        plusvalenza_inv = Decimal(str(row_view["tot_plusvalenza"] or 0.0))
                        dividendi_tot = Decimal(str(row_view["tot_dividendi"] or 0.0))
                        total_return_inv = Decimal(str(row_view["tot_total_return"] or 0.0))
                        if inv_costo > 0:
                            rendimento_inv = ((inv_mercato - inv_costo) / inv_costo * Decimal("100.0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            total_return_inv_pct = (total_return_inv / inv_costo * Decimal("100.0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        investimenti = inv_mercato
                    else:
                        inv_mercato = inv_costo
                        investimenti = inv_costo
                else:
                    row_div = db.fetch_one(
                        "SELECT SUM(totale) AS tot FROM operazioni_investimenti WHERE tipo_operazione = 'dividendo' AND data <= ?",
                        (fine_anno,),
                    )
                    dividendi_tot = Decimal(str(row_div["tot"])) if row_div and row_div["tot"] is not None else Decimal("0.00")
                    inv_hist = self._market_value_at_month(db, f"{anno}-12", fine_anno)
                    inv_mercato_broker = inv_hist if inv_hist is not None else inv_costo_broker
                    inv_mercato = inv_mercato_broker
                    investimenti = inv_mercato
                    total_return_inv = (inv_mercato - inv_costo) + dividendi_tot
                    plusvalenza_inv = inv_mercato - inv_costo
                    if inv_costo > 0:
                        total_return_inv_pct = (total_return_inv / inv_costo * Decimal("100.0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            else:
                inv_costo = inv_manuale_costo
                inv_mercato = inv_costo
                investimenti = inv_costo

            # 3. Investimenti materiali (beni fisici da Stato Patrimoniale)
            row_snap_mat = db.fetch_one(
                """
                SELECT SUM(importo) AS tot_mat
                FROM saldi_patrimonio_annuali
                WHERE anno = ? AND sezione = 'immobilizzazioni_materiali'
                """,
                (anno,),
            )

            if row_snap_mat and row_snap_mat["tot_mat"] is not None and row_snap_mat["tot_mat"] > 0:
                investimenti_materiali = Decimal(str(row_snap_mat["tot_mat"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            else:
                row_mat_fallback = db.fetch_one(
                    """
                    SELECT SUM(importo) AS tot_mat
                    FROM saldi_patrimonio_annuali
                    WHERE anno <= ? AND sezione = 'immobilizzazioni_materiali'
                    GROUP BY anno
                    ORDER BY anno DESC
                    LIMIT 1
                    """,
                    (anno,),
                )
                investimenti_materiali = Decimal(str(row_mat_fallback["tot_mat"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if row_mat_fallback and row_mat_fallback["tot_mat"] else Decimal("0.00")

            # Esclude i movimenti familiari: rappresentano trasferimenti interni al nucleo anziche crediti esigibili verso terzi
            row_cred = db.fetch_one(
                """
                SELECT SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END) AS netto_crediti
                FROM transazioni
                WHERE data <= ? AND (controparte IS NULL OR controparte != 'Familiare')
                """,
                (fine_anno,),
            )
            crediti_attivi = Decimal(str(row_cred["netto_crediti"])) if row_cred and row_cred["netto_crediti"] is not None else Decimal("0.00")
            # Limita a zero per evitare che rimborsi superiori ai crediti tracciati (es. crediti pre-ledger) riducano il patrimonio netto
            if crediti_attivi < Decimal("0.00"):
                crediti_attivi = Decimal("0.00")

            # In assenza di rilevazione nell'anno target, eredita l'ultimo censimento noto di beni materiali e debiti
            row_deb = db.fetch_one(
                """
                SELECT SUM(importo) AS tot_deb
                FROM saldi_patrimonio_annuali
                WHERE anno <= ? AND sezione = 'debiti'
                GROUP BY anno
                ORDER BY anno DESC
                LIMIT 1
                """,
                (anno,),
            )
            debiti_passivi = Decimal(str(row_deb["tot_deb"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if row_deb and row_deb["tot_deb"] else Decimal("0.00")

            patrimonio_netto = liquidita + investimenti + investimenti_materiali + crediti_attivi - debiti_passivi

            # Evita divisione per zero su esercizi iniziali o patrimoni nulli/negativi
            denom = patrimonio_netto if patrimonio_netto > 0 else Decimal("1.00")
            inc_liq = (liquidita / denom * Decimal("100.0")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            inc_inv = (investimenti / denom * Decimal("100.0")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            inc_mat = (investimenti_materiali / denom * Decimal("100.0")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            inc_cred = (crediti_attivi / denom * Decimal("100.0")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

            strumenti = self.portfolio_repo.get_portfolio_summary()

            return SintesiPatrimonioAttuale(
                anno_riferimento=anno,
                liquidita_attuale=liquidita,
                investimenti_totali=investimenti,
                investimenti_materiali=investimenti_materiali,
                crediti_attivi_residui=crediti_attivi,
                debiti_passivi_residui=debiti_passivi,
                patrimonio_netto_totale=patrimonio_netto,
                incidenza_liquidita_pct=inc_liq,
                incidenza_investimenti_pct=inc_inv,
                incidenza_materiali_pct=inc_mat,
                incidenza_crediti_pct=inc_cred,
                strumenti_in_portafoglio=strumenti,
                investimenti_costo=inv_costo,
                investimenti_valore_mercato=inv_mercato,
                plusvalenza_investimenti=plusvalenza_inv,
                rendimento_investimenti_pct=rendimento_inv,
                dividendi_totali=dividendi_tot,
                total_return_investimenti=total_return_inv,
                total_return_investimenti_pct=total_return_inv_pct,
            )

    def get_historical_series(self) -> Tuple[List[SnapshotPatrimoniale], List[SnapshotPatrimoniale]]:
        with self.analytics_repo.session() as db:
            # 1. Serie Annuale
            anni_rows = db.fetch_all(
                """
                SELECT DISTINCT anno FROM (
                    SELECT substr(data, 1, 4) AS anno FROM transazioni
                    UNION
                    SELECT substr(data, 1, 4) AS anno FROM operazioni_investimenti
                )
                ORDER BY anno ASC
                """
            )
            annual_series = []
            for r in anni_rows:
                anno = str(r["anno"])
                snap = self.get_current_snapshot(target_year=anno)
                annual_series.append(
                    SnapshotPatrimoniale(
                        periodo=anno,
                        liquidita=snap.liquidita_attuale,
                        investimenti=snap.investimenti_totali,
                        investimenti_materiali=snap.investimenti_materiali,
                        crediti_attivi=snap.crediti_attivi_residui,
                        debiti_passivi=snap.debiti_passivi_residui,
                        patrimonio_netto=snap.patrimonio_netto_totale,
                    )
                )

            # 2. Serie Mensile Progressiva
            mesi_rows = db.fetch_all(
                """
                SELECT DISTINCT mese FROM (
                    SELECT substr(data, 1, 7) AS mese FROM transazioni
                    UNION
                    SELECT substr(data, 1, 7) AS mese FROM operazioni_investimenti
                )
                ORDER BY mese ASC
                """
            )

            row_last_m = db.fetch_one(
                """
                SELECT MAX(mese) AS max_m FROM (
                    SELECT substr(data, 1, 7) AS mese FROM transazioni
                    UNION
                    SELECT substr(data, 1, 7) AS mese FROM operazioni_investimenti
                )
                """
            )
            latest_month = str(row_last_m["max_m"]) if row_last_m and row_last_m["max_m"] else ""

            row_curr_mkt = db.fetch_one("SELECT SUM(valore_mercato) AS tot FROM v_portafoglio_sintesi")
            curr_market_val = Decimal(str(row_curr_mkt["tot"])) if row_curr_mkt and row_curr_mkt["tot"] is not None else None

            monthly_series = []
            for r in mesi_rows:
                mese = str(r["mese"])
                fine_mese = f"{mese}-31"

                # Liquidita al termine del mese
                row_liq = db.fetch_one(
                    "SELECT saldo_progressivo FROM v_andamento_patrimoniale WHERE data <= ? ORDER BY data DESC, transazione_id DESC LIMIT 1",
                    (fine_mese,),
                )
                liq = Decimal(str(row_liq["saldo_progressivo"])) if row_liq else Decimal("0.00")

                # Investimenti cumulati al termine del mese (broker + manuali)
                row_tx_inv = db.fetch_one(
                    "SELECT SUM(importo) AS tot FROM transazioni WHERE tipologia = 'investimento' AND data <= ?",
                    (fine_mese,),
                )
                inv_manuale_m = Decimal(str(row_tx_inv["tot"])) if row_tx_inv and row_tx_inv["tot"] is not None else Decimal("0.00")

                row_op_inv = db.fetch_one(
                    """
                    SELECT SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale WHEN tipo_operazione = 'vendita' THEN -totale ELSE 0 END) AS tot
                    FROM operazioni_investimenti WHERE data <= ?
                    """,
                    (fine_mese,),
                )

                if row_op_inv and row_op_inv["tot"] is not None and row_op_inv["tot"] > 0:
                    inv_costo_mese = Decimal(str(row_op_inv["tot"]))
                    if mese == latest_month and curr_market_val is not None and curr_market_val > 0:
                        inv = curr_market_val + inv_manuale_m
                    else:
                        inv_hist = self._market_value_at_month(db, mese, fine_mese)
                        inv = (inv_hist if inv_hist is not None else inv_costo_mese) + inv_manuale_m
                else:
                    inv = inv_manuale_m

                # Beni materiali censiti nello Stato Patrimoniale per l'anno di riferimento
                anno_m = mese[:4]
                row_mat_m = db.fetch_one(
                    """
                    SELECT SUM(importo) AS tot_mat
                    FROM saldi_patrimonio_annuali
                    WHERE anno <= ? AND sezione = 'immobilizzazioni_materiali'
                    GROUP BY anno
                    ORDER BY anno DESC
                    LIMIT 1
                    """,
                    (anno_m,),
                )
                mat_m = Decimal(str(row_mat_m["tot_mat"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if row_mat_m and row_mat_m["tot_mat"] else Decimal("0.00")

                # Crediti cumulati al termine del mese (escluse partite familiari)
                row_cred = db.fetch_one(
                    """
                    SELECT SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END) AS tot
                    FROM transazioni WHERE data <= ? AND (controparte IS NULL OR controparte != 'Familiare')
                    """,
                    (fine_mese,),
                )
                cred = Decimal(str(row_cred["tot"])) if row_cred and row_cred["tot"] is not None else Decimal("0.00")
                if cred < Decimal("0.00"):
                    cred = Decimal("0.00")

                # Il debito di leva pre-PAC nasce a marzo 2025: il filtro impedisce che l'eredità <= anno penalizzi i mesi precedenti
                if mese >= "2025-03":
                    row_deb_m = db.fetch_one(
                        """
                        SELECT SUM(importo) AS tot_deb
                        FROM saldi_patrimonio_annuali
                        WHERE anno <= ? AND sezione = 'debiti'
                        GROUP BY anno
                        ORDER BY anno DESC
                        LIMIT 1
                        """,
                        (anno_m,),
                    )
                    deb_m = Decimal(str(row_deb_m["tot_deb"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if row_deb_m and row_deb_m["tot_deb"] else Decimal("0.00")
                else:
                    deb_m = Decimal("0.00")

                net_worth = liq + inv + mat_m + cred - deb_m
                monthly_series.append(
                    SnapshotPatrimoniale(
                        periodo=mese,
                        liquidita=liq,
                        investimenti=inv,
                        investimenti_materiali=mat_m,
                        crediti_attivi=cred,
                        debiti_passivi=deb_m,
                        patrimonio_netto=net_worth,
                    )
                )

            return annual_series, monthly_series

    def _market_value_at_month(self, db: IAnalyticsSession, mese: str, fine_mese: str) -> Optional[Decimal]:
        """
        Valorizza il portafoglio a fine mese: quote detenute per strumento moltiplicate per l'ultima
        chiusura mensile disponibile fino a quel mese. Senza storico prezzi restituisce None
        e il chiamante ripiega sul capitale versato.
        """
        try:
            holdings = db.fetch_all(
                """
                SELECT strumento_id,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN quote WHEN tipo_operazione = 'vendita' THEN -quote ELSE 0 END) AS quote,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale WHEN tipo_operazione = 'vendita' THEN -totale ELSE 0 END) AS costo
                FROM operazioni_investimenti
                WHERE data <= ?
                GROUP BY strumento_id
                """,
                (fine_mese,),
            )
            total = Decimal("0.00")
            priced_any = False
            for h in holdings:
                qty = Decimal(str(h["quote"] or 0))
                if qty <= 0:
                    continue
                row_p = db.fetch_one(
                    "SELECT chiusura FROM prezzi_storici_mensili WHERE strumento_id = ? AND mese <= ? ORDER BY mese DESC LIMIT 1",
                    (h["strumento_id"], mese),
                )
                if row_p:
                    total += qty * Decimal(str(row_p["chiusura"]))
                    priced_any = True
                else:
                    total += Decimal(str(h["costo"] or 0))
            return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if priced_any else None
        except Exception:
            return None

    def get_portfolio_monthly_history(self) -> List[Dict[str, Any]]:
        with self.analytics_repo.session() as db:
            mesi_rows = db.fetch_all(
                "SELECT DISTINCT substr(data, 1, 7) AS mese FROM operazioni_investimenti ORDER BY mese ASC"
            )
            if not mesi_rows:
                return []

            row_curr_mkt = db.fetch_one("SELECT SUM(valore_mercato) AS tot FROM v_portafoglio_sintesi")
            curr_market_val = Decimal(str(row_curr_mkt["tot"])) if row_curr_mkt and row_curr_mkt["tot"] is not None else None
            latest_m = str(mesi_rows[-1]["mese"])

            history = []
            for r in mesi_rows:
                m = str(r["mese"])
                fine_m = f"{m}-31"

                row_acq = db.fetch_one(
                    "SELECT SUM(totale) AS tot FROM operazioni_investimenti WHERE tipo_operazione = 'acquisto' AND substr(data, 1, 7) = ?",
                    (m,),
                )
                acq_mese = Decimal(str(row_acq["tot"])) if row_acq and row_acq["tot"] is not None else Decimal("0.00")

                row_div = db.fetch_one(
                    "SELECT SUM(totale) AS tot FROM operazioni_investimenti WHERE tipo_operazione = 'dividendo' AND substr(data, 1, 7) = ?",
                    (m,),
                )
                div_mese = Decimal(str(row_div["tot"])) if row_div and row_div["tot"] is not None else Decimal("0.00")

                row_cum = db.fetch_one(
                    """
                    SELECT SUM(totale) AS tot
                    FROM operazioni_investimenti
                    WHERE tipo_operazione = 'acquisto' AND data <= ?
                    """,
                    (fine_m,),
                )
                cap_cum = Decimal(str(row_cum["tot"])) if row_cum and row_cum["tot"] is not None else Decimal("0.00")

                row_div_cum = db.fetch_one(
                    "SELECT SUM(totale) AS tot FROM operazioni_investimenti WHERE tipo_operazione = 'dividendo' AND data <= ?",
                    (fine_m,),
                )
                div_cum = Decimal(str(row_div_cum["tot"])) if row_div_cum and row_div_cum["tot"] is not None else Decimal("0.00")

                row_vend_cum = db.fetch_one(
                    """
                    SELECT SUM(totale) AS tot
                    FROM operazioni_investimenti
                    WHERE tipo_operazione = 'vendita' AND data <= ?
                    """,
                    (fine_m,),
                )
                vend_cum = Decimal(str(row_vend_cum["tot"])) if row_vend_cum and row_vend_cum["tot"] is not None else Decimal("0.00")

                valore_hist = self._market_value_at_month(db, m, fine_m)
                if m == latest_m and curr_market_val is not None and curr_market_val > 0:
                    valore_port = curr_market_val + vend_cum
                elif valore_hist is not None:
                    valore_port = valore_hist + vend_cum
                else:
                    valore_port = cap_cum

                history.append({
                    "mese": m,
                    "acquisti_mese": acq_mese,
                    "dividendi_mese": div_mese,
                    "capitale_cumulato": cap_cum,
                    "dividendi_cumulati": div_cum,
                    "valore_portafoglio": valore_port,
                })
            return history
