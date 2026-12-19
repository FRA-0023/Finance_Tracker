"""
Interfaccia della porta per la persistenza degli snapshot patrimoniali annuali.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass
class SaldoPatrimonialeRecord:
    anno: int
    sezione: str
    voce: str
    importo: float
    data_rilevazione: str
    source_file: str


class IPatrimonioRepository(ABC):
    @abstractmethod
    def upsert_annual_balances(
        self,
        records: List[SaldoPatrimonialeRecord],
        anni: List[int],
    ) -> Tuple[int, Dict[int, float], Dict[int, float], Dict[int, float]]:
        """
        Persiste in upsert i saldi patrimoniali annuali e restituisce:
        (numero_record, liquidita_per_anno, materiali_per_anno, finanziari_per_anno).
        """
        pass
