"""
Interfaccia della porta per il repository delle transazioni contabili.
Disaccoppia la logica di business e gli use case dall'infrastruttura SQLite.
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any, Tuple

from src.core.domain.models import Transazione, PosizioneCredito, AuditReport


class ITransactionRepository(ABC):
    @abstractmethod
    def add(self, tx: Transazione) -> int:
        """Inserisce una transazione nel registro restituendo l'ID univoco assegnato."""
        pass

    @abstractmethod
    def update(self, tx: Transazione) -> bool:
        """Aggiorna in modo atomico una transazione esistente preservando l'integrita referenziale."""
        pass

    @abstractmethod
    def search_transactions(
        self,
        query: Optional[str] = None,
        limit: int = 150,
        order_by: str = "data",
    ) -> List[Dict[str, Any]]:
        """Ricerca transazioni storiche per ID, data, causale, categoria o controparte."""
        pass

    @abstractmethod
    def search_transactions_paginated(
        self,
        query: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: Optional[int] = 10,
        offset: int = 0,
        order_by: str = "data",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Ricerca e pagina transazioni lato server restituendo le righe e il conteggio totale."""
        pass

    @abstractmethod
    def get_by_id(self, tx_id: int) -> Optional[Transazione]:
        """Recupera una singola transazione per ID."""
        pass

    @abstractmethod
    def get_by_hash(self, source_hash: str) -> Optional[Transazione]:
        """Recupera una transazione tramite la sua impronta crittografica source_hash."""
        pass

    @abstractmethod
    def find_duplicate_transaction(
        self,
        data: str,
        tipologia: str,
        importo: Any,
        conto_id: int,
        categoria_id: Optional[int] = None,
        controparte: Optional[str] = None,
    ) -> Optional[int]:
        """Verifica semanticamente se esiste gia una transazione identica registrata nel database."""
        pass

    @abstractmethod
    def update_credito_origine(self, rimborso_id: int, credito_id: Optional[int]) -> bool:
        """Aggiorna il collegamento credito_origine_id per un rimborso."""
        pass

    @abstractmethod
    def update_controparte(self, tx_id: int, nuova_controparte: str) -> bool:
        """Aggiorna la controparte di una transazione per scopi di normalizzazione."""
        pass

    @abstractmethod
    def update_categoria(self, tx_id: int, nuova_categoria_id: int) -> bool:
        """Aggiorna la categoria contabile di una spesa esistente."""
        pass

    @abstractmethod
    def get_crediti_e_rimborsi(self, controparte: Optional[str] = None) -> List[Dict[str, Any]]:
        """Restituisce le partite di credito e rimborso ordinate cronologicamente."""
        pass

    @abstractmethod
    def get_audit_report(self) -> AuditReport:
        """Esegue l'audit di quadratura ed integrita del registro contabile."""
        pass

    @abstractmethod
    def get_stato_crediti(self) -> List[PosizioneCredito]:
        """Restituisce lo stato consolidato dei crediti aperti dalla vista analitica."""
        pass

    @abstractmethod
    def get_andamento_patrimoniale(self) -> List[Dict[str, Any]]:
        """Restituisce la serie temporale progressiva della liquidita cumulata."""
        pass
