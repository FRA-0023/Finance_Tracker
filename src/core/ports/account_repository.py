"""
Interfaccia della porta per conti e categorie finanziarie.
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from src.core.domain.models import Conto, Categoria


class IAccountRepository(ABC):
    @abstractmethod
    def get_account_id_by_name(self, name: str) -> Optional[int]:
        """Restituisce l'ID del conto cercato per nome."""
        pass

    @abstractmethod
    def get_categories_map(self) -> Dict[str, int]:
        """Restituisce la mappa normalizzata nome_categoria -> id."""
        pass

    @abstractmethod
    def get_all_accounts(self) -> List[Conto]:
        """Restituisce l'elenco dei conti configurati."""
        pass

    @abstractmethod
    def get_all_categories(self) -> List[Categoria]:
        """Restituisce la tassonomia completa delle categorie."""
        pass
