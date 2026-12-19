"""
Caso d'uso per la modifica deterministica di transazioni contabili passate.
Garantisce il rispetto dei vincoli condizionali di schema, la coerenza dei crediti collegati
e la salvaguardia dell'idempotenza crittografica per i movimenti importati da fogli storici.
"""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
from typing import Optional, Union

from src.core.domain.exceptions import (
    AccountNotFoundError,
    InvalidAmountError,
    RelationalConstraintError,
    TransactionNotFoundError,
    ValidationError,
)
from src.core.domain.models import TipologiaMovimento, Transazione
from src.core.ports.account_repository import IAccountRepository
from src.core.ports.income_repository import IIncomeRepository
from src.core.ports.transaction_repository import ITransactionRepository

SUPPORTED_SCHEMA_TYPES = {
    TipologiaMovimento.SPESA,
    TipologiaMovimento.ENTRATA,
    TipologiaMovimento.INVESTIMENTO,
    TipologiaMovimento.BENEFICIENZA,
    TipologiaMovimento.CREDITO,
    TipologiaMovimento.RIMBORSO_CREDITO,
}


class UpdateTransactionUseCase:
    def __init__(
        self,
        tx_repo: ITransactionRepository,
        account_repo: IAccountRepository,
        income_repo: Optional[IIncomeRepository] = None,
    ):
        self.tx_repo = tx_repo
        self.account_repo = account_repo
        self.income_repo = income_repo

    @staticmethod
    def _is_manual_hash(existing: Transazione) -> bool:
        if not existing.source_hash:
            return True

        quick_payload = (
            f"quick|{existing.data}|{existing.tipologia.value}|{float(existing.importo):.2f}|"
            f"{existing.conto_id}|{existing.categoria_id}|{existing.controparte or ''}|{existing.descrizione}"
        )
        guided_payload = (
            f"{existing.data}|{existing.tipologia.value}|{existing.importo:.2f}|"
            f"{existing.conto_id}|{existing.categoria_id}|{existing.controparte}|{existing.descrizione}"
        )
        h_quick = hashlib.sha256(quick_payload.encode("utf-8")).hexdigest()
        h_guided = hashlib.sha256(guided_payload.encode("utf-8")).hexdigest()
        return existing.source_hash in (h_quick, h_guided)

    def _resolve_updated_hash(
        self,
        existing: Transazione,
        data_val: str,
        tipologia: TipologiaMovimento,
        importo_dec: Decimal,
        conto_id: int,
        categoria_id: Optional[int],
        controparte: Optional[str],
        descrizione: str,
    ) -> str:
        # A differenza dei record Excel, le rettifiche manuali ricalcolano il proprio hash e disambiguano eventuali collisioni con l'ID
        if existing.source_hash and not self._is_manual_hash(existing):
            return existing.source_hash

        base_payload = (
            f"{data_val}|{tipologia.value}|{importo_dec:.2f}|"
            f"{conto_id}|{categoria_id}|{controparte}|{descrizione}"
        )
        candidate = hashlib.sha256(base_payload.encode("utf-8")).hexdigest()
        colliding = self.tx_repo.get_by_hash(candidate)
        if colliding and colliding.id != existing.id:
            # Disambigua tramite l'ID primario per preservare l'invariante di unicita nell'audit.
            candidate = hashlib.sha256(f"{base_payload}|id={existing.id}".encode("utf-8")).hexdigest()
        return candidate

    def execute(
        self,
        tx_id: int,
        data: str,
        tipologia: Union[TipologiaMovimento, str],
        importo: Union[Decimal, float, str],
        conto_id: int,
        categoria_id: Optional[int] = None,
        controparte: Optional[str] = None,
        descrizione: str = "",
        sorgente_id: Optional[int] = None,
        update_income_source: bool = False,
    ) -> Transazione:
        existing = self.tx_repo.get_by_id(tx_id)
        if existing is None:
            raise TransactionNotFoundError(f"Transazione con ID #{tx_id} non presente nel registro.")

        try:
            tx_date = date.fromisoformat(str(data).strip())
        except ValueError as err:
            raise ValidationError(f"Formato data non valido: '{data}'. Richiesto formato ISO YYYY-MM-DD.") from err

        if tx_date > date.today() + timedelta(days=1):
            raise ValidationError(f"Data futura non consentita: {tx_date.isoformat()}.")
        if tx_date < date(2000, 1, 1):
            raise ValidationError(f"Data antecedente all'anno 2000 non consentita: {tx_date.isoformat()}.")
        data_iso = tx_date.strftime("%Y-%m-%d")

        try:
            new_tipologia = (
                tipologia if isinstance(tipologia, TipologiaMovimento) else TipologiaMovimento(str(tipologia).strip())
            )
        except ValueError as err:
            raise ValidationError(f"Tipologia movimento non riconosciuta: '{tipologia}'.") from err

        if new_tipologia not in SUPPORTED_SCHEMA_TYPES:
            raise ValidationError(f"La tipologia '{new_tipologia.value}' non e abilitata nello schema contabile attivo.")

        try:
            raw_amt = str(importo).strip().replace(",", ".")
            importo_dec = Decimal(raw_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError) as err:
            raise InvalidAmountError(f"Importo monetario non valido: '{importo}'.") from err

        if importo_dec == Decimal("0.00"):
            raise InvalidAmountError("L'importo della transazione non puo essere pari a zero.")
        if abs(importo_dec) > Decimal("1000000.00"):
            raise ValidationError(f"Importo fuori scala di ragionevolezza contabile ({importo_dec:,.2f} €).")

        accounts = self.account_repo.get_all_accounts()
        if not any(a.id == conto_id for a in accounts):
            raise AccountNotFoundError(f"Conto finanziario con ID {conto_id} non trovato.")

        # Normalizzazione dei campi condizionali per evitare residui spuri nei cambi di tipologia
        norm_categoria_id: Optional[int] = None
        if new_tipologia == TipologiaMovimento.SPESA:
            if categoria_id is None:
                raise RelationalConstraintError("Le transazioni di spesa richiedono obbligatoriamente una categoria.")
            categories = self.account_repo.get_all_categories()
            if not any(c.id == categoria_id for c in categories):
                raise ValidationError(f"Categoria di spesa con ID {categoria_id} non trovata.")
            norm_categoria_id = categoria_id

        norm_controparte: Optional[str] = None
        if new_tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO):
            cleaned_cp = (controparte or "").strip()
            if not cleaned_cp:
                raise RelationalConstraintError("Crediti e rimborsi richiedono l'indicazione della controparte.")
            norm_controparte = cleaned_cp

        # Mantiene il legame col credito originario solo se la natura di rimborso e la controparte restano invariate
        norm_credito_origine_id: Optional[int] = None
        if (
            new_tipologia == TipologiaMovimento.RIMBORSO_CREDITO
            and existing.tipologia == TipologiaMovimento.RIMBORSO_CREDITO
            and (existing.controparte or "").strip() == norm_controparte
        ):
            norm_credito_origine_id = existing.credito_origine_id

        clean_descrizione = (descrizione or "").strip()

        updated_hash = self._resolve_updated_hash(
            existing=existing,
            data_val=data_iso,
            tipologia=new_tipologia,
            importo_dec=importo_dec,
            conto_id=conto_id,
            categoria_id=norm_categoria_id,
            controparte=norm_controparte,
            descrizione=clean_descrizione,
        )

        updated_tx = Transazione(
            id=existing.id,
            data=data_iso,
            tipologia=new_tipologia,
            importo=importo_dec,
            conto_id=conto_id,
            categoria_id=norm_categoria_id,
            controparte=norm_controparte,
            credito_origine_id=norm_credito_origine_id,
            descrizione=clean_descrizione,
            source_hash=updated_hash,
            creato_il=existing.creato_il,
        )

        ok = self.tx_repo.update(updated_tx)
        if not ok:
            raise TransactionNotFoundError(f"Impossibile aggiornare la transazione ID #{tx_id}.")

        if new_tipologia == TipologiaMovimento.ENTRATA and self.income_repo is not None and update_income_source:
            if sorgente_id is not None:
                prev_cls = self.income_repo.get_classification_by_tx_id(tx_id)
                prev_commessa = prev_cls.get("progetto_commessa") if prev_cls else None
                self.income_repo.classify_transaction(
                    transazione_id=tx_id,
                    sorgente_id=sorgente_id,
                    progetto_commessa=prev_commessa,
                )
            else:
                self.income_repo.remove_classification(tx_id)

        return updated_tx
