"""
Interfaccia della porta per la gestione degli strumenti finanziari e delle operazioni di investimento.
"""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Dict, List, Optional, Any

from src.core.domain.models import OperazioneInvestimento


class IPortfolioRepository(ABC):
    @abstractmethod
    def get_or_create_instrument(
        self,
        ticker: str,
        nome: str,
        isin: Optional[str] = None,
        asset_class: str = "Azionario",
    ) -> int:
        """Recupera l'identificativo dello strumento o lo registra se non presente."""
        pass

    @abstractmethod
    def save_operation(self, operation: OperazioneInvestimento) -> int:
        """Salva un'operazione di acquisto, vendita o dividendo nel portafoglio."""
        pass

    @abstractmethod
    def operation_hash_exists(self, source_hash: str) -> bool:
        """Verifica se l'impronta crittografica dell'operazione e gia presente."""
        pass

    @abstractmethod
    def find_existing_operation(
        self,
        strumento_id: int,
        data: str,
        tipo_operazione: str,
        quote: Decimal,
        totale: Decimal,
    ) -> Optional[int]:
        """Verifica semanticamente se esiste gia un'operazione identica registrata nel database."""
        pass

    @abstractmethod
    def get_instrument_holdings(self, strumento_id: int) -> Decimal:
        """Restituisce il quantitativo netto di quote possedute per uno specifico strumento."""
        pass

    @abstractmethod
    def get_portfolio_summary(self) -> List[Dict[str, Any]]:
        """Restituisce il riepilogo del portafoglio titoli con quote, PMC e capitale investito."""
        pass

    @abstractmethod
    def get_all_operations(self) -> List[Dict[str, Any]]:
        """Restituisce il registro cronologico delle operazioni di investimento."""
        pass
