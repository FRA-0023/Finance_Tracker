"""
Adapter per il recupero deterministico delle quotazioni di mercato (ETF, Azioni, ETC).
Interroga gli endpoint pubblici di mercato con gestione automatica dei suffissi di borsa (.DE, .MI),
aggiorna la tabella prezzi_mercato e preserva la continuita offline tramite cache SQLite.
"""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import sqlite3
import re
import threading
import urllib.parse
import requests
from requests.adapters import HTTPAdapter

from db import get_connection


_FX_CURRENCY_CODES = {
    "USD", "GBP", "CHF", "JPY", "AUD", "CAD", "NZD", "SEK", "NOK", "DKK", "PLN", "CNY", "HKD", "SGD",
}


class MarketPriceAdapter:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.session = self._create_session()
        self._thread_local = threading.local()

    @staticmethod
    def _create_session() -> requests.Session:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json,text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
        })
        return session

    def _get_session(self) -> requests.Session:
        # Mantiene self.session sul thread principale per compatibilità con test/monkeypatch; isola i worker paralleli
        if threading.current_thread() is threading.main_thread():
            return self.session
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = self._create_session()
            self._thread_local.session = sess
        return sess

    @staticmethod
    def _build_fx_candidates(clean: str) -> List[str]:
        """Normalizza ticker valutari (es. USD, EUR/USD, EURUSD=X) verso coppie Yahoo Finance quotate in EUR."""
        no_slash = clean.replace("/", "")
        if clean in _FX_CURRENCY_CODES:
            return [f"{clean}EUR=X", f"EUR{clean}=X"]
        if len(no_slash) == 6 and no_slash.isalpha():
            base, quote = no_slash[:3], no_slash[3:]
            if base == "EUR" and quote in _FX_CURRENCY_CODES:
                return [f"{quote}EUR=X", f"{no_slash}=X"]
            if quote == "EUR" and base in _FX_CURRENCY_CODES:
                return [f"{no_slash}=X", f"EUR{base}=X"]
            return [f"{no_slash}=X"]
        if clean.endswith("=X"):
            pair = clean[:-2]
            if len(pair) == 6 and pair.startswith("EUR") and pair[3:] in _FX_CURRENCY_CODES:
                return [f"{pair[3:]}EUR=X", clean]
            return [clean]
        return []

    def fetch_live_quote(
        self,
        ticker: str,
        preferred_symbol: Optional[str] = None,
        isin: Optional[str] = None,
    ) -> Optional[Tuple[Decimal, str, str]]:
        clean = ticker.strip().upper()
        if clean == "EUR":
            return Decimal("1.0"), "EUR", "EUR"

        fx_candidates = self._build_fx_candidates(clean)
        candidates: List[str] = list(fx_candidates)

        # Testa prima il simbolo di borsa già validato in cache per saltare tentativi HTTP inutili sugli endpoint
        if not fx_candidates and preferred_symbol and preferred_symbol.strip().upper().startswith(clean):
            candidates.append(preferred_symbol.strip().upper())

        # Ordine .MI poi .DE per privilegiare i listini europei in EUR rispetto al ticker USA omonimo
        if not fx_candidates:
            if "." not in clean and "-" not in clean:
                for suffix_cand in [f"{clean}.MI", f"{clean}.DE", clean]:
                    if suffix_cand not in candidates:
                        candidates.append(suffix_cand)
            elif clean not in candidates:
                candidates.append(clean)

        api_bases = [
            "https://query1.finance.yahoo.com/v8/finance/chart/",
            "https://query2.finance.yahoo.com/v8/finance/chart/",
        ]
        sess = self._get_session()

        def _query_candidates(cand_list: List[str]) -> Optional[Tuple[Decimal, str, str]]:
            for cand in cand_list:
                safe_cand = re.sub(r"[^A-Za-z0-9\.\-=]", "", cand)
                if not safe_cand:
                    continue
                for base_url in api_bases:
                    url = f"{base_url}{urllib.parse.quote(safe_cand)}"
                    try:
                        r = sess.get(url, timeout=4.0)
                        if r.status_code == 200:
                            data = r.json()
                            chart_res = data.get("chart", {}).get("result", [])
                            if not chart_res:
                                break
                            meta = chart_res[0].get("meta", {})
                            price = meta.get("regularMarketPrice")
                            # A mercati chiusi o su ticker illiquidi regularMarketPrice può risultare nullo: ripiega sull'ultima chiusura
                            if price is None or float(price) == 0.0:
                                price = meta.get("chartPreviousClose") or meta.get("previousClose")

                            curr = meta.get("currency", "EUR")
                            if price is not None and float(price) > 0.0:
                                dec_price = Decimal(str(price))
                                # Le coppie EURXXX=X esprimono unità estere per 1 EUR; l'inversione mantiene la valorizzazione coerente in EUR
                                if safe_cand.endswith("=X") and safe_cand.startswith("EUR") and curr != "EUR":
                                    dec_price = (Decimal("1") / dec_price).quantize(Decimal("0.000001"))
                                    curr = "EUR"
                                return dec_price, curr, cand
                            break
                        # Un 400/404 indica simbolo assente: inutile ritentare lo stesso simbolo su query2
                        if r.status_code in (400, 404):
                            break
                    except Exception:
                        continue
            return None

        primary_hit = _query_candidates(candidates)
        if primary_hit is not None:
            return primary_hit

        # Fallback per ISIN solo se i ticker standard/preferiti falliscono, evitando round-trip HTTP superflui
        if isin and re.match(r"^[A-Z0-9]{12}$", isin.strip().upper()):
            isin_candidates: List[str] = []
            try:
                safe_isin = urllib.parse.quote(isin.strip().upper())
                search_url = f"https://query2.finance.yahoo.com/v1/finance/search?q={safe_isin}"
                res_search = sess.get(search_url, timeout=3.0)
                if res_search.status_code == 200:
                    quotes_found = res_search.json().get("quotes", [])
                    for q in quotes_found:
                        sym = q.get("symbol", "").upper()
                        if sym and (sym.endswith(".MI") or sym.endswith(".DE")) and sym not in candidates and sym not in isin_candidates:
                            isin_candidates.append(sym)
                    for q in quotes_found:
                        sym = q.get("symbol", "").upper()
                        if sym and sym not in candidates and sym not in isin_candidates:
                            isin_candidates.append(sym)
            except Exception:
                pass
            if isin_candidates:
                return _query_candidates(isin_candidates)

        return None

    def get_cache_status(self, max_age_hours: float = 4.0) -> Dict[str, Any]:
        """
        Verifica se i prezzi di mercato in cache locale SQLite sono recenti.
        Ritorna se la cache e valida (is_fresh), l'orario dell'ultimo aggiornamento e l'eta in ore.
        """
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT s.id, s.ticker, p.prezzo_corrente, p.data_aggiornamento
                FROM strumenti_finanziari s
                LEFT JOIN prezzi_mercato p ON s.id = p.strumento_id
                WHERE s.attivo = 1
                """
            ).fetchall()

            if not rows:
                return {
                    "is_fresh": True,
                    "active_count": 0,
                    "with_price_count": 0,
                    "oldest_update": None,
                    "newest_update": None,
                    "age_hours": 0.0,
                }

            now = datetime.now()
            dates: List[datetime] = []
            for r in rows:
                if r["prezzo_corrente"] is not None and r["data_aggiornamento"]:
                    try:
                        dates.append(datetime.strptime(r["data_aggiornamento"], "%Y-%m-%d %H:%M:%S"))
                    except Exception:
                        pass

            has_all_prices = len(dates) == len(rows)
            oldest_dt = min(dates) if dates else None
            newest_dt = max(dates) if dates else None
            age_hours = (now - oldest_dt).total_seconds() / 3600.0 if oldest_dt else 999.0

            is_fresh = has_all_prices and (age_hours <= max_age_hours)

            return {
                "is_fresh": is_fresh,
                "active_count": len(rows),
                "with_price_count": len(dates),
                "oldest_update": oldest_dt,
                "newest_update": newest_dt,
                "age_hours": age_hours,
            }
        finally:
            conn.close()

    def is_online(self, timeout: float = 2.0) -> bool:
        """
        Verifica la raggiungibilita dell'endpoint HTTPS di mercato senza alterare
        il timeout globale dei socket Python.
        """
        try:
            r = self.session.head("https://query1.finance.yahoo.com", timeout=timeout)
            return r.status_code < 500
        except Exception:
            return False

    def _get_all_cached_prices(self, cache_status: Optional[Dict[str, Any]] = None, status_label: str = "cached") -> Dict[str, Any]:
        """
        Estrae istantaneamente tutti i prezzi salvati nella tabella locale SQLite prezzi_mercato.
        Garantisce il funzionamento continuo offline al 100% dell'applicazione.
        """
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT s.ticker, p.prezzo_corrente, p.valuta, p.fonte, p.data_aggiornamento
                FROM strumenti_finanziari s
                LEFT JOIN prezzi_mercato p ON s.id = p.strumento_id
                WHERE s.attivo = 1
                """
            ).fetchall()
            age_h = round(cache_status.get("age_hours", 0.0), 1) if cache_status else 0.0
            return {
                row["ticker"]: {
                    "prezzo": float(row["prezzo_corrente"]) if row["prezzo_corrente"] is not None else 0.0,
                    "valuta": row["valuta"] or "EUR",
                    "status": status_label,
                    "simbolo_mercato": str(row["fonte"] or "").split("(")[-1].replace(")", "").strip(),
                    "data_aggiornamento": row["data_aggiornamento"] or "N/D",
                    "age_hours": age_h,
                }
                for row in rows
            }
        finally:
            conn.close()

    def update_portfolio_prices(self, force: bool = False, max_age_hours: float = 4.0) -> Dict[str, Any]:
        """
        Aggiorna le quotazioni di mercato per tutti gli strumenti attivi.
        Se offline o se i prezzi sono recenti (< max_age_hours), riutilizza istantaneamente
        l'ultimo prezzo salvato nella tabella prezzi_mercato senza effettuare chiamate di rete.
        """
        cache_status = self.get_cache_status(max_age_hours=max_age_hours)

        if not force and cache_status["is_fresh"]:
            return self._get_all_cached_prices(cache_status=cache_status, status_label="cached")

        # Il pre-check di rete evita attese quando la cache automatica e scaduta offline;
        # con force=True l'utente ha richiesto esplicitamente di tentare la chiamata API.
        if not force and not self.is_online():
            return self._get_all_cached_prices(cache_status=cache_status, status_label="cached_offline")

        # Connettività verificata: aggiorna uno strumento per volta con commit immediato per salvare progressi parziali
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT s.id, s.ticker, s.nome, s.isin, p.fonte
                FROM strumenti_finanziari s
                LEFT JOIN prezzi_mercato p ON s.id = p.strumento_id
                WHERE s.attivo = 1
                """
            ).fetchall()
            results = {}

            for row in rows:
                s_id = row["id"]
                ticker = row["ticker"]
                isin = row["isin"]
                fonte = str(row["fonte"] or "")
                preferred_sym = None
                if "(" in fonte and ")" in fonte:
                    preferred_sym = fonte.split("(")[1].split(")")[0].strip()

                quote_data = self.fetch_live_quote(ticker, preferred_symbol=preferred_sym, isin=isin)

                if quote_data:
                    price, curr, matched_sym = quote_data
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    conn.execute(
                        """
                        INSERT INTO prezzi_mercato (strumento_id, prezzo_corrente, valuta, data_aggiornamento, fonte)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(strumento_id) DO UPDATE SET
                            prezzo_corrente = excluded.prezzo_corrente,
                            valuta = excluded.valuta,
                            data_aggiornamento = excluded.data_aggiornamento,
                            fonte = excluded.fonte
                        """,
                        (s_id, float(price), curr, now_str, f"Yahoo ({matched_sym})"),
                    )
                    conn.commit()
                    results[ticker] = {
                        "prezzo": float(price),
                        "valuta": curr,
                        "status": "aggiornato",
                        "simbolo_mercato": matched_sym,
                        "data_aggiornamento": now_str,
                    }
                else:
                    results[ticker] = {
                        "status": "non_disponibile_offline",
                    }

            self._update_historical_prices(conn, force=force)
            return results
        finally:
            conn.close()

    def _update_historical_prices(self, conn: sqlite3.Connection, force: bool = False) -> None:
        """
        Scarica le chiusure mensili storiche per gli strumenti attivi.
        Se force=False, salta il download per gli strumenti che possiedono gia la chiusura del mese corrente.
        """
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS prezzi_storici_mensili (
                strumento_id INTEGER NOT NULL REFERENCES strumenti_finanziari(id) ON DELETE CASCADE,
                mese TEXT NOT NULL,
                chiusura REAL NOT NULL,
                PRIMARY KEY (strumento_id, mese)
            )
            """
        )
        curr_month = datetime.now().strftime("%Y-%m")
        already_current: set[int] = set()
        if not force:
            already_current = {
                int(r["strumento_id"])
                for r in conn.execute(
                    "SELECT DISTINCT strumento_id FROM prezzi_storici_mensili WHERE mese >= ?",
                    (curr_month,),
                ).fetchall()
            }

        rows = conn.execute(
            """
            SELECT s.id, s.ticker, p.fonte
            FROM strumenti_finanziari s
            JOIN prezzi_mercato p ON s.id = p.strumento_id
            WHERE s.attivo = 1
            """
        ).fetchall()

        sess = self._get_session()
        for row in rows:
            # Salta il download della serie 10Y se la chiusura del mese corrente è già in cache
            if not force and int(row["id"]) in already_current:
                continue

            fonte = str(row["fonte"] or "")
            if "(" not in fonte or ")" not in fonte:
                continue
            symbol = fonte.split("(")[1].split(")")[0].strip()
            safe_symbol = urllib.parse.quote(symbol)
            for base_url in (
                "https://query1.finance.yahoo.com/v8/finance/chart/",
                "https://query2.finance.yahoo.com/v8/finance/chart/",
            ):
                try:
                    r = sess.get(f"{base_url}{safe_symbol}?range=10y&interval=1mo", timeout=6.0)
                    if r.status_code in (400, 404):
                        break
                    if r.status_code != 200:
                        continue
                    res = r.json().get("chart", {}).get("result", [])
                    if not res:
                        break
                    stamps = res[0].get("timestamp") or []
                    closes = res[0].get("indicators", {}).get("quote", [{}])[0].get("close") or []
                    batch_rows = [
                        (row["id"], datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m"), float(close))
                        for ts, close in zip(stamps, closes, strict=False)
                        if close is not None and float(close) > 0
                    ]
                    if batch_rows:
                        conn.executemany(
                            """
                            INSERT INTO prezzi_storici_mensili (strumento_id, mese, chiusura)
                            VALUES (?, ?, ?)
                            ON CONFLICT(strumento_id, mese) DO UPDATE SET chiusura = excluded.chiusura
                            """,
                            batch_rows,
                        )
                        conn.commit()
                    break
                except Exception:
                    continue

    def fetch_weekly_closes(
        self,
        symbol: str,
        range_period: str = "1y",
        timeout: float = 2.0,
    ) -> List[float]:
        """Recupera serie settimanali di chiusura da Yahoo Finance per volatilita e segnali macro."""
        safe_symbol = urllib.parse.quote(symbol.strip())
        if not safe_symbol:
            return []
        try:
            resp = self._get_session().get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{safe_symbol}?range={range_period}&interval=1wk",
                timeout=timeout,
            )
            if resp.status_code != 200:
                return []
            res = resp.json().get("chart", {}).get("result") or []
            if not res:
                return []
            closes = res[0].get("indicators", {}).get("quote", [{}])[0].get("close") or []
            return [float(c) for c in closes if c is not None and float(c) > 0]
        except Exception:
            return []
