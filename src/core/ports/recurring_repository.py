"""
Porta per la persistenza delle regole ricorrenti e della coda occorrenze in attesa.
Isola il dominio contabile dai dettagli transazionali di SQLite.
"""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import List, Optional

from src.core.domain.models import (
    OccorrenzaRicorrente,
    Ricorrenza,
    StatoRicorrenza,
)


class IRecurringRepository(ABC):
    @abstractmethod
    def ensure_schema(self) -> None:
        """Crea le tabelle e gli indici delle ricorrenze se mancanti su database esistenti."""
        pass

    @abstractmethod
    def create_rule(self, rule: Ricorrenza) -> int:
        """Registra una nuova regola ricorrente e restituisce l'ID assegnato."""
        pass

    @abstractmethod
    def get_rule_by_id(self, rule_id: int) -> Optional[Ricorrenza]:
        """Recupera una regola ricorrente per ID."""
        pass

    @abstractmethod
    def get_rule_by_origin_key(self, origin_key: str) -> Optional[Ricorrenza]:
        """Recupera una regola ricorrente tramite chiave univoca di origine."""
        pass

    @abstractmethod
    def list_rules(self, active_only: bool = False) -> List[Ricorrenza]:
        """Restituisce le regole ricorrenti configurate."""
        pass

    @abstractmethod
    def update_rule_status(self, rule_id: int, stato: StatoRicorrenza, terminata_il: Optional[str] = None) -> bool:
        """Aggiorna lo stato operativo di una regola (attiva, pausa, terminata)."""
        pass

    @abstractmethod
    def update_rule(self, rule: Ricorrenza) -> bool:
        """Aggiorna i parametri configurabili di una regola ricorrente esistente."""
        pass

    @abstractmethod
    def insert_occurrence_idempotent(self, occ: OccorrenzaRicorrente) -> Optional[int]:
        """Inserisce un'occorrenza ignorando eventuali duplicati su (ricorrenza_id, data_prevista)."""
        pass

    @abstractmethod
    def advance_rule_next_date(self, rule_id: int, prossima_data: str) -> bool:
        """Aggiorna il puntatore alla prossima scadenza da generare per una regola."""
        pass

    @abstractmethod
    def list_pending_occurrences(self) -> List[OccorrenzaRicorrente]:
        """Restituisce le occorrenze in stato pending ordinate per data effettiva."""
        pass

    @abstractmethod
    def get_occurrence_by_id(self, occ_id: int) -> Optional[OccorrenzaRicorrente]:
        """Recupera una singola occorrenza con i metadati descrittivi associati."""
        pass

    @abstractmethod
    def update_occurrence_effective_date(self, occ_id: int, new_date: str) -> bool:
        """Aggiorna la data effettiva di un'occorrenza pending preservando data_prevista."""
        pass

    @abstractmethod
    def update_occurrence_amount(self, occ_id: int, new_amount: Decimal) -> bool:
        """Aggiorna l'importo previsto di un'occorrenza pending prima della conferma."""
        pass

    @abstractmethod
    def confirm_occurrence_atomic(
        self,
        occ_id: int,
        effective_date: Optional[str] = None,
        effective_amount: Optional[Decimal] = None,
    ) -> int:
        """
        Registra atomicamente nel ledger l'occorrenza pending, aggiorna la liquidita
        e marca l'occorrenza come confermata, prevenendo doppie scritture.
        """
        pass

    @abstractmethod
    def skip_occurrence(self, occ_id: int) -> bool:
        """Marca una singola occorrenza pending come saltata lasciando attiva la regola."""
        pass

    @abstractmethod
    def deny_and_terminate(self, occ_id: int) -> bool:
        """Scarta l'occorrenza e termina la regola madre bloccando generazioni future."""
        pass
