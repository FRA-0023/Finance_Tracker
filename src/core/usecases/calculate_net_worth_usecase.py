"""
Caso d'uso per il calcolo del Patrimonio Netto Complessivo (Net Worth).
Fornisce la doppia modalita: Snapshot Attuale (anno piu recente, es. 2025) e Serie Storiche Pluriennali.
Combina liquidita, portafoglio investimenti e partite creditorie attive.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import date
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
            return self._get_latest_year_with_session(db)

    @staticmethod
    def _get_latest_year_with_session(db: IAnalyticsSession) -> str:
        row = db.fetch_one(
            """
            SELECT MAX(anno) AS max_anno FROM (
                SELECT substr(data, 1, 4) AS anno FROM transazioni
                UNION
                SELECT substr(data, 1, 4) AS anno FROM operazioni_investimenti
            )
            """
        )
        return str(row["max_anno"]) if row and row["max_anno"] else str(date.today().year)

    def get_current_snapshot(self, target_year: Optional[str] = None) -> SintesiPatrimonioAttuale:
        with self.analytics_repo.session() as db:
            latest_year = self._get_latest_year_with_session(db)
            anno = target_year or latest_year
            strumenti = self.portfolio_repo.get_portfolio_summary()
            return self._build_snapshot_with_session(
                db=db,
                anno=anno,
                latest_year=latest_year,
                strumenti=strumenti,
            )

    def _build_snapshot_with_session(
        self,
        db: IAnalyticsSession,
        anno: str,
        latest_year: str,
        strumenti: List[Dict[str, Any]],
    ) -> SintesiPatrimonioAttuale:
        fine_anno = f"{anno}-12-31"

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

    @staticmethod
    def _load_monthly_price_lookup(db: IAnalyticsSession) -> Dict[int, Tuple[List[str], List[Decimal]]]:
        lookup: Dict[int, Tuple[List[str], List[Decimal]]] = {}
        try:
            rows = db.fetch_all(
                "SELECT strumento_id, mese, chiusura FROM prezzi_storici_mensili ORDER BY strumento_id ASC, mese ASC"
            )
        except Exception:
            return lookup
        for r in rows:
            sid = int(r["strumento_id"])
            if sid not in lookup:
                lookup[sid] = ([], [])
            lookup[sid][0].append(str(r["mese"]))
            lookup[sid][1].append(Decimal(str(r["chiusura"])))
        return lookup

    @staticmethod
    def _evaluate_holdings_at_month(
        mese: str,
        holdings_qty: Dict[int, Decimal],
        holdings_cost: Dict[int, Decimal],
        price_lookup: Dict[int, Tuple[List[str], List[Decimal]]],
    ) -> Optional[Decimal]:
        total = Decimal("0.00")
        priced_any = False
        for sid, qty in holdings_qty.items():
            if qty <= 0:
                continue
            price_entry = price_lookup.get(sid)
            if price_entry is not None:
                months_list, prices_list = price_entry
                pos = bisect_right(months_list, mese)
                if pos > 0:
                    total += qty * prices_list[pos - 1]
                    priced_any = True
                    continue
            total += holdings_cost.get(sid, Decimal("0.00"))
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if priced_any else None

    def get_historical_series(self) -> Tuple[List[SnapshotPatrimoniale], List[SnapshotPatrimoniale]]:
        with self.analytics_repo.session() as db:
            # 1. Serie Annuale (riusa la sessione aperta e il portafoglio già estratto)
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
            latest_year = str(anni_rows[-1]["anno"]) if anni_rows else "2026"
            strumenti_summary = self.portfolio_repo.get_portfolio_summary()
            annual_series = []
            for r in anni_rows:
                anno = str(r["anno"])
                snap = self._build_snapshot_with_session(
                    db=db,
                    anno=anno,
                    latest_year=latest_year,
                    strumenti=strumenti_summary,
                )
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

            # 2. Serie Mensile Progressiva: precarica serie aggregate in bulk per eliminare N+1 query nel ciclo mensile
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
            mesi_list = [str(r["mese"]) for r in mesi_rows]
            latest_month = mesi_list[-1] if mesi_list else ""

            row_curr_mkt = db.fetch_one("SELECT SUM(valore_mercato) AS tot FROM v_portafoglio_sintesi")
            curr_market_val = Decimal(str(row_curr_mkt["tot"])) if row_curr_mkt and row_curr_mkt["tot"] is not None else None

            liq_rows = db.fetch_all(
                "SELECT substr(data, 1, 7) AS mese, saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data ASC, transazione_id ASC"
            )
            liq_end_of_month: Dict[str, Decimal] = {}
            for lr in liq_rows:
                liq_end_of_month[str(lr["mese"])] = Decimal(str(lr["saldo_progressivo"]))

            tx_inv_by_month = {
                str(r["mese"]): Decimal(str(r["tot"] or 0))
                for r in db.fetch_all(
                    "SELECT substr(data, 1, 7) AS mese, SUM(importo) AS tot FROM transazioni WHERE tipologia = 'investimento' GROUP BY mese"
                )
            }
            cred_by_month = {
                str(r["mese"]): Decimal(str(r["tot"] or 0))
                for r in db.fetch_all(
                    """
                    SELECT substr(data, 1, 7) AS mese,
                           SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END) AS tot
                    FROM transazioni
                    WHERE controparte IS NULL OR controparte != 'Familiare'
                    GROUP BY mese
                    """
                )
            }

            op_deltas_by_month: Dict[str, List[Tuple[int, Decimal, Decimal]]] = defaultdict(list)
            for r in db.fetch_all(
                """
                SELECT strumento_id,
                       substr(data, 1, 7) AS mese,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN quote WHEN tipo_operazione = 'vendita' THEN -quote ELSE 0 END) AS q,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale WHEN tipo_operazione = 'vendita' THEN -totale ELSE 0 END) AS c
                FROM operazioni_investimenti
                GROUP BY strumento_id, mese
                """
            ):
                op_deltas_by_month[str(r["mese"])].append(
                    (int(r["strumento_id"]), Decimal(str(r["q"] or 0)), Decimal(str(r["c"] or 0)))
                )

            mat_by_year: List[Tuple[int, Decimal]] = []
            deb_by_year: List[Tuple[int, Decimal]] = []
            for r in db.fetch_all(
                """
                SELECT anno, sezione, SUM(importo) AS tot
                FROM saldi_patrimonio_annuali
                WHERE sezione IN ('immobilizzazioni_materiali', 'debiti')
                GROUP BY anno, sezione
                ORDER BY anno ASC
                """
            ):
                amt_dec = Decimal(str(r["tot"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if r["tot"] else Decimal("0.00")
                if r["sezione"] == "immobilizzazioni_materiali":
                    mat_by_year.append((int(r["anno"]), amt_dec))
                else:
                    deb_by_year.append((int(r["anno"]), amt_dec))

            def _latest_for_year(series: List[Tuple[int, Decimal]], year_int: int) -> Decimal:
                val = Decimal("0.00")
                for yr, amt in series:
                    if yr <= year_int:
                        val = amt
                    else:
                        break
                return val

            price_lookup = self._load_monthly_price_lookup(db)

            monthly_series = []
            running_liq = Decimal("0.00")
            running_inv_manuale = Decimal("0.00")
            running_cred = Decimal("0.00")
            running_op_cost = Decimal("0.00")
            holdings_qty: Dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
            holdings_cost: Dict[int, Decimal] = defaultdict(lambda: Decimal("0"))

            for mese in mesi_list:
                if mese in liq_end_of_month:
                    running_liq = liq_end_of_month[mese]

                running_inv_manuale += tx_inv_by_month.get(mese, Decimal("0.00"))
                running_cred += cred_by_month.get(mese, Decimal("0.00"))
                cred = running_cred if running_cred >= Decimal("0.00") else Decimal("0.00")

                for sid, q_delta, c_delta in op_deltas_by_month.get(mese, []):
                    holdings_qty[sid] += q_delta
                    holdings_cost[sid] += c_delta
                    running_op_cost += c_delta

                if running_op_cost > 0:
                    if mese == latest_month and curr_market_val is not None and curr_market_val > 0:
                        inv = curr_market_val + running_inv_manuale
                    else:
                        inv_hist = self._evaluate_holdings_at_month(mese, holdings_qty, holdings_cost, price_lookup)
                        inv = (inv_hist if inv_hist is not None else running_op_cost) + running_inv_manuale
                else:
                    inv = running_inv_manuale

                anno_int = int(mese[:4])
                mat_m = _latest_for_year(mat_by_year, anno_int)
                # Il debito di leva pre-PAC nasce a marzo 2025: il filtro impedisce che l'eredità <= anno penalizzi i mesi precedenti
                deb_m = _latest_for_year(deb_by_year, anno_int) if mese >= "2025-03" else Decimal("0.00")

                net_worth = running_liq + inv + mat_m + cred - deb_m
                monthly_series.append(
                    SnapshotPatrimoniale(
                        periodo=mese,
                        liquidita=running_liq,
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
            price_lookup = self._load_monthly_price_lookup(db)
            holdings_qty = {int(h["strumento_id"]): Decimal(str(h["quote"] or 0)) for h in holdings}
            holdings_cost = {int(h["strumento_id"]): Decimal(str(h["costo"] or 0)) for h in holdings}
            return self._evaluate_holdings_at_month(mese, holdings_qty, holdings_cost, price_lookup)
        except Exception:
            return None

    def get_portfolio_monthly_history(self) -> List[Dict[str, Any]]:
        with self.analytics_repo.session() as db:
            op_rows = db.fetch_all(
                """
                SELECT strumento_id,
                       substr(data, 1, 7) AS mese,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale ELSE 0 END) AS acq,
                       SUM(CASE WHEN tipo_operazione = 'dividendo' THEN totale ELSE 0 END) AS div,
                       SUM(CASE WHEN tipo_operazione = 'vendita' THEN totale ELSE 0 END) AS vend,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN quote WHEN tipo_operazione = 'vendita' THEN -quote ELSE 0 END) AS q_delta,
                       SUM(CASE WHEN tipo_operazione = 'acquisto' THEN totale WHEN tipo_operazione = 'vendita' THEN -totale ELSE 0 END) AS c_delta
                FROM operazioni_investimenti
                GROUP BY strumento_id, mese
                ORDER BY mese ASC
                """
            )
            if not op_rows:
                return []

            row_curr_mkt = db.fetch_one("SELECT SUM(valore_mercato) AS tot FROM v_portafoglio_sintesi")
            curr_market_val = Decimal(str(row_curr_mkt["tot"])) if row_curr_mkt and row_curr_mkt["tot"] is not None else None
            price_lookup = self._load_monthly_price_lookup(db)

            by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for r in op_rows:
                by_month[str(r["mese"])].append(r)

            sorted_months = sorted(by_month.keys())
            latest_m = sorted_months[-1]

            history = []
            cap_cum = Decimal("0.00")
            div_cum = Decimal("0.00")
            vend_cum = Decimal("0.00")
            holdings_qty: Dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
            holdings_cost: Dict[int, Decimal] = defaultdict(lambda: Decimal("0"))

            for m in sorted_months:
                acq_mese = Decimal("0.00")
                div_mese = Decimal("0.00")
                for r in by_month[m]:
                    sid = int(r["strumento_id"])
                    acq_mese += Decimal(str(r["acq"] or 0))
                    div_mese += Decimal(str(r["div"] or 0))
                    vend_cum += Decimal(str(r["vend"] or 0))
                    holdings_qty[sid] += Decimal(str(r["q_delta"] or 0))
                    holdings_cost[sid] += Decimal(str(r["c_delta"] or 0))

                cap_cum += acq_mese
                div_cum += div_mese

                valore_hist = self._evaluate_holdings_at_month(m, holdings_qty, holdings_cost, price_lookup)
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
