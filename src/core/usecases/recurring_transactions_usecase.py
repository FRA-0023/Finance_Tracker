"""
Caso d'uso per la gestione delle entrate e uscite ricorrenti e della coda di approvazione.
Calcola le scadenze senza deriva sui fine mese o anni bisestili e mantiene la separazione
tra voci pending e transazioni consolidate nel ledger.
"""

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Sequence, Union

from src.core.domain.exceptions import InvalidAmountError, ValidationError
from src.core.domain.models import (
    FrequenzaRicorrenza,
    OccorrenzaRicorrente,
    Ricorrenza,
    StatoOccorrenza,
    StatoRicorrenza,
    TipologiaMovimento,
)
from src.core.ports.recurring_repository import IRecurringRepository


def local_today() -> date:
    """Restituisce la data locale del sistema evitando slittamenti a cavallo della mezzanotte UTC."""
    return datetime.now().astimezone().date()


def advance_schedule_date(current: date, frequenza: FrequenzaRicorrenza, anchor_day: int) -> date:
    """
    Avanza una data alla scadenza successiva preservando il giorno ancora originario.
    Gestisce fine mese (es. 31 gennaio -> 28/29 febbraio -> 31 marzo) e anni bisestili.
    """
    if frequenza == FrequenzaRicorrenza.SETTIMANALE:
        return current + timedelta(weeks=1)

    months_step = {
        FrequenzaRicorrenza.MENSILE: 1,
        FrequenzaRicorrenza.TRIMESTRALE: 3,
        FrequenzaRicorrenza.ANNUALE: 12,
    }[frequenza]

    total_months = (current.year * 12 + (current.month - 1)) + months_step
    target_year, zero_based_month = divmod(total_months, 12)
    target_month = zero_based_month + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(anchor_day, max_day))


class RecurringTransactionsUseCase:
    # Limite di sicurezza contro loop di generazione su regole create con date di inizio corrotte o molto remote
    MAX_CATCHUP_OCCURRENCES = 500
    VARIABLE_CONTRACT_NAMES = {"Utenze Residenza"}

    def __init__(self, repo: IRecurringRepository):
        self.repo = repo

    def ensure_ready(self) -> None:
        self.repo.ensure_schema()

    @staticmethod
    def _parse_amount(value: Union[Decimal, float, str], enforce_bounds: bool = True) -> Decimal:
        try:
            amt_dec = Decimal(str(value).strip().replace(",", ".")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        except (InvalidOperation, ValueError) as exc:
            raise InvalidAmountError(f"Importo non valido: '{value}'.") from exc
        if enforce_bounds and (amt_dec <= Decimal("0.00") or amt_dec > Decimal("1000000.00")):
            raise InvalidAmountError("L'importo della ricorrenza deve essere compreso tra 0.01 e 1.000.000,00 €.")
        return amt_dec

    @staticmethod
    def _parse_date(value: Union[date, str]) -> date:
        return value if isinstance(value, date) else date.fromisoformat(str(value).strip())

    def create_rule(
        self,
        nome: str,
        tipologia: Union[TipologiaMovimento, str],
        importo: Union[Decimal, float, str],
        conto_id: int,
        categoria_id: Optional[int] = None,
        sorgente_id: Optional[int] = None,
        descrizione: str = "",
        frequenza: Union[FrequenzaRicorrenza, str] = FrequenzaRicorrenza.MENSILE,
        data_inizio: Optional[Union[date, str]] = None,
        giorno_ancora: Optional[int] = None,
        data_fine: Optional[Union[date, str]] = None,
        importo_variabile: bool = False,
        origin_key: Optional[str] = None,
        generate_immediately: bool = True,
        as_of_date: Optional[date] = None,
    ) -> int:
        self.repo.ensure_schema()

        tipo_enum = (
            tipologia
            if isinstance(tipologia, TipologiaMovimento)
            else TipologiaMovimento(str(tipologia).strip())
        )
        freq_enum = (
            frequenza
            if isinstance(frequenza, FrequenzaRicorrenza)
            else FrequenzaRicorrenza(str(frequenza).strip())
        )

        amt_dec = self._parse_amount(importo)
        start_dt = local_today() if data_inizio is None else self._parse_date(data_inizio)

        end_iso: Optional[str] = None
        if data_fine is not None and str(data_fine).strip():
            end_dt = self._parse_date(data_fine)
            if end_dt < start_dt:
                raise ValidationError("La data di fine ricorrenza precede la data di inizio.")
            end_iso = end_dt.isoformat()

        anchor = int(giorno_ancora) if giorno_ancora is not None else start_dt.day
        norm_cat = categoria_id if tipo_enum == TipologiaMovimento.SPESA else None
        norm_sorg = sorgente_id if tipo_enum == TipologiaMovimento.ENTRATA else None

        rule = Ricorrenza(
            id=None,
            nome=nome.strip(),
            tipologia=tipo_enum,
            importo=amt_dec,
            conto_id=int(conto_id),
            categoria_id=norm_cat,
            sorgente_id=norm_sorg,
            descrizione=(descrizione or nome).strip(),
            frequenza=freq_enum,
            giorno_ancora=anchor,
            data_inizio=start_dt.isoformat(),
            prossima_data=start_dt.isoformat(),
            data_fine=end_iso,
            stato=StatoRicorrenza.ATTIVA,
            importo_variabile=bool(importo_variabile),
            origin_key=origin_key,
        )
        rule_id = self.repo.create_rule(rule)

        if generate_immediately:
            self.generate_due_occurrences(as_of_date=as_of_date)

        return rule_id

    def sync_from_active_contracts(
        self,
        contratti: Sequence[Any],
        df_tx: Any,
        account_id_by_name: Dict[str, int],
        categories_map: Dict[str, int],
        default_account_id: int,
        as_of_date: Optional[date] = None,
    ) -> int:
        """
        Genera automaticamente le regole ricorrenti dai soli 'Canoni e Contratti Attivi Oggi'
        non ancora registrati tramite origin_key, preservando eventuali regole gia chiuse o modificate.
        """
        self.repo.ensure_schema()
        created_rules = 0
        fallback_cat_id = categories_map.get("altro") or (next(iter(categories_map.values())) if categories_map else None)
        if fallback_cat_id is None:
            return 0

        existing_origin_keys = {
            r.origin_key for r in self.repo.list_rules(active_only=False) if r.origin_key
        }

        for c in contratti:
            if not getattr(c, "is_active", False):
                continue

            origin_key = f"contract:{c.nome_servizio}"
            # Preserva regole già esistenti (anche sospese o terminate dall'utente) evitando di ricrearle ad ogni apertura
            if origin_key in existing_origin_keys:
                continue
            existing_origin_keys.add(origin_key)

            cadenza = int(getattr(c, "cadenza_mesi", 1) or 1)
            if cadenza >= 12:
                freq = FrequenzaRicorrenza.ANNUALE
            elif cadenza >= 3:
                freq = FrequenzaRicorrenza.TRIMESTRALE
            else:
                freq = FrequenzaRicorrenza.MENSILE

            cat_id = categories_map.get(str(c.categoria).lower().strip(), fallback_cat_id)

            conto_id = default_account_id
            if df_tx is not None and not df_tx.empty and "conto" in df_tx.columns:
                matches = df_tx[
                    (df_tx["tipologia"] == "spesa")
                    & (df_tx["data"] == str(c.data_recente))
                    & ((df_tx["importo"] - float(c.importo_recente)).abs() < 0.01)
                ]
                if not matches.empty:
                    conto_nome = str(matches.iloc[-1]["conto"])
                    conto_id = account_id_by_name.get(conto_nome, default_account_id)

            last_dt = date.fromisoformat(str(c.data_recente))
            first_due = advance_schedule_date(last_dt, freq, anchor_day=last_dt.day)

            is_variable = str(c.nome_servizio) in self.VARIABLE_CONTRACT_NAMES
            if not is_variable and df_tx is not None and not df_tx.empty and "descrizione" in df_tx.columns:
                # Contrassegna utenze e bollette come variabili per abilitare l'editing rapido dell'importo in coda pending
                nome_low = str(c.nome_servizio).lower()
                if "utenze" in nome_low or "bollett" in nome_low:
                    is_variable = True

            self.create_rule(
                nome=c.nome_servizio,
                tipologia=TipologiaMovimento.SPESA,
                importo=Decimal(str(c.importo_recente)),
                conto_id=conto_id,
                categoria_id=cat_id,
                descrizione=c.nome_servizio,
                frequenza=freq,
                data_inizio=first_due,
                giorno_ancora=last_dt.day,
                importo_variabile=is_variable,
                origin_key=origin_key,
                generate_immediately=False,
            )
            created_rules += 1

        self.generate_due_occurrences(as_of_date=as_of_date)
        return created_rules

    def generate_due_occurrences(self, as_of_date: Optional[date] = None) -> int:
        """
        Genera tutte le occorrenze maturate fino a as_of_date in stato pending.
        Restituisce il numero di nuove occorrenze effettivamente inserite.
        """
        self.repo.ensure_schema()
        cutoff = as_of_date or local_today()
        active_rules = self.repo.list_rules(active_only=True)
        inserted_count = 0

        for rule in active_rules:
            if rule.id is None:
                continue

            next_dt = date.fromisoformat(rule.prossima_data)
            end_dt = date.fromisoformat(rule.data_fine) if rule.data_fine else None
            iterations = 0

            while next_dt <= cutoff and iterations < self.MAX_CATCHUP_OCCURRENCES:
                if end_dt is not None and next_dt > end_dt:
                    break

                occ = OccorrenzaRicorrente(
                    id=None,
                    ricorrenza_id=rule.id,
                    data_prevista=next_dt.isoformat(),
                    data_effettiva=next_dt.isoformat(),
                    tipologia=rule.tipologia,
                    importo=rule.importo,
                    conto_id=rule.conto_id,
                    categoria_id=rule.categoria_id,
                    sorgente_id=rule.sorgente_id,
                    descrizione=rule.descrizione or rule.nome,
                    stato=StatoOccorrenza.PENDING,
                )
                created_id = self.repo.insert_occurrence_idempotent(occ)
                if created_id is not None:
                    inserted_count += 1

                # Mantiene il giorno ancora originario della regola (es. 31) anche dopo mesi brevi (28/29/30)
                next_dt = advance_schedule_date(next_dt, rule.frequenza, rule.giorno_ancora)
                iterations += 1

            if next_dt.isoformat() != rule.prossima_data:
                self.repo.advance_rule_next_date(rule.id, next_dt.isoformat())

            if end_dt is not None and next_dt > end_dt:
                self.repo.update_rule_status(
                    rule.id,
                    StatoRicorrenza.TERMINATA,
                    terminata_il=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                )

        return inserted_count

    def get_pending_queue(self) -> List[OccorrenzaRicorrente]:
        self.repo.ensure_schema()
        return self.repo.list_pending_occurrences()

    def get_all_rules(self) -> List[Ricorrenza]:
        self.repo.ensure_schema()
        return self.repo.list_rules(active_only=False)

    def update_occurrence_date(self, occ_id: int, new_date: Union[date, str]) -> bool:
        dt = new_date if isinstance(new_date, date) else date.fromisoformat(str(new_date).strip())
        if dt < date(2000, 1, 1):
            raise ValidationError("Data antecedente al 2000 non consentita.")
        return self.repo.update_occurrence_effective_date(occ_id, dt.isoformat())

    def update_occurrence_amount(self, occ_id: int, new_amount: Union[Decimal, float, str]) -> bool:
        try:
            amt_dec = Decimal(str(new_amount).strip().replace(",", ".")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        except (InvalidOperation, ValueError) as exc:
            raise InvalidAmountError(f"Importo non valido: '{new_amount}'.") from exc
        if amt_dec <= Decimal("0.00") or amt_dec > Decimal("1000000.00"):
            raise InvalidAmountError("L'importo della ricorrenza deve essere compreso tra 0.01 e 1.000.000,00 €.")
        return self.repo.update_occurrence_amount(occ_id, amt_dec)

    def confirm_occurrence(
        self,
        occ_id: int,
        effective_date: Optional[Union[date, str]] = None,
        effective_amount: Optional[Union[Decimal, float, str]] = None,
    ) -> int:
        eff_iso: Optional[str] = None
        if effective_date is not None:
            dt = effective_date if isinstance(effective_date, date) else date.fromisoformat(str(effective_date).strip())
            if dt < date(2000, 1, 1):
                raise ValidationError("Data antecedente al 2000 non consentita.")
            eff_iso = dt.isoformat()

        eff_amt: Optional[Decimal] = None
        if effective_amount is not None:
            try:
                eff_amt = Decimal(str(effective_amount).strip().replace(",", ".")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            except (InvalidOperation, ValueError) as exc:
                raise InvalidAmountError(f"Importo non valido: '{effective_amount}'.") from exc
            if eff_amt <= Decimal("0.00") or eff_amt > Decimal("1000000.00"):
                raise InvalidAmountError("L'importo della ricorrenza deve essere compreso tra 0.01 e 1.000.000,00 €.")

        return self.repo.confirm_occurrence_atomic(occ_id, effective_date=eff_iso, effective_amount=eff_amt)

    def skip_occurrence(self, occ_id: int) -> bool:
        return self.repo.skip_occurrence(occ_id)

    def deny_and_terminate(self, occ_id: int) -> bool:
        return self.repo.deny_and_terminate(occ_id)

    def update_rule(
        self,
        rule_id: int,
        nome: str,
        importo: Union[Decimal, float, str],
        conto_id: int,
        categoria_id: Optional[int] = None,
        sorgente_id: Optional[int] = None,
        descrizione: str = "",
        frequenza: Union[FrequenzaRicorrenza, str] = FrequenzaRicorrenza.MENSILE,
        prossima_data: Optional[Union[date, str]] = None,
        data_fine: Optional[Union[date, str]] = None,
        importo_variabile: Optional[bool] = None,
        generate_immediately: bool = False,
        as_of_date: Optional[date] = None,
    ) -> bool:
        """
        Aggiorna i parametri di una regola esistente preservandone tipologia e storico.
        Le occorrenze gia in attesa restano invariate per non sovrascrivere eventuali bozze manuali.
        """
        self.repo.ensure_schema()
        existing = self.repo.get_rule_by_id(rule_id)
        if existing is None:
            return False

        clean_name = nome.strip()
        if not clean_name:
            raise ValidationError("Il nome della ricorrenza non puo essere vuoto.")

        amt_dec = self._parse_amount(importo)
        freq_enum = (
            frequenza
            if isinstance(frequenza, FrequenzaRicorrenza)
            else FrequenzaRicorrenza(str(frequenza).strip())
        )

        next_dt = (
            self._parse_date(prossima_data)
            if prossima_data is not None and str(prossima_data).strip()
            else date.fromisoformat(existing.prossima_data)
        )
        start_dt = date.fromisoformat(existing.data_inizio)

        end_iso: Optional[str] = None
        if data_fine is not None and str(data_fine).strip():
            end_dt = self._parse_date(data_fine)
            if end_dt < start_dt:
                raise ValidationError("La data di fine ricorrenza precede la data di inizio.")
            end_iso = end_dt.isoformat()

        norm_cat = categoria_id if existing.tipologia == TipologiaMovimento.SPESA else None
        norm_sorg = sorgente_id if existing.tipologia == TipologiaMovimento.ENTRATA else None
        if existing.tipologia == TipologiaMovimento.SPESA and norm_cat is None:
            raise ValidationError("Seleziona una categoria valida per la spesa ricorrente.")

        updated_rule = Ricorrenza(
            id=existing.id,
            nome=clean_name,
            tipologia=existing.tipologia,
            importo=amt_dec,
            conto_id=int(conto_id),
            categoria_id=norm_cat,
            sorgente_id=norm_sorg,
            descrizione=(descrizione or clean_name).strip(),
            frequenza=freq_enum,
            giorno_ancora=next_dt.day,
            data_inizio=existing.data_inizio,
            prossima_data=next_dt.isoformat(),
            data_fine=end_iso,
            stato=existing.stato,
            importo_variabile=existing.importo_variabile if importo_variabile is None else bool(importo_variabile),
            origin_key=existing.origin_key,
            terminata_il=existing.terminata_il,
            creato_il=existing.creato_il,
        )
        updated = self.repo.update_rule(updated_rule)
        if updated and generate_immediately and existing.stato == StatoRicorrenza.ATTIVA:
            self.generate_due_occurrences(as_of_date=as_of_date)
        return updated

    def set_rule_status(self, rule_id: int, stato: StatoRicorrenza) -> bool:
        term_ts = (
            datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            if stato == StatoRicorrenza.TERMINATA
            else None
        )
        return self.repo.update_rule_status(rule_id, stato, terminata_il=term_ts)
