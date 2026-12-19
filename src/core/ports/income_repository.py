"""
Porta per l'accesso e la gestione analitica delle entrate e della diversificazione economica.
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any

from src.core.domain.models import SorgenteEntrata


class IIncomeRepository(ABC):
    @abstractmethod
    def get_all_sources(self) -> List[SorgenteEntrata]:
        """Recupera l'elenco delle sorgenti di reddito censite nel sistema."""
        pass

    @abstractmethod
    def get_income_details(self, filtro_anno: Optional[str] = None) -> List[Dict[str, Any]]:
        """Recupera le transazioni di entrata arricchite con le dimensioni di sorgente e canale."""
        pass

    @abstractmethod
    def get_income_diversification(self, filtro_anno: Optional[str] = None) -> List[Dict[str, Any]]:
        """Recupera la serie storica mensile di diversificazione e incidenza HHI."""
        pass

    @abstractmethod
    def get_wealth_wedge_series(self) -> List[Dict[str, Any]]:
        """Recupera la serie storica di confronto a finestra mobile tra entrate, spese e wealth wedge."""
        pass

    @abstractmethod
    def classify_transaction(
        self,
        transazione_id: int,
        sorgente_id: int,
        progetto_commessa: Optional[str] = None,
    ) -> bool:
        """Assegna o aggiorna la classificazione di una specifica transazione di entrata."""
        pass

    @abstractmethod
    def get_classification_by_tx_id(self, transazione_id: int) -> Optional[Dict[str, Any]]:
        """Recupera la classificazione strategica associata a una transazione di entrata, se presente."""
        pass

    @abstractmethod
    def remove_classification(self, transazione_id: int) -> bool:
        """Rimuove la classificazione associata a una transazione quando non e piu un'entrata o viene declassificata."""
        pass

    @abstractmethod
    def add_source(
        self,
        nome: str,
        natura: str,
        canale: str,
        controparte: Optional[str] = None,
        note: Optional[str] = None,
    ) -> int:
        """Inserisce una nuova sorgente di reddito nel catalogo."""
        pass
