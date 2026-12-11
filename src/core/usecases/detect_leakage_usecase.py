"""
Caso d'uso per l'audit dei contratti ricorrenti, delle micro-uscite e delle variazioni di spesa.
Fornisce quattro modelli deterministici calibrati sui dati reali di finance.db:
1. Audit Contratti & Abbonamenti: separazione netta tra servizi attivi oggi e storici cessati.
2. Monitoraggio Micro-Transazioni: frequenza e volumi sotto soglia nel periodo selezionato.
3. Rilevamento Scostamenti di Consumo: confronto con baseline mobile recente (escludendo costi fissi strutturali).
4. Controllo di Qualità Dati: mappatura delle transazioni confluite nella categoria generica 'Altro'.
"""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


@dataclass
class RecurringContract:
    nome_servizio: str
    categoria: str
    is_active: bool
    importo_recente: float
    cadenza_mesi: int
    costo_mensile_normalizzato: float
    costo_annuo_stimato: float
    data_recente: str
    data_inizio: str
    totale_pagamenti: int
    note: str


@dataclass
class MicroSpendingItem:
    nucleo: str
    categoria: str
    conteggio: int
    importo_medio: float
    importo_totale: float
    incidenza_micro_pct: float
    esempio_causale: str


@dataclass
class CategoryDriftItem:
    categoria: str
    macrocategoria: str
    spesa_mese: float
    media_recente_3m: float
    scostamento_euro: float
    variazione_pct: float
    is_costo_strutturale: bool
    stato_variazione: str  # 'STABILE', 'INCREMENTO', 'CONTRAZIONE', 'STRUTTURALE'


@dataclass
class UnclassifiedExpenseItem:
    tx_id: int
    data: str
    importo: float
    categoria_attuale: str
    descrizione: str
    categoria_consigliata: Optional[str]


@dataclass
class SpendingAuditSummary:
    periodo_label: str
    totale_spese_periodo: float
    conteggio_spese_periodo: int
    totale_canoni_mensili_attivi: float
    totale_canoni_annui_attivi: float
    numero_contratti_attivi: int
    totale_micro_spese: float
    conteggio_micro_spese: int
    incidenza_micro_tx_pct: float
    incidenza_micro_vol_pct: float
    totale_voci_da_riclassificare: float
    conteggio_voci_da_riclassificare: int
    contratti: List[RecurringContract] = field(default_factory=list)
    micro_spese: List[MicroSpendingItem] = field(default_factory=list)
    drifts: List[CategoryDriftItem] = field(default_factory=list)
    voci_da_riclassificare: List[UnclassifiedExpenseItem] = field(default_factory=list)


class DetectLeakageUseCase:
    """
    Esegue l'audit dei flussi di cassa, dei contratti ricorrenti e della qualità contabile.
    """

    # L'ancora (?<!pre-) evita che voci "pre-palestra" vengano scambiate per canoni ricorrenti di abbonamento
    KNOWN_CONTRACT_PATTERNS = [
        (r"\b(affitto|canone locazione|rent)\b", "Affitto / Alloggio", "Casa", 1),
        (r"\b(elettricit|bolletta|riscaldamento|gas|luce)\b", "Utenze Residenza", "Casa", 1),
        (r"\b(google one|google pro)\b", "Google One Cloud", "Tecnologia", 1),
        (r"(?<!pre-)\b(palestra|gym)\b", "Abbonamento Palestra", "Salute", 1),
        (r"\b(bike sharing|bici.*3 mesi)\b", "Abbonamento Bike Sharing", "Trasporto", 3),
        (r"\b(ricarica cellulare|iliad|vodafone|tim|windtre|fastweb)\b", "Telefonia Mobile", "Tecnologia", 1),
        (r"\b(netflix)\b", "Netflix", "Svago", 1),
        (r"\b(spotify)\b", "Spotify", "Svago", 1),
        (r"\b(abbonamento (milano|metro|trenord|atm))\b", "Abbonamento Mezzi Pubblici", "Trasporto", 1),
        (r"\b(circuit laundry)\b", "Lavanderia Residenza", "Casa", 1),
        (r"\b(openai|chatgpt)\b", "OpenAI API", "Tecnologia", 1),
    ]

    # Regole per suggerire riclassificazioni dalla categoria generica 'Altro' verso le categorie del database
    RULES_RICLASSIFICAZIONE = [
        (re.compile(r"\b(bollo|imposta|commission\w*|fees?|costo bonifico|bonific\w*|tass\w*|multa|passaporto|bollettino|contrassegno)\b", re.IGNORECASE), "Tasse/Commissioni"),
        (re.compile(r"\b(treno|volo|ryanair|wizzair|easyjet|bici|metro|bus|flixbus|taxi|uber|train)\b", re.IGNORECASE), "Trasporto"),
        (re.compile(r"\b(universit|master|esame|certificaz|corso|coursera|udemy)\b", re.IGNORECASE), "Libri"),
        (re.compile(r"\b(openai|chatgpt|github|claude|api|hosting|server|aws|cloud|software|jetbrains)\b", re.IGNORECASE), "Tecnologia"),
        (re.compile(r"\b(museo|mostra|cinema|teatro|concerto|ticketone|esn)\b", re.IGNORECASE), "Svago"),
        (re.compile(r"\b(aldi|lidl|esselunga|carrefour|conad|coop|spesa|busta aldi)\b", re.IGNORECASE), "Cibo"),
        (re.compile(r"\b(lampadina auto|lampadina|olio auto|meccanico|tagliando)\b", re.IGNORECASE), "Carburante"),
        (re.compile(r"\b(barbiere|parrucchiere|taglio|capelli)\b", re.IGNORECASE), "Barbiere"),
        (re.compile(r"\b(farmacia|medico|visita|dentista|analisi)\b", re.IGNORECASE), "Salute"),
    ]

    # Le spese fisse di alloggio restano fuori dal rilevamento anomalie per evitare falsi incrementi sui trimestri di affitto
    CATEGORIE_STRUTTURALI = {"casa", "spese fisse", "affitto"}

    def __init__(self, micro_threshold: float = 12.0):
        self.micro_threshold = micro_threshold

    def clean_stem(self, text: str) -> str:
        """Semplifica la causale rimuovendo cifre e date per raggruppare spese omogenee."""
        if not text or not isinstance(text, str):
            return "senza_descrizione"
        s = text.lower()
        s = re.sub(r"\b202[0-9]\b", " ", s)
        s = re.sub(r"\b(gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)\b", " ", s)
        s = re.sub(r"[^\w\s]", " ", s)
        s = re.sub(r"\d+", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s if s else "senza_descrizione"

    def execute(
        self,
        df_filtered: Optional[pd.DataFrame] = None,
        df_all: Optional[pd.DataFrame] = None,
        target_month: Optional[str] = None,
        micro_threshold: Optional[float] = None,
        periodo_label: str = "Periodo Selezionato",
        df_tx: Optional[pd.DataFrame] = None,
        **kwargs: Any,
    ) -> SpendingAuditSummary:
        """
        Esegue l'audit completo sincronizzato con il filtro temporale attivo.
        Supporta sia df_filtered che il parametro legacy df_tx.
        """
        if df_filtered is None and df_tx is not None:
            df_filtered = df_tx

        threshold = micro_threshold if micro_threshold is not None else self.micro_threshold

        if df_filtered is None or df_filtered.empty or "tipologia" not in df_filtered.columns:
            return SpendingAuditSummary(
                periodo_label=periodo_label,
                totale_spese_periodo=0.0,
                conteggio_spese_periodo=0,
                totale_canoni_mensili_attivi=0.0,
                totale_canoni_annui_attivi=0.0,
                numero_contratti_attivi=0,
                totale_micro_spese=0.0,
                conteggio_micro_spese=0,
                incidenza_micro_tx_pct=0.0,
                incidenza_micro_vol_pct=0.0,
                totale_voci_da_riclassificare=0.0,
                conteggio_voci_da_riclassificare=0,
            )

        df_hist = df_all if df_all is not None and not df_all.empty and "tipologia" in df_all.columns else df_filtered

        df_spese_periodo = df_filtered[df_filtered["tipologia"] == "spesa"].copy()
        df_spese_hist = df_hist[df_hist["tipologia"] == "spesa"].copy()

        tot_spese_periodo = float(df_spese_periodo["importo"].sum()) if not df_spese_periodo.empty else 0.0
        n_spese_periodo = len(df_spese_periodo)

        # I contratti usano l'intero storico (df_hist) per determinare lo stato attivo oggi anche quando il filtro UI è ristretto
        contratti = self._audit_contracts(df_spese_hist)
        contratti_attivi = [c for c in contratti if c.is_active]
        canoni_mensili_attivi = sum(c.costo_mensile_normalizzato for c in contratti_attivi)
        canoni_annui_attivi = sum(c.costo_annuo_stimato for c in contratti_attivi)

        micro_items, tot_micro, n_micro = self._audit_micro_spending(df_spese_periodo, threshold)
        pct_micro_tx = (n_micro / n_spese_periodo * 100.0) if n_spese_periodo > 0 else 0.0
        pct_micro_vol = (tot_micro / tot_spese_periodo * 100.0) if tot_spese_periodo > 0 else 0.0

        if target_month is None and not df_spese_periodo.empty:
            target_month = df_spese_periodo["data"].str.slice(0, 7).max()

        drifts = self._audit_category_drifts(df_spese_hist, target_month)

        voci_riclassificare = self._audit_unclassified(df_spese_periodo)
        tot_voci_riclass = sum(v.importo for v in voci_riclassificare)

        return SpendingAuditSummary(
            periodo_label=periodo_label,
            totale_spese_periodo=round(tot_spese_periodo, 2),
            conteggio_spese_periodo=n_spese_periodo,
            totale_canoni_mensili_attivi=round(canoni_mensili_attivi, 2),
            totale_canoni_annui_attivi=round(canoni_annui_attivi, 2),
            numero_contratti_attivi=len(contratti_attivi),
            totale_micro_spese=round(tot_micro, 2),
            conteggio_micro_spese=n_micro,
            incidenza_micro_tx_pct=round(pct_micro_tx, 1),
            incidenza_micro_vol_pct=round(pct_micro_vol, 1),
            totale_voci_da_riclassificare=round(tot_voci_riclass, 2),
            conteggio_voci_da_riclassificare=len(voci_riclassificare),
            contratti=contratti,
            micro_spese=micro_items,
            drifts=drifts,
            voci_da_riclassificare=voci_riclassificare,
        )

    def _audit_contracts(self, df_spese: pd.DataFrame) -> List[RecurringContract]:
        """Identifica contratti e canoni reali separando quelli attivi oggi da quelli cessati."""
        if df_spese.empty:
            return []

        df = df_spese.copy()
        df["data_dt"] = pd.to_datetime(df["data"])
        max_dt = df["data_dt"].max()

        contract_groups: Dict[str, Dict[str, Any]] = {}

        for _, row in df.iterrows():
            desc = str(row["descrizione"]).lower()
            for pattern, nome, cat_default, freq_default in self.KNOWN_CONTRACT_PATTERNS:
                if re.search(pattern, desc):
                    freq = 3 if "3 mesi" in desc else freq_default
                    if nome not in contract_groups:
                        contract_groups[nome] = {
                            "nome": nome,
                            "categoria": cat_default,
                            "cadenza_mesi": freq,
                            "txs": [],
                        }
                    elif freq > contract_groups[nome]["cadenza_mesi"]:
                        contract_groups[nome]["cadenza_mesi"] = freq
                    contract_groups[nome]["txs"].append((row["data_dt"], float(row["importo"]), row["descrizione"], row["data"]))
                    break

        results: List[RecurringContract] = []
        for nome, data in contract_groups.items():
            txs = sorted(data["txs"], key=lambda x: x[0])
            last_dt = txs[-1][0]
            last_amt = txs[-1][1]
            last_date_str = txs[-1][3]
            first_date_str = txs[0][3]
            freq_m = data["cadenza_mesi"]

            # L'ancoraggio a max_dt del ledger (anziche a date.today) rende il risultato deterministico su archivi congelati e test
            days_since_last = (max_dt - last_dt).days
            is_active = days_since_last <= 60

            monthly_cost = last_amt / freq_m
            annual_cost = monthly_cost * 12.0

            if is_active:
                note = f"Canone attivo (ultimo pagamento il {last_date_str})."
            else:
                note = f"Servizio storico o non più rinnovato (ultimo pagamento il {last_date_str})."

            results.append(
                RecurringContract(
                    nome_servizio=nome,
                    categoria=data["categoria"],
                    is_active=is_active,
                    importo_recente=round(last_amt, 2),
                    cadenza_mesi=freq_m,
                    costo_mensile_normalizzato=round(monthly_cost, 2),
                    costo_annuo_stimato=round(annual_cost, 2),
                    data_recente=last_date_str,
                    data_inizio=first_date_str,
                    totale_pagamenti=len(txs),
                    note=note,
                )
            )

        # Ordina: prima i contratti attivi per costo mensile decrescente, poi i cessati
        results.sort(key=lambda c: (c.is_active, c.costo_mensile_normalizzato), reverse=True)
        return results

    def _audit_micro_spending(self, df_periodo: pd.DataFrame, threshold: float) -> Tuple[List[MicroSpendingItem], float, int]:
        """Analizza le uscite inferiori a soglia nel periodo selezionato."""
        if df_periodo.empty:
            return [], 0.0, 0

        df_micro = df_periodo[df_periodo["importo"] <= threshold].copy()
        if df_micro.empty:
            return [], 0.0, 0

        tot_micro = float(df_micro["importo"].sum())
        n_micro = len(df_micro)
        df_micro["nucleo"] = df_micro["descrizione"].apply(self.clean_stem)

        results: List[MicroSpendingItem] = []
        for nucleo, grp in df_micro.groupby("nucleo"):
            subtot = float(grp["importo"].sum())
            n_items = len(grp)
            avg_subtot = subtot / n_items
            pct = (subtot / tot_micro * 100.0) if tot_micro > 0 else 0.0
            cat = str(grp["categoria"].iloc[0])
            sample_desc = str(grp["descrizione"].iloc[-1])

            results.append(
                MicroSpendingItem(
                    nucleo=nucleo.title(),
                    categoria=cat,
                    conteggio=n_items,
                    importo_medio=round(avg_subtot, 2),
                    importo_totale=round(subtot, 2),
                    incidenza_micro_pct=round(pct, 1),
                    esempio_causale=sample_desc,
                )
            )

        results.sort(key=lambda x: x.importo_totale, reverse=True)
        return results, tot_micro, n_micro

    def _audit_category_drifts(self, df_hist: pd.DataFrame, target_month: Optional[str]) -> List[CategoryDriftItem]:
        """
        Confronta la spesa del mese target con la media dei 3 mesi precedenti (trailing 3m).
        Evita confronti errati con anni remoti e contrassegna i costi strutturali fissi (es. affitto).
        """
        if df_hist.empty or not target_month:
            return []

        df = df_hist.copy()
        df["mese"] = df["data"].str.slice(0, 7)
        pivot = df.pivot_table(index="mese", columns="categoria", values="importo", aggfunc="sum", fill_value=0.0)
        macro_map = df.groupby("categoria")["macrocategoria"].first().to_dict() if "macrocategoria" in df.columns else {}

        if target_month not in pivot.index:
            return []

        current_month_vals = pivot.loc[target_month]
        # Finestra mobile recente: ultimi 3 mesi strettamente precedenti al mese target
        previous_months = [m for m in sorted(pivot.index) if m < target_month]
        recent_3m = previous_months[-3:] if len(previous_months) >= 3 else previous_months

        results: List[CategoryDriftItem] = []
        for cat in pivot.columns:
            cur_val = float(current_month_vals.get(cat, 0.0))
            is_strutturale = cat.lower() in self.CATEGORIE_STRUTTURALI

            if not recent_3m:
                baseline_mean = cur_val
            else:
                baseline_vals = [float(pivot.loc[m, cat]) for m in recent_3m]
                baseline_mean = float(np.mean(baseline_vals))

            diff_euro = cur_val - baseline_mean
            var_pct = ((diff_euro / baseline_mean) * 100.0) if baseline_mean > 0 else (100.0 if cur_val > 0 else 0.0)

            # Doppia soglia (assoluta >= 25 EUR e relativa >= 25%) per filtrare picchi percentuali irrilevanti su categorie a bassa spesa
            if is_strutturale:
                stato = "STRUTTURALE"
            elif diff_euro >= 25.0 and var_pct >= 25.0:
                stato = "INCREMENTO"
            elif diff_euro <= -25.0 and var_pct <= -25.0:
                stato = "CONTRAZIONE"
            else:
                stato = "STABILE"

            results.append(
                CategoryDriftItem(
                    categoria=cat,
                    macrocategoria=macro_map.get(cat, "Spese Ordinarie"),
                    spesa_mese=round(cur_val, 2),
                    media_recente_3m=round(baseline_mean, 2),
                    scostamento_euro=round(diff_euro, 2),
                    variazione_pct=round(var_pct, 1),
                    is_costo_strutturale=is_strutturale,
                    stato_variazione=stato,
                )
            )

        results.sort(key=lambda x: (not x.is_costo_strutturale, x.scostamento_euro), reverse=True)
        return results

    def _audit_unclassified(self, df_periodo: pd.DataFrame) -> List[UnclassifiedExpenseItem]:
        """Isola le transazioni assegnate alla categoria 'Altro' nel periodo attivo."""
        if df_periodo.empty:
            return []

        df_altro = df_periodo[df_periodo["categoria"].str.lower().isin(["altro", "varie"])].copy()
        results: List[UnclassifiedExpenseItem] = []

        for _, r in df_altro.sort_values(by="data", ascending=False).iterrows():
            desc = str(r.get("descrizione", ""))
            sugg = None
            for pattern, cat_dest in self.RULES_RICLASSIFICAZIONE:
                if pattern.search(desc):
                    sugg = cat_dest
                    break

            results.append(
                UnclassifiedExpenseItem(
                    tx_id=int(r["id"]),
                    data=str(r["data"]),
                    importo=round(float(r["importo"]), 2),
                    categoria_attuale=str(r["categoria"]),
                    descrizione=desc,
                    categoria_consigliata=sugg or "Verifica Manuale",
                )
            )

        return results
