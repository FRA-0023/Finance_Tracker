"""
Use case per l'ingestione automatica del tracciato Fineco Conto Corrente (movements_*.xlsx).
Estrae in un unico passaggio compravendite titoli/valute, dividendi netti (con ritenuta),
transazioni ordinarie di conto e saldo liquidita finale.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from db import get_connection
from src.core.domain.models import OperazioneInvestimento, TipoOperazioneInvestimento
from src.core.ports.patrimonio_repository import IPatrimonioRepository, SaldoPatrimonialeRecord
from src.core.ports.portfolio_repository import IPortfolioRepository
from src.core.usecases.ingest_broker.file_reader import extract_fineco_movements_from_excel
from src.core.usecases.ingest_broker.instrument_catalog import detect_asset_class
from src.core.usecases.ingest_broker.value_parsing import parse_date, parse_decimal

_FINECO_INSTRUMENT_ALIASES: Dict[str, str] = {
    "ISH WLD HLTH USD": "WHCS",
    "XTR GBL USD-1C-ACC": "XIFE",
    "ISHS CR WD USD-AC": "SWDA",
    "ISHS MSCI EM USD-AC": "EIMI",
    "ISH INFO TECH-USD": "WITS",
    "LIF B EUR STHYB DD": "HYS",
}


@dataclass
class FinecoMovementsResult:
    righe_totali: int = 0
    operazioni_titoli_inserite: int = 0
    dividendi_netti_inseriti: int = 0
    transazioni_conto_inserite: int = 0
    duplicati_scartati: int = 0
    saldo_liquidita_aggiornato: Optional[Decimal] = None
    errori: List[str] = field(default_factory=list)


class IngestFinecoMovementsUseCase:
    def __init__(
        self,
        portfolio_repo: IPortfolioRepository,
        patrimonio_repo: Optional[IPatrimonioRepository] = None,
        market_price_adapter: Optional[Any] = None,
        db_path: Optional[Path] = None,
    ):
        self.portfolio_repo = portfolio_repo
        self.patrimonio_repo = patrimonio_repo
        self.market_price_adapter = market_price_adapter
        self.db_path = db_path or getattr(portfolio_repo, "db_path", None)

    @staticmethod
    def _extract_dividend_instrument(desc_full: str) -> str:
        """Estrae il nome strumento da diciture come 'Div.su 24,000 LIF B EUR STHYB DD'."""
        m = re.search(r"(?:Div\.su|Rit\.div\.su)\s+[\d\.,]+\s+(.+)", desc_full, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        return desc_full.strip()

    @staticmethod
    def _extract_trade_parts(desc_full: str) -> Tuple[str, Optional[Decimal]]:
        """Estrae nome strumento e quantita da 'Compravendita Titoli <NOME> Qta/Val.nom. <QTA>'."""
        m_qty = re.search(r"Qta/Val\.nom\.\s*([\d\.,]+)", desc_full, re.IGNORECASE)
        qty = parse_decimal(m_qty.group(1)) if m_qty else None
        cleaned = re.sub(r"^Compravendita\s+Titoli\s+", "", desc_full, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*Qta/Val\.nom\..*$", "", cleaned, flags=re.IGNORECASE).strip(" -")
        return cleaned, qty

    @staticmethod
    def _extract_fx_parts(desc: str, desc_full: str) -> Tuple[Optional[str], Optional[Decimal]]:
        """Riconosce eventuali operazioni in valuta estera (es. 'Cambio USD 1.000,00')."""
        text = f"{desc} {desc_full}".upper()
        if not any(kw in text for kw in ("CAMBIO", "VALUTA", "FOREX", "DIVISA")):
            return None, None
        m_ccy = re.search(r"\b(USD|GBP|CHF|JPY|AUD|CAD|NZD|SEK|NOK|DKK|PLN|CNY|HKD|SGD)\b", text)
        if not m_ccy:
            return None, None
        ccy = m_ccy.group(1)
        m_qty = re.search(r"(?:QTA|IMPORTO|NOM\.?|ACQUISTO|VENDITA)?\s*[:=]?\s*([\d\.]+,\d+|\d+(?:\.\d+)?)\s*" + ccy, text)
        if not m_qty:
            m_qty = re.search(ccy + r"\s*([\d\.]+,\d+|\d+(?:\.\d+)?)", text)
        qty = parse_decimal(m_qty.group(1)) if m_qty else None
        return ccy, qty

    def _load_active_instruments(self) -> List[Tuple[int, str, str]]:
        if not self.db_path:
            return []
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute("SELECT id, ticker, nome FROM strumenti_finanziari WHERE attivo = 1").fetchall()
            return [(int(r["id"]), (r["ticker"] or "").upper(), (r["nome"] or "").upper()) for r in rows]
        finally:
            conn.close()

    def _resolve_instrument_id(
        self,
        raw_label: str,
        asset_class_hint: str = "ETF",
        instrument_cache: Optional[List[Tuple[int, str, str]]] = None,
    ) -> int:
        norm = re.sub(r"\s+", " ", raw_label.strip().upper()).rstrip("-")
        if norm in _FINECO_INSTRUMENT_ALIASES:
            alias_ticker = _FINECO_INSTRUMENT_ALIASES[norm]
            s_id = self.portfolio_repo.get_or_create_instrument(
                ticker=alias_ticker,
                nome=raw_label.strip(),
                asset_class=detect_asset_class(alias_ticker, raw_label, explicit_class=asset_class_hint),
            )
            if instrument_cache is not None and not any(cached_id == s_id for cached_id, _, _ in instrument_cache):
                instrument_cache.append((s_id, alias_ticker.upper(), raw_label.strip().upper()))
            return s_id

        # Cerca corrispondenza su ticker o nome parziale gia presente in catalogo per evitare duplicati
        catalog = instrument_cache if instrument_cache is not None else self._load_active_instruments()
        for cached_id, t_up, n_up in catalog:
            if norm == t_up or norm in n_up or (len(n_up) >= 4 and n_up in norm):
                return cached_id

        # Costruisce un ticker compatto deterministico se lo strumento non esiste ancora
        clean_ticker = re.sub(r"[^A-Z0-9]", "", norm)[:12] or "ASSET"
        detected_class = detect_asset_class(clean_ticker, raw_label, explicit_class=asset_class_hint)
        s_id = self.portfolio_repo.get_or_create_instrument(
            ticker=clean_ticker,
            nome=raw_label.strip(),
            asset_class=detected_class,
        )
        if instrument_cache is not None:
            instrument_cache.append((s_id, clean_ticker.upper(), raw_label.strip().upper()))
        return s_id

    def _resolve_account_and_category(self, conto_numero: Optional[str]) -> Tuple[int, int]:
        conn = get_connection(self.db_path)
        try:
            row_acc = conn.execute(
                "SELECT id FROM conti WHERE attivo = 1 AND (LOWER(nome) LIKE '%fineco%' OR LOWER(istituto) LIKE '%fineco%') ORDER BY id LIMIT 1"
            ).fetchone()
            if not row_acc:
                row_acc = conn.execute("SELECT id FROM conti WHERE attivo = 1 ORDER BY id LIMIT 1").fetchone()
            if not row_acc:
                cur = conn.execute(
                    "INSERT INTO conti (nome, istituto, valuta, saldo_iniziale, attivo) VALUES (?, ?, 'EUR', 0.0, 1)",
                    (f"Fineco {conto_numero}" if conto_numero else "Fineco", "FinecoBank"),
                )
                conn.commit()
                conto_id = int(cur.lastrowid or 0)
            else:
                conto_id = int(row_acc["id"])

            row_cat = conn.execute(
                """
                SELECT id FROM categorie
                WHERE attiva = 1 AND (
                    LOWER(nome) LIKE '%banc%' OR LOWER(nome) LIKE '%commiss%' OR LOWER(nome) LIKE '%finanz%' OR LOWER(nome) LIKE '%altro%'
                )
                ORDER BY id LIMIT 1
                """
            ).fetchone()
            if not row_cat:
                row_cat = conn.execute("SELECT id FROM categorie WHERE attiva = 1 ORDER BY id LIMIT 1").fetchone()
            if not row_cat:
                cur_cat = conn.execute(
                    "INSERT INTO categorie (nome, macrocategoria, attiva) VALUES ('Spese Bancarie', 'Spese Ordinarie', 1)"
                )
                conn.commit()
                cat_id = int(cur_cat.lastrowid or 0)
            else:
                cat_id = int(row_cat["id"])

            return conto_id, cat_id
        finally:
            conn.close()

    def _save_account_transaction(
        self,
        data_iso: str,
        tipologia: str,
        importo: Decimal,
        conto_id: int,
        categoria_id: Optional[int],
        descrizione: str,
        source_hash: str,
    ) -> bool:
        conn = get_connection(self.db_path)
        try:
            exists = conn.execute("SELECT 1 FROM transazioni WHERE source_hash = ?", (source_hash,)).fetchone()
            if exists:
                return False
            conn.execute(
                """
                INSERT INTO transazioni (data, tipologia, importo, conto_id, categoria_id, descrizione, source_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (data_iso, tipologia, float(importo), conto_id, categoria_id, descrizione, source_hash),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def _dividend_exists_for_date(self, strumento_id: int, data_iso: str) -> bool:
        if not self.db_path:
            return False
        conn = get_connection(self.db_path)
        try:
            # I file Dossier Titoli salvano quote=numero_azioni mentre i movimenti conto usano quote=1
            row = conn.execute(
                "SELECT 1 FROM operazioni_investimenti WHERE strumento_id = ? AND data = ? AND tipo_operazione = 'dividendo'",
                (strumento_id, data_iso),
            ).fetchone()
            return row is not None
        finally:
            conn.close()

    def _fx_operation_exists(
        self,
        strumento_id: int,
        data_iso: str,
        tipo_op: TipoOperazioneInvestimento,
        qty_fx: Decimal,
    ) -> bool:
        """Verifica se la conversione valuta è già stata importata, evitando falsi errori alla seconda esecuzione."""
        if not self.db_path:
            return False
        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT 1 FROM operazioni_investimenti
                WHERE strumento_id = ?
                  AND data = ?
                  AND tipo_operazione = ?
                  AND abs(quote - ?) < 0.0001
                LIMIT 1
                """,
                (strumento_id, data_iso, tipo_op.value, float(qty_fx)),
            ).fetchone()
            return row is not None
        finally:
            conn.close()

    def _find_eur_fx_tx(self, data_iso: str, is_purchase: bool) -> Optional[Tuple[int, Decimal]]:
        """
        Individua il movimento 'Compravendita Divise' in EUR associato a un cambio su conto Multicurrency.
        La cancellazione avviene solo dopo la conferma che l'operazione di portafoglio non sia duplicata.
        """
        if not self.db_path:
            return None
        target_tip = "spesa" if is_purchase else "entrata"
        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT id, importo FROM transazioni
                WHERE tipologia = ?
                  AND LOWER(descrizione) LIKE '%compravendita divise%'
                  AND ABS(julianday(data) - julianday(?)) <= 3
                ORDER BY ABS(julianday(data) - julianday(?)) ASC, id ASC
                LIMIT 1
                """,
                (target_tip, data_iso, data_iso),
            ).fetchone()
            if not row:
                return None
            eur_amount = Decimal(str(row["importo"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            return int(row["id"]), eur_amount
        finally:
            conn.close()

    def _delete_transaction_by_id(self, tx_id: int) -> None:
        if not self.db_path:
            return
        conn = get_connection(self.db_path)
        try:
            conn.execute("DELETE FROM transazioni WHERE id = ?", (tx_id,))
            conn.commit()
        finally:
            conn.close()

    def _save_portfolio_op(
        self,
        strumento_id: int,
        data_iso: str,
        tipo: TipoOperazioneInvestimento,
        quote: Decimal,
        prezzo: Decimal,
        totale: Decimal,
        note: str,
        source_hash: str,
    ) -> bool:
        if self.portfolio_repo.operation_hash_exists(source_hash):
            return False
        if tipo == TipoOperazioneInvestimento.DIVIDENDO and self._dividend_exists_for_date(strumento_id, data_iso):
            return False
        if self.portfolio_repo.find_existing_operation(strumento_id, data_iso, tipo.value, quote, totale):
            return False
        op = OperazioneInvestimento(
            id=None,
            strumento_id=strumento_id,
            data=data_iso,
            tipo_operazione=tipo,
            quote=quote,
            prezzo_unitario=prezzo,
            commissioni=Decimal("0"),
            totale=totale,
            note=note,
            source_hash=source_hash,
        )
        self.portfolio_repo.save_operation(op)
        return True

    def execute(
        self,
        file_source: Union[str, Path, io.BytesIO],
        asset_class_default: str = "ETF",
    ) -> FinecoMovementsResult:
        source_arg: Union[Path, io.BytesIO] = Path(file_source) if isinstance(file_source, str) else file_source
        parsed = extract_fineco_movements_from_excel(source_arg)
        if not parsed:
            return FinecoMovementsResult(errori=["Il file non corrisponde al tracciato Fineco Conto Corrente."])

        res = FinecoMovementsResult()
        records = parsed["records"]
        conto_numero = parsed.get("conto_numero")
        valuta_conto = parsed.get("valuta_conto", "EUR")
        saldo_finale = parsed.get("saldo_finale")
        periodo_al = parsed.get("periodo_al")

        conto_id, cat_spesa_id = self._resolve_account_and_category(conto_numero)
        instrument_cache = self._load_active_instruments()

        # Accumula i dividendi lordi e le relative ritenute per (data, strumento) prima di salvare il netto
        dividend_buckets: Dict[Tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
        touched_instruments: set[int] = set()

        for idx, row in enumerate(records, start=1):
            stato = str(row.get("Stato") or "").strip().lower()
            if stato and stato != "contabilizzato":
                continue

            dt = (
                parse_date(row.get("Data_Operazione"))
                or parse_date(row.get("Data"))
                or parse_date(row.get("Data_Valuta"))
            )
            if not dt:
                continue

            res.righe_totali += 1
            entrate = parse_decimal(row.get("Entrate")) or Decimal("0")
            uscite = parse_decimal(row.get("Uscite")) or Decimal("0")
            net_cash = (entrate + uscite).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if net_cash == Decimal("0.00"):
                continue

            desc = str(row.get("Descrizione") or "").strip()
            desc_full = str(row.get("Descrizione_Completa") or desc).strip()
            desc_up = f"{desc} {desc_full}".upper()

            # I giroconti e le ricariche tra conti propri non costituiscono nuove entrate o spese
            # Il testo bancario spezza spesso le parole ("ric arica"): il confronto avviene senza spazi
            desc_compact = re.sub(r"\s+", "", desc_up)
            if "GIROCONTO" in desc_compact or "RICARICACONTO" in desc_compact:
                continue

            # Flusso dedicato ai conti Multicurrency Fineco (es. USD014397213)
            if valuta_conto != "EUR" and ("CAMBIO VALUTA" in desc_up or "COMPRAVENDITA DIVISE" in desc_up):
                qty_fx = abs(net_cash)
                is_purchase = net_cash > 0
                tipo_op = TipoOperazioneInvestimento.ACQUISTO if is_purchase else TipoOperazioneInvestimento.VENDITA
                s_id = self.portfolio_repo.get_or_create_instrument(
                    ticker=valuta_conto,
                    nome=f"Valuta {valuta_conto}",
                    asset_class="Valute",
                )
                if self._fx_operation_exists(s_id, dt, tipo_op, qty_fx):
                    res.duplicati_scartati += 1
                    continue
                matched_fx = self._find_eur_fx_tx(dt, is_purchase=is_purchase)
                if matched_fx is None or matched_fx[1] <= 0:
                    res.errori.append(f"Riga {idx}: controvalore EUR non trovato per {qty_fx} {valuta_conto} ({dt}).")
                    continue
                eur_tx_id, eur_amount = matched_fx
                prezzo_unit = (eur_amount / qty_fx).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                h_pay = f"FINECO_FX_MC|{dt}|{valuta_conto}|{tipo_op.value}|{qty_fx:.4f}|{eur_amount:.2f}"
                s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()
                if self._save_portfolio_op(s_id, dt, tipo_op, qty_fx, prezzo_unit, eur_amount, f"{desc_full} ({valuta_conto})", s_hash):
                    self._delete_transaction_by_id(eur_tx_id)
                    res.operazioni_titoli_inserite += 1
                    touched_instruments.add(s_id)
                else:
                    res.duplicati_scartati += 1
                continue

            if "DIVIDEND" in desc_up or "RIT.DIV" in desc_up or "DIV.SU" in desc_up:
                instr_label = self._extract_dividend_instrument(desc_full)
                dividend_buckets[(dt, instr_label)] += net_cash
                continue

            if "COMPRAVENDITA TITOLI" in desc_up:
                instr_label, qty = self._extract_trade_parts(desc_full)
                if not qty or qty <= 0:
                    res.errori.append(f"Riga {idx}: quantità non rilevata per '{desc_full}'.")
                    continue
                totale = abs(net_cash)
                prezzo_unit = (totale / qty).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                tipo_op = TipoOperazioneInvestimento.ACQUISTO if net_cash < 0 else TipoOperazioneInvestimento.VENDITA
                s_id = self._resolve_instrument_id(
                    instr_label,
                    asset_class_hint=asset_class_default,
                    instrument_cache=instrument_cache,
                )
                h_pay = f"FINECO_TRADE|{dt}|{instr_label}|{tipo_op.value}|{qty:.4f}|{totale:.2f}"
                s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()
                if self._save_portfolio_op(s_id, dt, tipo_op, qty, prezzo_unit, totale, desc_full, s_hash):
                    res.operazioni_titoli_inserite += 1
                    touched_instruments.add(s_id)
                else:
                    res.duplicati_scartati += 1
                continue

            fx_ccy, fx_qty = self._extract_fx_parts(desc, desc_full)
            if fx_ccy and fx_qty and fx_qty > 0:
                totale = abs(net_cash)
                prezzo_unit = (totale / fx_qty).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                tipo_op = TipoOperazioneInvestimento.ACQUISTO if net_cash < 0 else TipoOperazioneInvestimento.VENDITA
                s_id = self.portfolio_repo.get_or_create_instrument(
                    ticker=fx_ccy,
                    nome=f"Valuta {fx_ccy}",
                    asset_class="Valute",
                )
                h_pay = f"FINECO_FX|{dt}|{fx_ccy}|{tipo_op.value}|{fx_qty:.4f}|{totale:.2f}"
                s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()
                if self._save_portfolio_op(s_id, dt, tipo_op, fx_qty, prezzo_unit, totale, desc_full, s_hash):
                    res.operazioni_titoli_inserite += 1
                    touched_instruments.add(s_id)
                else:
                    res.duplicati_scartati += 1
                continue

            # Transazioni ordinarie di conto (canoni, sconti, imposta di bollo, bonifici)
            tipologia = "entrata" if net_cash > 0 else "spesa"
            # L'hash resta ancorato alla tipologia originaria per non duplicare righe gia importate
            h_pay = f"FINECO_TX|{dt}|{tipologia}|{abs(net_cash):.2f}|{desc_full}"
            s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()
            importo_db = abs(net_cash)
            # Gli sconti sul canone riducono una spesa: si registrano come storno (spesa negativa), non come ricavo
            if net_cash > 0 and "SCONTO" in desc_compact and "CANONE" in desc_compact:
                tipologia = "spesa"
                importo_db = -net_cash
            cat_id = None if tipologia == "entrata" else cat_spesa_id
            if self._save_account_transaction(dt, tipologia, importo_db, conto_id, cat_id, desc_full, s_hash):
                res.transazioni_conto_inserite += 1
            else:
                res.duplicati_scartati += 1

        for (dt, instr_label), net_div in dividend_buckets.items():
            if net_div <= Decimal("0"):
                continue
            s_id = self._resolve_instrument_id(
                instr_label,
                asset_class_hint=asset_class_default,
                instrument_cache=instrument_cache,
            )
            h_pay = f"FINECO_DIV|{dt}|{instr_label}|{net_div:.2f}"
            s_hash = hashlib.sha256(h_pay.encode("utf-8")).hexdigest()
            if self._save_portfolio_op(
                s_id,
                dt,
                TipoOperazioneInvestimento.DIVIDENDO,
                Decimal("1"),
                net_div,
                net_div,
                f"Dividendo netto Fineco: {instr_label}",
                s_hash,
            ):
                res.dividendi_netti_inseriti += 1
            else:
                res.duplicati_scartati += 1

        # Aggiorna disponibilità liquide in EUR solo per estratti in valuta EUR per non mescolare saldi esteri
        if saldo_finale is not None and valuta_conto == "EUR" and self.patrimonio_repo is not None:
            dt_rif = parse_date(periodo_al) or parse_date(records[0].get("Data_Operazione"))
            anno_rif = int(dt_rif[:4]) if dt_rif else date.today().year
            voce_conto = f"Fineco {conto_numero}" if conto_numero else "Fineco Conto Corrente"
            self.patrimonio_repo.upsert_annual_balances(
                [
                    SaldoPatrimonialeRecord(
                        anno=anno_rif,
                        sezione="disponibilita_liquide",
                        voce=voce_conto,
                        importo=float(saldo_finale),
                        data_rilevazione=dt_rif or f"{anno_rif}-12-31",
                        source_file="fineco_movements_excel",
                    )
                ],
                [anno_rif],
            )
            res.saldo_liquidita_aggiornato = saldo_finale

        if touched_instruments and self.market_price_adapter is not None:
            self.market_price_adapter.update_portfolio_prices(force=False, max_age_hours=4.0)

        return res
